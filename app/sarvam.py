"""All Sarvam API calls. The key is read from .env and never printed."""
import os
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

BASE_URL = "https://api.sarvam.ai"
TIMEOUT_SECONDS = 20
RETRY_STATUSES = {429, 500, 502, 503}


class SarvamError(Exception):
    """A Sarvam call failed. Callers must treat the result as unknown."""


def _post(path: str, client: httpx.Client | None = None, **kwargs) -> dict:
    """POST with one retry on timeouts, rate limits and server errors."""
    key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not key:
        raise SarvamError("SARVAM_API_KEY is empty. Add your key to the .env file.")

    own_client = client is None
    client = client or httpx.Client(timeout=TIMEOUT_SECONDS)
    problem = "unknown error"
    try:
        for _attempt in range(2):
            try:
                response = client.post(
                    BASE_URL + path, headers={"api-subscription-key": key}, **kwargs
                )
            except httpx.TransportError as error:
                problem = f"network problem ({type(error).__name__})"
                continue
            if response.status_code == 200:
                try:
                    return response.json()
                except ValueError:
                    raise SarvamError("Sarvam returned something that is not JSON")
            problem = f"HTTP {response.status_code}: {response.text[:300]}"
            if response.status_code not in RETRY_STATUSES:
                break
    finally:
        if own_client:
            client.close()
    raise SarvamError(problem)


def build_questions(facts: list[dict]) -> dict:
    """Two yes/no questions per fact: was it mentioned, was it contradicted."""
    questions = {}
    for fact in facts:
        questions[f"{fact['id']}_mentioned"] = {
            "type": "noul",
            "instructions": f"Did the nurse say this about the patient: {fact['text']}?",
            "criteria": {
                "true": "The nurse states this fact, in any language or in different words",
                "false": "The nurse does not state this fact, or says the opposite",
            },
        }
        questions[f"{fact['id']}_contradicted"] = {
            "type": "noul",
            "instructions": (
                "Did the nurse say something that conflicts with this fact "
                f"about the patient: {fact['text']}?"
            ),
            "criteria": {
                "true": "The nurse says the opposite or gives a different value",
                "false": "The nurse agrees with the fact or does not mention it",
            },
        }
    return questions


def _score(answers: dict, key: str) -> float | None:
    value = (answers.get(key) or {}).get("noul")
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
    answers = data.get("answers") or {}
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
