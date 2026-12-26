"""Step 1: can Prism tell "said" from "left out"?

Run from the project folder:  python -m scripts.step1_prism
"""
import sys
import time

import httpx

from app.decide import HIGH, LOW
from app.sarvam import TIMEOUT_SECONDS, SarvamError, check_facts
from app.seed import facts_for, patient_in

FACTS = facts_for(4)

# The truth for f1..f4, written by hand: S = said, L = left out, W = said wrongly.
# Kannada words use Kannada script in one example because Saaras "codemix" does too.
HANDOVERS = [
    ("English, complete", "SSSS",
     "Bed 4, Ramesh. He is diabetic and his IV drip is going. He is allergic to "
     "penicillin, and he has a blood test at 8 tonight."),
    ("English, two left out", "LLSS",
     "Ramesh in bed 4 is a diabetic patient. The drip is running. He had fever this evening."),
    ("Hinglish, allergy left out", "LSSS",
     "Ramesh ko sugar hai, drip chal rahi hai, aur raat aath baje blood test karna hai."),
    ("Kannada-English, two left out", "LLSS",
     "Ramesh, sugar patient, drip nadeetide, fever banthu evening."),
    ("Kannada-English, allergy wrong", "WSSS",
     "Ramesh sugar patient. Drip ನಡೀತಿದೆ. ಯಾವ allergy ಇಲ್ಲ. ರಾತ್ರಿ ಎಂಟು ಗಂಟೆಗೆ blood test ಇದೆ."),
]
TRUTH = {"S": "said", "L": "LEFT OUT", "W": "SAID WRONG"}


def show(value):
    return " n/a" if value is None else f"{value:.2f}"


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    mentioned = {"S": [], "L": [], "W": []}
    contradicted = {"S": [], "L": [], "W": []}
    missing = tokens = 0

    with httpx.Client(timeout=TIMEOUT_SECONDS) as client:
        for name, truth, text in HANDOVERS:
            start = time.perf_counter()
            try:
                result = check_facts(text, FACTS, patient_in(4), client=client)
            except SarvamError as error:
                print(f"\nStopped at '{name}': {error}")
                return 1
            seconds = time.perf_counter() - start
            tokens += result["input_tokens"] or 0
            print(f"\n{name}  ({seconds:.2f} s)\n  {text}")
            print(f"  {'fact':<26}{'truth':<12}{'mentioned':>9}{'contradicted':>14}")
            for fact, label in zip(FACTS, truth, strict=True):
                m, c = result["scores"][fact["id"]]
                print(f"  {fact['text']:<26}{TRUTH[label]:<12}{show(m):>9}{show(c):>14}")
                if m is None or c is None:
                    missing += 1
                    continue
                mentioned[label].append(m)
                contradicted[label].append(c)

    print(f"\nInput tokens in total: {tokens}")
    if missing:
        print(f"NOT PROVEN: {missing} facts came back without a score.")
        return 1

    low_said, high_left = min(mentioned["S"]), max(mentioned["L"])
    high_ok, low_wrong = max(contradicted["S"] + contradicted["L"]), min(contradicted["W"])
    print(f"Mentioned:    lowest 'said' {low_said:.2f}, highest 'left out' {high_left:.2f}")
    print(f"Contradicted: lowest 'wrong' {low_wrong:.2f}, highest of the rest {high_ok:.2f}")
    # Same limits as section 5 of the README.
    passed = low_said >= HIGH and high_left <= LOW and low_wrong >= HIGH and high_ok < LOW
    print(f"PASS: clear gap at the {HIGH} / {LOW} limits." if passed
          else f"NOT CLEAR at the {HIGH} / {LOW} limits: look at the rows above and fix the wording.")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
