"""Measure how well the checks work.

  python -m eval.run_eval tune    40 texts: shows which limits work best
  python -m eval.run_eval test    20 texts: the numbers to report
  python -m eval.run_eval messy   73 hard texts: other patients, corrections, slang
  python -m eval.run_eval voice   your clips in recordings/, answers in eval/voice.csv

`test`, `messy` and `voice` write their numbers into eval/results.md.
"""
import csv
import json
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from app import sarvam
from app.decide import HIGH, LOW, MISSED, NOT_CHECKED, SAID, UNSURE, WRONG, decide
from app.seed import facts_for, keyterms_for, patient_in

HERE = Path(__file__).resolve().parent
RECORDINGS = HERE.parent / "recordings"
MIMES = {".m4a": "audio/mp4", ".mp4": "audio/mp4", ".mp3": "audio/mpeg", ".wav": "audio/wav",
         ".ogg": "audio/ogg", ".opus": "audio/ogg", ".webm": "audio/webm"}
LETTERS = {"S": SAID, "M": MISSED, "W": WRONG}
TITLES = {"test": "Typed handovers (20 kept aside)", "voice": "Voice recordings",
          "messy": "Hard cases (used to choose the wording, so not independent)"}
WORKERS = 4  # stays well under 120 requests a minute


def load_texts(split):
    if split == "messy":
        return [json.loads(x) for x in (HERE / "messy.jsonl").read_text(encoding="utf-8").splitlines()]
    lines = (HERE / "handovers.jsonl").read_text(encoding="utf-8").splitlines()
    return [c for c in map(json.loads, lines) if c["split"] == split]


