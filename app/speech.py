"""The spoken reminder. Fixed templates only; no language model writes these."""
from functools import lru_cache

from app import sarvam
from app.decide import MISSED, WRONG


def _join(items):
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + ", and " + items[-1]


def reminder_text(bed: int, facts) -> str | None:
    """Critical gaps only. None means there is nothing to say."""
    gaps = [f for f in facts if f["importance"] == "critical" and not f["confirmed"]]
    missed = [f["spoken"] for f in gaps if f["result"] == MISSED]
    wrong = [f["spoken"] for f in gaps if f["result"] == WRONG]
    if not missed and not wrong:
        return None
    parts = [f"Bed {bed}."]
    if missed:
        parts.append(f"Not mentioned: {_join(missed)}.")
    if wrong:
        parts.append(f"Does not match the record: {_join(wrong)}.")
    return " ".join(parts)


@lru_cache(maxsize=64)
def reminder_audio(text: str) -> str:
    """Base64 mp3. Cached, so replaying a reminder costs nothing."""
    return sarvam.speak(text)
