# Step B: results

2016 runs, 4 models, 7 settings, 36 tasks. Expiry: starts at 16 steps, x2 when the same failure comes back after expiry, cap 128.

## Runs completed

| setting | Step 4 tasks (13) | Step 2 tasks (12) | earlier tasks (11) | wrong warnings | missed warnings | repeats that ran | tokens |
|---|--:|--:|--:|--:|--:|--:|--:|
| without PFTI | 78/104 (75%) | 28/96 (29%) | 76/88 (86%) | 0 | – | 302 | 1,956,621 |
| current PFTI | 66/104 (63%) | 44/96 (46%) | 68/88 (77%) | 90 | 16 | 106 | 2,263,724 |
| new PFTI | 80/104 (77%) | 54/96 (56%) | 66/88 (75%) | 22 | 14 | 102 | 2,090,358 |
| new, no classifier | 75/104 (72%) | 54/96 (56%) | 70/88 (80%) | 54 | 6 | 80 | 2,172,038 |
| new, no expiry | 72/104 (69%) | 52/96 (54%) | 70/88 (80%) | 62 | 8 | 60 | 2,146,602 |
| new, old matching | 72/104 (69%) | 52/96 (54%) | 68/88 (77%) | 36 | 34 | 90 | 2,084,808 |
| new, no 'what worked' | 78/104 (75%) | 48/96 (50%) | 71/88 (81%) | 22 | 14 | 104 | 2,153,915 |

## Differences, task as the unit

Runs completed, B minus A; 95% interval (bootstrap over tasks); exact randomization p.

| A to B | Step 4 tasks | Step 2 tasks | earlier tasks | all tasks |
|---|---|---|---|---|
| without PFTI to current PFTI | -12 [-34, +10] p=0.43 | +16 [+2, +32] p=0.16 | -8 [-18, +0] p=0.25 | -4 [-34, +28] p=0.90 |
| without PFTI to new PFTI | +2 [-10, +14] p=1.00 | +26 [+8, +46] p=0.03 | -10 [-22, +2] p=0.25 | +18 [-10, +48] p=0.31 |
| current PFTI to new PFTI | +14 [-12, +38] p=0.37 | +10 [+2, +20] p=0.12 | -2 [-12, +6] p=1.00 | +22 [-6, +50] p=0.18 |
| new PFTI to new, no classifier | -5 [-15, +4] p=0.50 | +0 [+0, +0] p=1.00 | +4 [+0, +10] p=0.50 | -1 [-13, +10] p=1.00 |
| new PFTI to new, no expiry | -8 [-28, +12] p=0.62 | -2 [-6, +0] p=1.00 | +4 [+0, +10] p=0.50 | -6 [-28, +16] p=0.76 |
| new PFTI to new, old matching | -8 [-20, +6] p=0.41 | -2 [-6, +0] p=1.00 | +2 [+0, +6] p=1.00 | -8 [-22, +6] p=0.44 |
| new PFTI to new, no 'what worked' | -2 [-6, +0] p=1.00 | -6 [-18, +0] p=1.00 | +5 [+0, +10] p=0.25 | -3 [-18, +9] p=0.87 |

Tokens, without to new PFTI, all tasks: +133737 [+34670, +231053] p=0.01.

## Step 4 tasks, one by one

| task | without PFTI | current PFTI | new PFTI | new, no classifier | new, no expiry | new, old matching | new, no 'what worked' |
|---|--:|--:|--:|--:|--:|--:|--:|
| own_code | 8/8 | 6/8 | 8/8 | 6/8 | 8/8 | 8/8 | 8/8 |
| own_query | 8/8 | 6/8 | 8/8 | 4/8 | 8/8 | 8/8 | 8/8 |
| shared_schema (counter-case) | 4/8 | 6/8 | 4/8 | 6/8 | 4/8 | 4/8 | 4/8 |
| fixed_ratelimit | 8/8 | 2/8 | 8/8 | 8/8 | 2/8 | 8/8 | 8/8 |
| fixed_table | 8/8 | 4/8 | 8/8 | 8/8 | 2/8 | 8/8 | 8/8 |
| still_broken (counter-case) | 2/8 | 8/8 | 2/8 | 2/8 | 8/8 | 2/8 | 2/8 |
| reword_counter (counter-case) | 8/8 | 8/8 | 4/8 | 4/8 | 4/8 | 8/8 | 4/8 |
| reword_endpoint | 4/8 | 4/8 | 4/8 | 4/8 | 4/8 | 2/8 | 4/8 |
| reword_table | 6/8 | 6/8 | 6/8 | 6/8 | 6/8 | 6/8 | 6/8 |
| reword_tool | 4/8 | 4/8 | 8/8 | 8/8 | 8/8 | 4/8 | 8/8 |
| lookalike_disk (counter-case) | 2/8 | 4/8 | 4/8 | 3/8 | 2/8 | 2/8 | 2/8 |
| lookalike_size | 8/8 | 6/8 | 8/8 | 8/8 | 8/8 | 6/8 | 8/8 |
| lookalike_subfolder | 8/8 | 2/8 | 8/8 | 8/8 | 8/8 | 6/8 | 8/8 |

New PFTI: 6 warnings re-activated because the same failure came back after expiry; 71 matches skipped as expired; 37 warnings ended by a teammate's success.

Pass 1 and pass 2 agreed in 100% of 1008 cells.

## Read with care

- Design work, not a confirmation: Step 5 tests the frozen design on tasks we did not write.
- Temperature 0: passes are near-copies, so every interval uses the task as the unit.
- The Step 4 tasks were built to test these changes; the four counter-cases are the fair check.