def load_voice():
    cases = []
    with open(HERE / "voice.csv", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            path = next((p for p in sorted(RECORDINGS.glob(row["file"] + ".*"))
                         if p.suffix.lower() in MIMES), None)
            if path:
                cases.append({"id": row["file"], "bed": int(row["bed"]), "path": path,
                              "expected": {f"f{i}": LETTERS[x] for i, x in enumerate(row["truth"], 1)}})
    return cases


def hear(case, with_keyterms=True):
    bed = patient_in(case["bed"])
    terms = keyterms_for(bed["name"], [f["keyterms"] for f in bed["facts"]]) if with_keyterms else []
    path = case["path"]
    return sarvam.transcribe(path.read_bytes(), path.name, MIMES[path.suffix.lower()], terms)["transcript"]


def score(case):
    start = time.perf_counter()
    try:
        text = case.get("text") or hear(case)
        if not text:
            raise sarvam.SarvamError("no words were heard")
        scores = sarvam.check_facts(text, facts_for(case["bed"]), patient_in(case["bed"]))["scores"]
        error = None
    except sarvam.SarvamError as problem:
        text, scores, error = case.get("text", ""), {k: (None, None) for k in case["expected"]}, str(problem)
    return {**case, "text": text, "scores": scores, "error": error, "seconds": time.perf_counter() - start}


def measure(cases, high=HIGH, low=LOW):
    pairs = [(want, decide(*c["scores"][fact], high, low))
             for c in cases for fact, want in c["expected"].items()]
    groups = {w: [got for want, got in pairs if want == w] for w in (SAID, MISSED, WRONG)}
    return {
        "Gaps caught": (groups[MISSED].count(MISSED), len(groups[MISSED])),
        "Dangerous misses (left out, called SAID)": (groups[MISSED].count(SAID), len(groups[MISSED])),
        "Wrong facts caught": (groups[WRONG].count(WRONG), len(groups[WRONG])),
        "Wrong facts called SAID": (groups[WRONG].count(SAID), len(groups[WRONG])),
        "False alarms (said, called MISSED or WRONG)":
            (sum(g in (MISSED, WRONG) for g in groups[SAID]), len(groups[SAID])),
        "Unsure": (sum(got == UNSURE for _, got in pairs), len(pairs)),
        "Not checked": (sum(got == NOT_CHECKED for _, got in pairs), len(pairs)),
    }


def as_text(pair):
    hit, total = pair
    return f"{hit} of {total}" + (f" ({100 * hit / total:.0f}%)" if total else "")


def show_tuning(cases):
    """Safest limits first: fewest facts called SAID by mistake, then fewest nuisances
    (false alarms plus unsure), then most gaps caught."""
    rows = []
    for high in (0.5, 0.6, 0.7, 0.8, 0.9, 0.95):
        for low in (0.05, 0.1, 0.2, 0.3, 0.4):
            m = list(measure(cases, high, low).values())
            rows.append((m[1][0] + m[3][0], m[4][0] + m[5][0], -m[0][0], high, low, m))
    rows.sort(key=lambda r: r[:3])
    print("\nBest limits on the 40 tuning texts (now: "
          f"{HIGH} / {LOW}). Change HIGH and LOW in app/decide.py.")
    print(f"{'high':>5}{'low':>6}{'called SAID by mistake':>25}{'false alarms':>15}{'unsure':>9}{'gaps caught':>14}")
    for bad, _, _, high, low, m in rows[:8]:
        print(f"{high:>5}{low:>6}{bad:>25}{m[4][0]:>15}{m[5][0]:>9}{m[0][0]:>8} of {m[0][1]}")


def report(name, title, cases):
    lines = [f"## {title}", "",
             f"{len(cases)} handovers, run {time.strftime('%d %B %Y')}, limits {HIGH} and {LOW}.", "",
             "| Measure | Result |", "|---|---|"]
    lines += [f"| {k} | {as_text(v)} |" for k, v in measure(cases).items()]
    times = [c["seconds"] for c in cases if not c["error"]]
    if times:
        what = "Speech to text plus Prism" if name == "voice" else "Prism only"
        lines.append(f"| Time per handover ({what}) | median {statistics.median(times):.2f} s, slowest {max(times):.2f} s |")
    mistakes = []
    for c in cases:
        for fact, want in c["expected"].items():
            got = decide(*c["scores"][fact])
            if got != want:
                text = facts_for(c["bed"])[int(fact[1:]) - 1]["text"]
                mistakes.append(f"- {c['id']}, bed {c['bed']}, *{text}*: should be {want}, got {got}")
    lines += ["", "Every fact it did not get right:", "", *(mistakes or ["- None"]), ""]
    body = "\n".join(lines)
    print("\n" + body)

    # Keep the other section of results.md when only one is rerun.
    path = HERE / "results.md"
    start, end = f"<!-- {name} -->", f"<!-- end {name} -->"
    old = path.read_text(encoding="utf-8") if path.exists() else (
        "# Results\n\nWritten by `eval/run_eval.py`. The texts were written by the builder, "
        "not taken from real handovers.\n\n"
        "The 20 kept-aside texts have been run three times, all on 26 December 2026. The question "
        "wording changed after the first run (live use showed \"eight o'clock\" was not matched to 8 pm) "
        "and after the second (hard cases showed that a fact said about another patient was credited to "
        "this one). Each wording was chosen on the tuning texts and the hard cases, not on these 20.\n")
    if start in old and end in old:
        old = old[:old.index(start)].rstrip() + "\n" + old[old.index(end) + len(end):]
    path.write_text(f"{old.rstrip()}\n\n{start}\n{body}{end}\n", encoding="utf-8", newline="\n")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    mode = sys.argv[1] if len(sys.argv) == 2 else ""
    if mode not in ("tune", "test", "messy", "voice"):
        print(__doc__)
        return 2
    cases = load_voice() if mode == "voice" else load_texts(mode)
    if not cases:
        print("No recordings found. See recordings/README.md.")
        return 1
    first = score(cases[0])  # stop early on a bad key instead of failing 40 times
    if first["error"]:
        print("Stopped on the first handover:", first["error"])
        return 1
    with ThreadPoolExecutor(WORKERS) as pool:
        cases = [first, *pool.map(score, cases[1:])]
    for c in cases:
        if c["error"]:
            print(f"{c['id']}: {c['error']}")
    (HERE / f"scores_{mode}.json").write_text(
        json.dumps(cases, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    if mode == "tune":
        for k, v in measure(cases).items():
            print(f"{k}: {as_text(v)}")
        show_tuning(cases)
    else:
        report(mode, TITLES[mode], cases)
    return 1 if any(c["error"] for c in cases) else 0


if __name__ == "__main__":
    raise SystemExit(main())
