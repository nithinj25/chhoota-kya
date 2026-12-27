"""All Sarvam API calls. The key is read from .env and never printed."""
import json
import os
import threading
import time
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

BASE_URL = "https://api.sarvam.ai"
TIMEOUT_SECONDS = 20
RETRY_STATUSES = {429, 500, 502, 503}
RETRY_PAUSE_SECONDS = 1.0

# Slow calls may hold at most this many of the server's 40 threads, so pages still load.
_slots = threading.BoundedSemaphore(20)

_shared = httpx.Client(timeout=TIMEOUT_SECONDS)  # reused, so calls skip the handshake


class SarvamError(Exception):
    """A Sarvam call failed. Callers must treat the result as unknown."""


def before_call():
    """The server replaces this to count every paid call. It may raise SarvamError."""


def _post(path: str, client: httpx.Client | None = None, **kwargs) -> dict:
    if not _slots.acquire(blocking=False):
        raise SarvamError("too many calls are already running")
    try:
        return _post_with_retry(path, client, **kwargs)
    finally:
        _slots.release()


def _post_with_retry(path, client, **kwargs) -> dict:
    """POST with one retry on timeouts, rate limits and server errors."""
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        raise SarvamError("SARVAM_API_KEY is empty. Add your key to the .env file.")

    problem = "unknown error"
    for attempt in range(2):
        if attempt:
            time.sleep(RETRY_PAUSE_SECONDS)
        before_call()
        try:
            response = (client or _shared).post(
                BASE_URL + path, headers={"api-subscription-key": key}, **kwargs
            )
        except httpx.TransportError as error:
            problem = f"network problem ({type(error).__name__})"
            continue
        if response.status_code == 200:
            try:
                data = response.json()
            except ValueError:
                data = None
            if isinstance(data, dict):
                return data
            raise SarvamError("Sarvam returned something that is not a JSON object")
        problem = f"HTTP {response.status_code}: {response.text[:300]}"
        if response.status_code not in RETRY_STATUSES:
            break
    raise SarvamError(problem)


def handover_state(transcript: str, patient: dict) -> str:
    """Says whose handover this is, because nurses often mention other patients too."""
    return (f"This is the nurse's handover for {patient['name']} in bed {patient['bed']}. "
            f"The nurse said: {transcript}")


def mentioned_question(text: str, patient: dict) -> dict:
    name, bed = patient["name"], patient["bed"]
    return {"type": "noul", "instructions": f"The record of {name} (bed {bed}) says: {text}. "
            f"Did the nurse mention this about {name} in the handover?"}


def contradiction_question(text: str, patient: dict) -> dict:
    """These wordings won in tuning (docs/SPEC.md section 8). Retest before changing a word."""
    name, bed = patient["name"], patient["bed"]
    return {"type": "noul", "instructions": f"The record of {name} (bed {bed}) says: {text}. "
            f"Does what the nurse says about {name} contradict the record?"}


def build_questions(facts: list[dict], patient: dict) -> dict:
    """Two yes/no questions per fact: was it mentioned, was it contradicted."""
    questions = {}
    for fact in facts:
        questions[f"{fact['id']}_mentioned"] = mentioned_question(fact["text"], patient)
        questions[f"{fact['id']}_contradicted"] = contradiction_question(fact["text"], patient)
    return questions


def _answers(data: dict) -> dict:
    answers = data.get("answers")
    return answers if isinstance(answers, dict) else {}


def _answer(answers: dict, key: str) -> dict:
    answer = answers.get(key)
    return answer if isinstance(answer, dict) else {}


def _score(answers: dict, key: str) -> float | None:
    value = _answer(answers, key).get("noul")
    if isinstance(value, (int, float)) and 0 <= value <= 1:
        return float(value)
    return None


def check_facts(transcript: str, facts: list[dict], patient: dict,
                client: httpx.Client | None = None) -> dict:
    """Return {"scores": {fact_id: (mentioned, contradicted)}, "input_tokens": n}.

    A missing or invalid score comes back as None, never as a guess.
    """
    data = _post(
        "/v2/systemone",
        client=client,
        json={
            "model": "sarvam-prism",
            "state": handover_state(transcript, patient),
            "questions": build_questions(facts, patient),
        },
    )
    answers = _answers(data)
    return {
        "scores": {
            f["id"]: (
                _score(answers, f"{f['id']}_mentioned"),
                _score(answers, f"{f['id']}_contradicted"),
            )
            for f in facts
        },
        "input_tokens": (data.get("usage") or {}).get("input_tokens"),
    }


def ask_prism(state: str, questions: dict) -> dict:
    """Free-form questions. Yes/no gives a probability, choice gives the option picked."""
    data = _post("/v2/systemone", json={
        "model": "sarvam-prism",
        "state": state,
        "questions": questions,
    })
    answers = _answers(data)
    return {key: _answer(answers, key).get("choice") if q["type"] == "choice"
            else _score(answers, key) for key, q in questions.items()}


def transcribe(audio: bytes, filename: str, mime: str, keyterms: list[str]) -> dict:
    """Saaras: speech to text. Returns {"transcript", "language"}.

    Send only the patient's name as a keyterm. With medical words as hints, Saaras
    wrote "NPO" and "8 pm" when nobody had said them, which could hide a gap.
    """
    form = {"model": "saaras:v4", "mode": "codemix", "language_code": "unknown"}
    if keyterms:
        form["keyterms"] = json.dumps(keyterms, ensure_ascii=False)
    data = _post("/speech-to-text", files={"file": (filename, audio, mime)}, data=form)
    return {"transcript": (data.get("transcript") or "").strip(),
            "language": data.get("language_code")}


def speak(text: str) -> str:
    """Bulbul: text to speech. Returns base64 mp3."""
    data = _post("/text-to-speech", json={
        "model": "bulbul:v4-flash",
        "text": text,
        "language_code": "en-IN",
        "speaker": "simran_en_customer",
        "output_audio_codec": "mp3",
    })
    audios = data.get("audios")
    if not audios:
        raise SarvamError("Bulbul returned no audio")
    return "".join(audios)


def chat_json(system: str, user: str, name: str, schema: dict) -> dict:
    """Sarvam 105B with a fixed answer shape."""
    data = _post("/v1/chat/completions", json={
        "model": "sarvam-105b-conversations",
        "temperature": 0.1,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": name, "schema": schema, "strict": True}},
    })
    try:
        answer = json.loads(data["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError, ValueError):
        raise SarvamError("105B did not return the expected JSON")
    if not isinstance(answer, dict):
        raise SarvamError("105B did not return a JSON object")
    return answer
