"""Routes. Run with:  uvicorn app.main:app --reload"""
import logging
import os
import sqlite3
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Cookie, Depends, FastAPI, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import db, learn, sarvam, speech
from app.decide import decide

log = logging.getLogger("uvicorn.error")
SESSION_CHECKS = 40
SESSION_SPEECH = 60
DAILY_CALLS = int(os.environ.get("DAILY_CALLS") or 1000)
MAX_AUDIO_BYTES = 4_000_000
MAX_TEXT = 1500
AUDIO_TYPES = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mp4": "m4a", "audio/x-m4a": "m4a",
               "audio/wav": "wav", "audio/x-wav": "wav", "audio/mpeg": "mp3"}


def count_call():
    """Every request to Sarvam passes here, retries included."""
    if not db.use_daily(DAILY_CALLS):
        raise sarvam.SarvamError("the daily limit for the whole site is used up")


@asynccontextmanager
async def lifespan(_app):
    db.init()
    sarvam.before_call = count_call
    yield


app = FastAPI(title="Chhoota Kya?", lifespan=lifespan)


@app.exception_handler(sqlite3.IntegrityError)
def ward_changed(_request, _error):
    # The ward was reset while a check was still running.
    return JSONResponse({"detail": "The ward changed while this was running. Please try again."}, 409)


