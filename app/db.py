"""SQLite tables and queries.

A handover is one shift change. Each patient has a current handover number, and a
fact applies from `from_handover` until `until_handover`, so facts learned today
are checked next time and do not change today's card.
"""
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from app.decide import card_colour, replay
from app.seed import PATIENTS, keyterms_for

DB_PATH = os.environ.get("DB_PATH") or str(Path(__file__).resolve().parent.parent / "ward.db")
KEEP_DAYS = 2
MAX_FACTS = 20  # per bed; keeps one check small and cheap

TABLES = """
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, created_at TEXT DEFAULT CURRENT_TIMESTAMP, checks_used INTEGER DEFAULT 0,
  speech_used INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS patients (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
  bed INTEGER NOT NULL, name TEXT NOT NULL, age INTEGER NOT NULL, handover INTEGER DEFAULT 1);
CREATE TABLE IF NOT EXISTS facts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
  text TEXT NOT NULL, spoken TEXT NOT NULL, category TEXT NOT NULL, importance TEXT NOT NULL,
  status TEXT DEFAULT 'active', keyterms TEXT DEFAULT '[]',
  from_handover INTEGER DEFAULT 1, until_handover INTEGER);
CREATE TABLE IF NOT EXISTS clips (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  patient_id INTEGER NOT NULL REFERENCES patients(id) ON DELETE CASCADE,
  handover INTEGER NOT NULL, transcript TEXT NOT NULL, language TEXT, source TEXT NOT NULL,
  created_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS results (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  clip_id INTEGER NOT NULL REFERENCES clips(id) ON DELETE CASCADE,
  fact_id INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
  mentioned REAL, contradicted REAL, result TEXT NOT NULL, confirmed_by_tap INTEGER DEFAULT 0,
  UNIQUE (clip_id, fact_id));
CREATE TABLE IF NOT EXISTS daily_usage (day TEXT PRIMARY KEY, calls INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS patients_session ON patients(session_id);
CREATE INDEX IF NOT EXISTS facts_patient ON facts(patient_id);
CREATE INDEX IF NOT EXISTS clips_patient ON clips(patient_id);
"""


@contextmanager
def connect():
    """One short transaction. Never hold it open during a network call."""
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        with con:
            yield con
    finally:
        con.close()


def init():
    with connect() as con:
        con.executescript(TABLES)
        columns = {row["name"] for row in con.execute("PRAGMA table_info(sessions)")}
        if "speech_used" not in columns:  # a ward.db made before this column existed
            con.execute("ALTER TABLE sessions ADD COLUMN speech_used INTEGER DEFAULT 0")


def _seed_ward(con, session_id):
    for p in PATIENTS:
        patient_id = con.execute(
            "INSERT INTO patients (session_id, bed, name, age) VALUES (?, ?, ?, ?)",
            (session_id, p["bed"], p["name"], p["age"])).lastrowid
        for f in p["facts"]:
            con.execute(
                "INSERT INTO facts (patient_id, text, spoken, category, importance, keyterms)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (patient_id, f["text"], f["spoken"], f["category"], f["importance"],
                 json.dumps(f["keyterms"])))


def create_session() -> str:
    session_id = secrets.token_urlsafe(24)
    with connect() as con:
        con.execute("DELETE FROM sessions WHERE created_at < datetime('now', ?)",
                    (f"-{KEEP_DAYS} days",))
        con.execute("INSERT INTO sessions (id) VALUES (?)", (session_id,))
        _seed_ward(con, session_id)
    return session_id


def session_exists(session_id) -> bool:
    with connect() as con:
        return con.execute("SELECT 1 FROM sessions WHERE id = ?", (session_id,)).fetchone() is not None


def reset(session_id):
    """Fresh patients. checks_used stays, so a reset does not refill the allowance."""
    with connect() as con:
        con.execute("DELETE FROM patients WHERE session_id = ?", (session_id,))
        _seed_ward(con, session_id)


def use_daily(limit: int) -> bool:
    """Count one paid call for the whole site. False when today's limit is reached."""
    with connect() as con:
        con.execute("INSERT OR IGNORE INTO daily_usage (day) VALUES (date('now'))")
        return con.execute("UPDATE daily_usage SET calls = calls + 1"
                           " WHERE day = date('now') AND calls < ?", (limit,)).rowcount == 1


def use_check(session_id, limit: int) -> bool:
    with connect() as con:
        return con.execute("UPDATE sessions SET checks_used = checks_used + 1"
                           " WHERE id = ? AND checks_used < ?", (session_id, limit)).rowcount == 1


def daily_left(limit: int) -> bool:
    with connect() as con:
        row = con.execute("SELECT calls FROM daily_usage WHERE day = date('now')").fetchone()
        return (row[0] if row else 0) < limit


def use_speech(session_id, limit: int) -> bool:
    with connect() as con:
        return con.execute("UPDATE sessions SET speech_used = speech_used + 1"
                           " WHERE id = ? AND speech_used < ?", (session_id, limit)).rowcount == 1


def checks_used(session_id) -> int:
    with connect() as con:
        return con.execute("SELECT checks_used FROM sessions WHERE id = ?",
                           (session_id,)).fetchone()[0]


