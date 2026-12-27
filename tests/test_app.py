"""The whole flow with Sarvam replaced by simple fakes. No network."""
import httpx
import pytest
from fastapi.testclient import TestClient

from app import db, main, sarvam, speech

SAY, SKIP, DENY = (0.95, 0.01), (0.02, 0.01), (0.02, 0.95)
WORDS = {"penicillin": "allergic", "blood": "blood test", "diabetes": "sugar", "drip": "drip"}


def fake_check(transcript, facts, patient, client=None):
    text, scores = transcript.lower(), {}
    for fact in facts:
        word = next((v for k, v in WORDS.items() if k in fact["text"]), fact["text"].lower())
        scores[fact["id"]] = SAY if word in text else SKIP
        if "penicillin" in fact["text"] and "no allergies" in text:
            scores[fact["id"]] = DENY
    return {"scores": scores, "input_tokens": 1}


def fake_prism(state, questions):
    """Answers for the learn step: fever is new, the blood test is done, diabetes is known."""
    out = {}
    for key, q in questions.items():
        ask, kind = q["instructions"].lower(), key.split("_")[0]
        if kind == "about":
            entry = next((k for k, v in q["criteria"].items() if "blood" in v and "blood" in ask), None)
            entry = entry or next((k for k, v in q["criteria"].items() if "diabetes" in v and "diabetes" in ask), None)
            out[key] = entry or "none"
        elif kind == "done":
            out[key] = 0.95 if "blood" in ask else 0.02
        elif kind == "changed":
            out[key] = 0.02
        elif kind == "known":
            out[key] = 0.97 if "diabetes" in ask else 0.02
        else:
            out[key] = 0.95
    return out


def broken(*_args, **_kwargs):
    raise sarvam.SarvamError("down")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(sarvam, "check_facts", fake_check)
    monkeypatch.setattr(sarvam, "speak", lambda text: "bXAz")
    monkeypatch.setattr(sarvam, "transcribe", broken)
    monkeypatch.setattr(sarvam, "chat_json", broken)
    monkeypatch.setattr(sarvam, "ask_prism", fake_prism)
    speech._cache.clear()
    with TestClient(main.app) as c:
        c.post("/api/session")
        yield c


def bed4(client):
    return client.get("/api/ward").json()["beds"][3]


def say(client, text):
    r = client.post(f"/api/beds/{bed4(client)['id']}/clip", data={"text": text})
    assert r.status_code == 200, r.text
    return r.json()["bed"]


def results(bed):
    return [f["result"] for f in bed["facts"]]


def test_missing_allergy_is_red_then_green(client):
    bed = say(client, "Ramesh, sugar patient, drip running")
    assert bed["colour"] == "red" and results(bed) == ["MISSED", "MISSED", "SAID", "SAID"]
    spoken = client.get(f"/api/beds/{bed['id']}/speech").json()
    assert spoken == {"text": "Bed 4. Not mentioned: penicillin allergy, and blood test due at 8 pm.",
                      "audio": "bXAz"}
    bed = say(client, "He is allergic to penicillin and blood test pending")
    assert bed["colour"] == "green"
    assert client.get(f"/api/beds/{bed['id']}/speech").json()["text"] is None


def test_contradiction_is_wrong_and_can_be_fixed(client):
    bed = say(client, "sugar, drip, blood test, no allergies")
    assert bed["facts"][0]["result"] == "WRONG" and bed["colour"] == "red"
    assert "Does not match the record: penicillin allergy." in client.get(
        f"/api/beds/{bed['id']}/speech").json()["text"]
    assert say(client, "sorry, allergic to penicillin")["colour"] == "green"


def test_prism_failure_is_never_said_and_retry_works(client, monkeypatch):
    monkeypatch.setattr(sarvam, "check_facts", broken)
    bed = say(client, "allergic, blood test, sugar, drip")
    assert set(results(bed)) == {"NOT_CHECKED"} and bed["colour"] == "grey"
    assert bed["clips"][0]["unchecked"]
    monkeypatch.setattr(sarvam, "check_facts", fake_check)
    url = f"/api/beds/{bed['id']}/clips/{bed['clips'][0]['id']}/recheck"
    bed = client.post(url, json={}).json()["bed"]
    assert bed["colour"] == "green" and not bed["clips"][0]["unchecked"]


def test_failed_fix_clip_cannot_leave_the_card_green(client, monkeypatch):
    assert say(client, "allergic, blood test, sugar, drip")["colour"] == "green"
    monkeypatch.setattr(sarvam, "check_facts", broken)
    assert say(client, "actually no allergies")["colour"] == "grey"


def test_editing_the_text_replaces_the_scores(client):
    bed = say(client, "allergic, blood test, sugar, drip")
    url = f"/api/beds/{bed['id']}/clips/{bed['clips'][0]['id']}/recheck"
    bed = client.post(url, json={"text": "sugar, drip, blood test"}).json()["bed"]
    assert results(bed) == ["MISSED", "SAID", "SAID", "SAID"]