class LimitBody:
    """Counts bytes as they arrive, because a client can leave out Content-Length."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        total = 0

        async def counted():
            nonlocal total
            message = await receive()
            total += len(message.get("body", b""))
            if total > MAX_AUDIO_BYTES + 100_000:
                raise HTTPException(413, "That recording is too large.")
            return message

        await self.app(scope, counted, send)


app.add_middleware(LimitBody)


def current_session(ward: Annotated[str | None, Cookie()] = None) -> str:
    if not ward or not db.session_exists(ward):
        raise HTTPException(401, "No ward yet.")
    return ward


Session = Annotated[str, Depends(current_session)]


def get_bed(session, bed_id) -> dict:
    b = db.bed(session, bed_id)
    if b is None:
        raise HTTPException(404, "That bed is not in your ward.")
    return b


def spend_check(session):
    if not db.daily_left(DAILY_CALLS):
        raise HTTPException(429, "The demo has reached its limit for today. Please come back tomorrow.")
    if not db.use_check(session, SESSION_CHECKS):
        raise HTTPException(429, f"This demo allows {SESSION_CHECKS} checks per visitor. You have used them all.")


_running: set[str] = set()
_running_lock = threading.Lock()


@contextmanager
def one_at_a_time(session):
    """One check per visitor, so two answers cannot overwrite each other."""
    with _running_lock:
        if session in _running:
            raise HTTPException(409, "Another check is still running. Wait for it to finish.")
        _running.add(session)
    try:
        yield
    finally:
        with _running_lock:
            _running.discard(session)


def run_check(transcript, b) -> dict:
    """{fact_id: (mentioned, contradicted, result)}. A failure gives NOT_CHECKED."""
    facts = b["facts"]
    asked = [{"id": str(f["id"]), "text": f["text"]} for f in facts]
    try:
        scores = sarvam.check_facts(transcript, asked, b)["scores"]
    except sarvam.SarvamError as error:
        log.warning("Prism failed: %s", error)
        scores = {}
    out = {}
    for f in facts:
        m, c = scores.get(str(f["id"]), (None, None))
        out[f["id"]] = (m, c, decide(m, c))
    return out


def clean_text(text) -> str:
    text = " ".join((text or "").split())
    if len(text) > MAX_TEXT:
        raise HTTPException(422, f"Please keep it under {MAX_TEXT} characters.")
    return text


@app.post("/api/session")
def new_session(request: Request, response: Response):
    session = db.create_session()
    https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
    response.set_cookie("ward", session, httponly=True, samesite="lax", secure=https,
                        max_age=db.KEEP_DAYS * 86400)
    return {"beds": db.ward(session), "checks_left": SESSION_CHECKS}


@app.get("/api/ward")
def get_ward(session: Session):
    return {"beds": db.ward(session), "checks_left": SESSION_CHECKS - db.checks_used(session)}


@app.post("/api/beds/{bed_id}/clip")
def add_clip(bed_id: int, session: Session, audio: UploadFile | None = None,
             text: Annotated[str | None, Form()] = None):
    with one_at_a_time(session):
        b = get_bed(session, bed_id)
        typed = clean_text(text)
        if audio is None and not typed:
            raise HTTPException(422, "Say or type something first.")
        language, source, transcript = None, "typed", typed
        if audio is not None:
            mime = (audio.content_type or "").split(";")[0].strip().lower().replace("video/", "audio/")
            if mime not in AUDIO_TYPES:
                raise HTTPException(415, "This audio format is not supported. Please type instead.")
            sound = audio.file.read(MAX_AUDIO_BYTES + 1)
            if len(sound) > MAX_AUDIO_BYTES:
                raise HTTPException(413, "That recording is too large.")
            if not sound:
                raise HTTPException(422, "The recording was empty. Please try again.")
        spend_check(session)

        started = time.perf_counter()
        if audio is not None:
            try:
                heard = sarvam.transcribe(sound, f"clip.{AUDIO_TYPES[mime]}", mime, db.bed_keyterms(b))
            except sarvam.SarvamError as error:
                log.warning("Saaras failed: %s", error)
                raise HTTPException(502, "Could not turn the recording into text. Record again, or type it.")
            transcript, language, source = heard["transcript"], heard["language"], "voice"
            if not transcript:
                raise HTTPException(422, "No words were heard. Record again, or type it.")
        results = run_check(transcript, b)
        db.add_clip(b, transcript, language, source, results)
        return {"bed": get_bed(session, bed_id), "transcript": transcript,
                "seconds": round(time.perf_counter() - started, 2)}


class Recheck(BaseModel):
    text: str | None = None


@app.post("/api/beds/{bed_id}/clips/{clip_id}/recheck")
def recheck(bed_id: int, clip_id: int, body: Recheck, session: Session):
    """Retry a failed check, or check again after the nurse corrects the text."""
    with one_at_a_time(session):
        b = get_bed(session, bed_id)
        clip = next((c for c in b["clips"] if c["id"] == clip_id), None)
        if clip is None:
            raise HTTPException(404, "That recording is not part of this handover.")
        transcript = clean_text(body.text) or clip["transcript"]
        spend_check(session)
        results = run_check(transcript, b)
        db.recheck_clip(b, clip_id, transcript, transcript != clip["transcript"], results)
        return {"bed": get_bed(session, bed_id)}


class Tap(BaseModel):
    fact_id: int


@app.post("/api/beds/{bed_id}/confirm")
def confirm(bed_id: int, body: Tap, session: Session):
    b = get_bed(session, bed_id)
    if not any(f["id"] == body.fact_id and f["result"] for f in b["facts"]):
        raise HTTPException(404, "That fact is not part of this handover.")
    db.confirm(b, body.fact_id)
    return {"bed": get_bed(session, bed_id)}


@app.get("/api/beds/{bed_id}/speech")
def get_speech(bed_id: int, session: Session):
    """The reminder text always comes back; audio is null when Bulbul fails."""
    b = get_bed(session, bed_id)
    text = speech.reminder_text(b["bed"], b["facts"])
    if text is None:
        return {"text": None, "audio": None}
    audio = speech.cached_audio(text)
    if audio is None and db.use_speech(session, SESSION_SPEECH):
        try:
            audio = speech.new_audio(text)
        except sarvam.SarvamError as error:
            log.warning("Bulbul failed: %s", error)
    return {"text": text, "audio": audio}


def record_for_next_time(b) -> list[dict]:
    return [f for f in b["facts"] if f["status"] == "active"] + b["upcoming"]


@app.post("/api/beds/{bed_id}/suggest")
def suggest(bed_id: int, session: Session):
    with one_at_a_time(session):
        b = get_bed(session, bed_id)
        if not b["clips"]:
            raise HTTPException(422, "Record a handover first.")
        spend_check(session)
        try:
            found = learn.suggest(record_for_next_time(b), [c["transcript"] for c in b["clips"]], b)
        except sarvam.SarvamError as error:
            log.warning("105B failed: %s", error)
            raise HTTPException(502, "Could not look for new facts. The check above still stands.")
        old = {f["id"]: f for f in record_for_next_time(b)}
        return {"suggestions": [
            {**s, "replaces": old[s["fact_id"]]["text"] if s["fact_id"] else None,
             "was_critical": bool(s["fact_id"]) and old[s["fact_id"]]["importance"] == "critical"}
            for s in found]}


class Suggestion(BaseModel):
    action: Literal["add", "update", "resolve"]
    fact_id: int | None = None
    text: str = Field(max_length=learn.MAX_TEXT)
    quote: str
    importance: Literal["critical", "normal"] = "normal"


class Confirmed(BaseModel):
    items: list[Suggestion] = Field(min_length=1, max_length=20)


@app.post("/api/beds/{bed_id}/facts")
def save_facts(bed_id: int, body: Confirmed, session: Session):
    with one_at_a_time(session):
        b = get_bed(session, bed_id)
        items = [i.model_dump() for i in body.items]
        # Same rules again here: the browser is not trusted to send only valid ones.
        valid = learn.keep_valid(items, record_for_next_time(b), [c["transcript"] for c in b["clips"]])
        if len(valid) != len(items):
            raise HTTPException(422, "A suggestion no longer matches this handover. Nothing was saved.")
        for kept, item in zip(valid, items, strict=True):
            kept["importance"] = item["importance"]
        new = sum(i["action"] == "add" for i in valid)
        if new and len(record_for_next_time(b)) + new > db.MAX_FACTS:
            raise HTTPException(422, f"A bed can hold {db.MAX_FACTS} facts. Nothing was saved.")
        db.save_suggestions(b, valid)
        return {"bed": get_bed(session, bed_id)}


@app.post("/api/beds/{bed_id}/next")
def next_handover(bed_id: int, session: Session):
    """Start the next shift change for this bed, with the saved facts included."""
    b = get_bed(session, bed_id)
    if b["clips"]:
        db.next_handover(b)
    return {"bed": get_bed(session, bed_id)}


@app.post("/api/reset")
def reset(session: Session):
    db.reset(session)
    return get_ward(session)


app.mount("/", StaticFiles(directory=Path(__file__).resolve().parent.parent / "web", html=True))
