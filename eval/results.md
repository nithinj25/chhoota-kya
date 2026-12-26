# Results

Written by `eval/run_eval.py`. The texts were written by the builder, not taken from real handovers.

The 20 kept-aside texts have been run three times, all on 26 December 2026. The question wording changed after the first run (live use showed "eight o'clock" was not matched to 8 pm) and after the second (hard cases showed that a fact said about another patient was credited to this one). Each wording was chosen on the tuning texts and the hard cases, not on these 20.

<!-- messy -->
## Hard cases (used to choose the wording, so not independent)

73 handovers, run 26 December 2026, limits 0.7 and 0.2.

| Measure | Result |
|---|---|
| Gaps caught | 67 of 74 (91%) |
| Dangerous misses (left out, called SAID) | 0 of 74 (0%) |
| Wrong facts caught | 24 of 24 (100%) |
| Wrong facts called SAID | 0 of 24 (0%) |
| False alarms (said, called MISSED or WRONG) | 3 of 181 (2%) |
| Unsure | 13 of 279 (5%) |
| Not checked | 0 of 279 (0%) |
| Time per handover (Prism only) | median 0.12 s, slowest 0.39 s |

Every fact it did not get right:

- x04, bed 4, *allergic to penicillin*: should be MISSED, got UNSURE
- x04, bed 4, *IV drip is running*: should be SAID, got WRONG
- x06, bed 4, *blood test due at 8 pm*: should be MISSED, got UNSURE
- x15, bed 4, *allergic to penicillin*: should be SAID, got UNSURE
- x15, bed 4, *blood test due at 8 pm*: should be SAID, got UNSURE
- x29, bed 1, *fall risk, must not walk alone*: should be SAID, got UNSURE
- x32, bed 1, *fall risk, must not walk alone*: should be SAID, got MISSED
- x38, bed 2, *NPO, nothing to eat or drink after midnight (12 am)*: should be SAID, got WRONG
- x38, bed 2, *has appendix pain*: should be SAID, got UNSURE
- x41, bed 2, *IV fluids are running*: should be MISSED, got UNSURE
- x42, bed 2, *has appendix pain*: should be SAID, got UNSURE
- x45, bed 3, *is on oxygen*: should be MISSED, got UNSURE
- y02, bed 1, *fall risk, must not walk alone*: should be MISSED, got UNSURE
- y05, bed 3, *is on oxygen*: should be MISSED, got UNSURE
- y06, bed 3, *daughter visits at 8 pm*: should be MISSED, got UNSURE
- n10, bed 2, *NPO, nothing to eat or drink after midnight (12 am)*: should be SAID, got UNSURE
<!-- end messy -->

<!-- test -->
## Typed handovers (20 kept aside)

20 handovers, run 26 December 2026, limits 0.7 and 0.2.

| Measure | Result |
|---|---|
| Gaps caught | 13 of 13 (100%) |
| Dangerous misses (left out, called SAID) | 0 of 13 (0%) |
| Wrong facts caught | 4 of 4 (100%) |
| Wrong facts called SAID | 0 of 4 (0%) |
| False alarms (said, called MISSED or WRONG) | 0 of 63 (0%) |
| Unsure | 1 of 80 (1%) |
| Not checked | 0 of 80 (0%) |
| Time per handover (Prism only) | median 0.12 s, slowest 0.30 s |

Every fact it did not get right:

- 53, bed 4, *blood test due at 8 pm*: should be SAID, got UNSURE
<!-- end test -->
