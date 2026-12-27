"""Step 2: does giving Saaras the patient's name help? Prints each recording heard both ways.

Put clips in recordings/ first, then:  python -m scripts.step2_speech
"""
import sys
from concurrent.futures import ThreadPoolExecutor

from app.sarvam import SarvamError
from eval.run_eval import hear, load_voice


def both(case):
    out = []
    for with_keyterms in (False, True):
        try:
            out.append(hear(case, with_keyterms) or "(nothing heard)")
        except SarvamError as error:
            out.append(f"FAILED: {error}")
    return case, out


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    cases = load_voice()
    if not cases:
        print("No recordings found. See recordings/README.md.")
        return 1
    with ThreadPoolExecutor(3) as pool:
        for case, (plain, helped) in pool.map(both, cases):
            print(f"\n{case['path'].name} (bed {case['bed']})\n  without name: {plain}\n  with name:    {helped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