def test_tap_clears_but_is_not_said(client):
    bed = say(client, "blood test, sugar, drip")
    bed = client.post(f"/api/beds/{bed['id']}/confirm", json={"fact_id": bed["facts"][0]["id"]}).json()["bed"]
    assert bed["colour"] == "green"
    assert (bed["facts"][0]["result"], bed["facts"][0]["confirmed"]) == ("MISSED", True)


def test_learned_fact_is_checked_next_time(client, monkeypatch):
    bed = say(client, "allergic, blood test done, sugar, drip, fever this evening")
    blood = bed["facts"][1]["id"]
    monkeypatch.setattr(sarvam, "chat_json", lambda *a: {"suggestions": [
        {"action": "add", "fact_id": None, "text": "Fever this evening", "quote": "Fever this  evening"},
        {"action": "resolve", "fact_id": blood, "text": "Blood test done", "quote": "blood test done"},
        {"action": "add", "fact_id": None, "text": "Has a cough", "quote": "bad cough"},
        {"action": "resolve", "fact_id": bed["facts"][2]["id"], "text": "Has diabetes", "quote": "sugar"},
        {"action": "same", "fact_id": bed["facts"][2]["id"], "text": "Diabetes", "quote": "sugar"},
        {"action": "update", "fact_id": 9999, "text": "Drip stopped", "quote": "drip"},
    ]})
    base = f"/api/beds/{bed['id']}"
    found = client.post(base + "/suggest").json()["suggestions"]
    assert [s["text"] for s in found] == ["Fever this evening", "blood test due at 8 pm"]
    found[0]["importance"] = "critical"
    bed = client.post(base + "/facts", json={"items": found}).json()["bed"]
    assert bed["colour"] == "green" and len(bed["facts"]) == 4  # today's card does not change
    bed = client.post(base + "/next").json()["bed"]
    assert bed["colour"] == "none" and "Fever this evening" in [f["text"] for f in bed["facts"]]
    assert blood not in [f["id"] for f in bed["facts"]]
    bed = say(client, "allergic, sugar, drip")
    assert bed["colour"] == "red" and bed["facts"][-1]["result"] == "MISSED"


def test_no_suggestions_when_prism_is_down(client, monkeypatch):
    bed = say(client, "fever this evening")
    monkeypatch.setattr(sarvam, "chat_json", lambda *a: {"suggestions": [
        {"action": "add", "fact_id": None, "text": "Fever", "quote": "fever this evening"}]})
    monkeypatch.setattr(sarvam, "ask_prism", lambda s, q: dict.fromkeys(q))  # no scores
    assert client.post(f"/api/beds/{bed['id']}/suggest").json()["suggestions"] == []
    monkeypatch.setattr(sarvam, "ask_prism", broken)
    assert client.post(f"/api/beds/{bed['id']}/suggest").status_code == 502


def test_server_rejects_invented_suggestions(client):
    bed = say(client, "sugar")
    r = client.post(f"/api/beds/{bed['id']}/facts", json={"items": [
        {"action": "add", "text": "Has a cough", "quote": "bad cough"}]})
    assert r.status_code == 422 and not bed4(client)["upcoming"]


def test_wards_are_private(client):
    mine = bed4(client)["id"]
    with TestClient(main.app) as other:
        assert other.get("/api/ward").status_code == 401
        other.post("/api/session")
        assert other.post(f"/api/beds/{mine}/clip", data={"text": "hi"}).status_code == 404
        assert other.get(f"/api/beds/{mine}/speech").status_code == 404


def test_limits(client, monkeypatch):
    monkeypatch.setattr(main, "SESSION_CHECKS", 1)
    say(client, "sugar")
    url = f"/api/beds/{bed4(client)['id']}/clip"
    assert client.post(url, data={"text": "sugar"}).status_code == 429
    client.post("/api/reset")  # a reset must not refill the allowance
    assert client.post(f"/api/beds/{bed4(client)['id']}/clip", data={"text": "x"}).status_code == 429
    monkeypatch.setattr(main, "SESSION_CHECKS", 40)
    monkeypatch.setattr(main, "DAILY_CALLS", 0)
    assert client.post(f"/api/beds/{bed4(client)['id']}/clip", data={"text": "x"}).status_code == 429


def test_audio_path_and_failures(client, monkeypatch):
    url = f"/api/beds/{bed4(client)['id']}/clip"
    clip = {"audio": ("clip.webm", b"abc", "audio/webm;codecs=opus")}
    assert client.post(url, files=clip).status_code == 502
    seen = {}

    def hear(audio, filename, mime, keyterms):
        seen.update(filename=filename, mime=mime, keyterms=keyterms)
        return {"transcript": seen.get("say", ""), "language": "kn-IN"}

    monkeypatch.setattr(sarvam, "transcribe", hear)
    assert client.post(url, files=clip).status_code == 422  # nothing heard
    seen["say"] = "sugar"
    assert client.post(url, files=clip).json()["bed"]["clips"][0]["source"] == "voice"
    assert (seen["filename"], seen["mime"]) == ("clip.webm", "audio/webm")
    assert seen["keyterms"] == ["Ramesh"]  # never facts: a hint can put words in
    assert client.post(url, files={"audio": ("a.txt", b"x", "text/plain")}).status_code == 415
    assert client.post(url, data={"text": "  "}).status_code == 422


