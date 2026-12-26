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


def contradiction_question(text: str) -> dict:
    """This wording was the clear winner in tuning (README section 8)."""
    return {
        "type": "noul",
        "instructions": (
            f"The patient's record says: {text}. Does the nurse's handover contradict the record?"
        ),
        "criteria": {
            "true": (
                "The nurse denies it, says the patient has none, says it stopped, "
                "or gives a different value or time"
            ),
            "false": "The nurse agrees with the record, or simply does not talk about it",
        },
    }


def build_questions(facts: list[dict]) -> dict:
    """Two yes/no questions per fact: was it mentioned, was it contradicted."""
    questions = {}
    for fact in facts:
        questions[f"{fact['id']}_mentioned"] = {
            "type": "noul",
            "instructions": (
                f"The patient's record says: {fact['text']}. "
                "Did the nurse mention this in the handover?"
            ),
            "criteria": {
                "true": (
                    "The nurse mentions it, in any language, in short or different words. "
                    "A time without am or pm counts, such as 'eight o'clock' for 8 pm"
                ),
                "false": "The nurse does not talk about it, or says the opposite",
            },
        }
        questions[f"{fact['id']}_contradicted"] = contradiction_question(fact["text"])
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


def check_facts(transcript: str, facts: list[dict], client: httpx.Client | None = None) -> dict:
    """Return {"scores": {fact_id: (mentioned, contradicted)}, "input_tokens": n}.

    A missing or invalid score comes back as None, never as a guess.
    """
    data = _post(
        "/v2/systemone",
        client=client,
        json={
            "model": "sarvam-prism",
            "state": f"Handover transcript: {transcript}",
            "questions": build_questions(facts),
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
    """Saaras: speech to text. Returns {"transcript", "language"}."""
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
