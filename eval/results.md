# Results

Written by `eval/run_eval.py`. The texts were written by the builder, not taken from real handovers.

The 20 kept-aside texts have been run twice, both on 26 December 2026. After the first run (13 of 13 gaps, 4 of 4 wrong facts, 0 of 63 false alarms, 1 of 80 unsure) the question wording was changed because live use showed that "eight o'clock" was not matched to 8 pm. The new wording was chosen on the tuning texts and extra time phrases, not on these 20.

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
| Time per handover (Prism only) | median 0.13 s, slowest 0.32 s |

Every fact it did not get right:

- 53, bed 4, *blood test due at 8 pm*: should be SAID, got UNSURE
<!-- end test -->