def test_speech_falls_back_to_text(client, monkeypatch):
    bed = say(client, "sugar")
    monkeypatch.setattr(sarvam, "speak", broken)
    spoken = client.get(f"/api/beds/{bed['id']}/speech").json()
    assert spoken["text"].startswith("Bed 4.") and spoken["audio"] is None


def tap(client, bed, index=0):
    r = client.post(f"/api/beds/{bed['id']}/confirm", json={"fact_id": bed["facts"][index]["id"]})
    return r.json()["bed"]


def test_a_tap_cannot_hide_a_contradiction_found_by_a_retry(client, monkeypatch):
    say(client, "blood test, sugar, drip")
    monkeypatch.setattr(sarvam, "check_facts", broken)
    bed = tap(client, say(client, "no allergies"))
    assert bed["colour"] == "grey"  # cleared by tap, but the second clip is still unchecked
    monkeypatch.setattr(sarvam, "check_facts", fake_check)
    url = f"/api/beds/{bed['id']}/clips/{bed['clips'][1]['id']}/recheck"
    bed = client.post(url, json={}).json()["bed"]
    assert bed["colour"] == "red" and bed["facts"][0]["result"] == "WRONG"


def test_a_tap_cannot_hide_a_contradiction_in_an_edited_clip(client):
    say(client, "blood test, sugar, drip")
    bed = tap(client, say(client, "nothing else"))
    assert bed["colour"] == "green"
    url = f"/api/beds/{bed['id']}/clips/{bed['clips'][0]['id']}/recheck"
    bed = client.post(url, json={"text": "blood test, sugar, drip, no allergies"}).json()["bed"]
    assert bed["colour"] == "red"


def test_updating_a_critical_fact_keeps_it_critical(client):
    bed = say(client, "allergic, sugar, drip, blood test at 9")
    items = [{"action": "update", "fact_id": bed["facts"][1]["id"], "text": "blood test due at 9 pm",
              "quote": "blood test at 9", "importance": "normal"}]
    bed = client.post(f"/api/beds/{bed['id']}/facts", json={"items": items}).json()["bed"]
    assert bed["upcoming"][0]["importance"] == "critical"


def test_a_bed_cannot_hold_endless_facts(client):
    bed = say(client, "sugar")
    items = [{"action": "add", "text": f"New fact {i}", "quote": "sugar"} for i in range(17)]
    url = f"/api/beds/{bed['id']}/facts"
    assert client.post(url, json={"items": items}).status_code == 422
    assert client.post(url, json={"items": items[:16]}).status_code == 200
    assert client.post(url, json={"items": items[16:]}).status_code == 422


def test_replaying_speech_is_free_and_new_speech_is_capped(client, monkeypatch):
    spoken = []
    monkeypatch.setattr(sarvam, "speak", lambda text: spoken.append(text) or "bXAz")
    monkeypatch.setattr(main, "SESSION_SPEECH", 1)
    url = f"/api/beds/{say(client, 'sugar')['id']}/speech"
    assert all(client.get(url).json()["audio"] for _ in range(5)) and len(spoken) == 1
    say(client, "allergic")
    assert client.get(url).json()["audio"] is None and len(spoken) == 1


def test_large_upload_without_a_length_is_refused(client):
    def endless():
        for _ in range(60):
            yield b"x" * 100_000
    r = client.post(f"/api/beds/{bed4(client)['id']}/clip", content=endless(),
                    headers={"content-type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413


def test_only_one_check_at_a_time(client):
    with main.one_at_a_time(client.cookies["ward"]):
        r = client.post(f"/api/beds/{bed4(client)['id']}/clip", data={"text": "sugar"})
        assert r.status_code == 409
    say(client, "sugar")


REAL_CHECK = sarvam.check_facts


def test_every_attempt_counts_and_odd_answers_are_not_scores(client, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "fake")
    monkeypatch.setattr(sarvam, "RETRY_PAUSE_SECONDS", 0)
    monkeypatch.setattr(main, "DAILY_CALLS", 3)
    replies = [httpx.Response(503), httpx.Response(200, json={"answers": {"1_mentioned": 0.9}}),
               httpx.Response(200, json={"answers": [1]})]
    fake = httpx.Client(transport=httpx.MockTransport(lambda _request: replies.pop(0)))
    facts = [{"id": "1", "text": "x"}]
    for _ in range(2):  # three attempts in total
        assert REAL_CHECK("t", facts, {"name": "Ramesh", "bed": 4}, fake)["scores"] == {"1": (None, None)}
    with pytest.raises(sarvam.SarvamError, match="daily limit"):
        REAL_CHECK("t", facts, {"name": "Ramesh", "bed": 4}, fake)


def test_prism_is_told_whose_handover_it_is():
    patient = {"name": "Ramesh", "bed": 4}
    questions = sarvam.build_questions([{"id": "f1", "text": "allergic to penicillin"}], patient)
    assert all("Ramesh (bed 4)" in q["instructions"] for q in questions.values())
    assert "Ramesh in bed 4" in sarvam.handover_state("hello", patient)