def _bed(con, p) -> dict:
    h = p["handover"]
    clips = con.execute("SELECT * FROM clips WHERE patient_id = ? AND handover = ? ORDER BY id",
                        (p["id"], h)).fetchall()
    rows = con.execute(
        "SELECT r.* FROM results r JOIN clips c ON c.id = r.clip_id"
        " WHERE c.patient_id = ? AND c.handover = ? ORDER BY c.id", (p["id"], h)).fetchall()
    facts, upcoming = [], []
    for f in con.execute("SELECT * FROM facts WHERE patient_id = ? ORDER BY id", (p["id"],)):
        item = {k: f[k] for k in ("id", "text", "spoken", "category", "importance", "status")}
        item["keyterms"] = json.loads(f["keyterms"])
        if f["from_handover"] > h:
            if f["until_handover"] is None:
                upcoming.append(item)
            continue
        if f["until_handover"] is not None and f["until_handover"] < h:
            continue
        item["result"], item["confirmed"] = replay(
            (r["mentioned"], r["contradicted"], r["confirmed_by_tap"])
            for r in rows if r["fact_id"] == f["id"])
        facts.append(item)
    unchecked = {r["clip_id"] for r in rows if r["mentioned"] is None or r["contradicted"] is None}
    colour = card_colour(facts)
    if unchecked and colour != "red":
        colour = "grey"  # something was said that nobody has checked yet
    return {
        "id": p["id"], "bed": p["bed"], "name": p["name"], "age": p["age"], "handover": h,
        "colour": colour, "facts": facts, "upcoming": upcoming,
        "clips": [{"id": c["id"], "transcript": c["transcript"], "language": c["language"],
                   "source": c["source"], "unchecked": c["id"] in unchecked} for c in clips],
    }


def ward(session_id) -> list[dict]:
    with connect() as con:
        return [_bed(con, p) for p in con.execute(
            "SELECT * FROM patients WHERE session_id = ? ORDER BY bed", (session_id,)).fetchall()]


def bed(session_id, patient_id) -> dict | None:
    """None when the bed belongs to somebody else's ward."""
    with connect() as con:
        p = con.execute("SELECT * FROM patients WHERE id = ? AND session_id = ?",
                        (patient_id, session_id)).fetchone()
        return _bed(con, p) if p else None


def bed_keyterms(b) -> list[str]:
    return keyterms_for(b["name"], [f["keyterms"] for f in b["facts"]])


def _save_results(con, clip_id, results):
    for fact_id, (m, c, result) in results.items():
        con.execute(
            "INSERT INTO results (clip_id, fact_id, mentioned, contradicted, result)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT (clip_id, fact_id) DO UPDATE SET"
            " mentioned = excluded.mentioned, contradicted = excluded.contradicted,"
            " result = excluded.result", (clip_id, fact_id, m, c, result))


def add_clip(b, transcript, language, source, results) -> int:
    with connect() as con:
        clip_id = con.execute(
            "INSERT INTO clips (patient_id, handover, transcript, language, source)"
            " VALUES (?, ?, ?, ?, ?)",
            (b["id"], b["handover"], transcript, language, source)).lastrowid
        _save_results(con, clip_id, results)
        return clip_id


def recheck_clip(b, clip_id, transcript, edited, results):
    with connect() as con:
        # Taps answered the old picture. The new scores may show a contradiction.
        con.execute("UPDATE results SET confirmed_by_tap = 0 WHERE clip_id IN"
                    " (SELECT id FROM clips WHERE patient_id = ? AND handover = ?)",
                    (b["id"], b["handover"]))
        if edited:  # the old scores were about different words
            con.execute("DELETE FROM results WHERE clip_id = ?", (clip_id,))
            con.execute("UPDATE clips SET transcript = ? WHERE id = ?", (transcript, clip_id))
        _save_results(con, clip_id, results)


def confirm(b, fact_id):
    """Attach the tap to the newest clip, so later clips can still overrule it."""
    with connect() as con:
        con.execute("UPDATE results SET confirmed_by_tap = 1 WHERE fact_id = ? AND clip_id = ?",
                    (fact_id, b["clips"][-1]["id"]))


def save_suggestions(b, items):
    """An updated fact stays critical if the old one was."""
    h = b["handover"]
    with connect() as con:
        for s in items:
            old = None
            if s["action"] in ("update", "resolve"):
                old = con.execute("SELECT * FROM facts WHERE id = ? AND patient_id = ?",
                                  (s["fact_id"], b["id"])).fetchone()
                con.execute("UPDATE facts SET status = 'resolved', until_handover = ? WHERE id = ?",
                            (h, s["fact_id"]))
            if s["action"] in ("add", "update"):
                con.execute(
                    "INSERT INTO facts (patient_id, text, spoken, category, importance, from_handover)"
                    " VALUES (?, ?, ?, ?, ?, ?)",
                    (b["id"], s["text"], s["text"], old["category"] if old else "observation",
                     "critical" if old and old["importance"] == "critical" else s["importance"],
                     h + 1))


def next_handover(b):
    with connect() as con:
        con.execute("UPDATE patients SET handover = ? WHERE id = ? AND handover = ?",
                    (b["handover"] + 1, b["id"], b["handover"]))
