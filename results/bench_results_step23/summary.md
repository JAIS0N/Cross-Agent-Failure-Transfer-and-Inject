# Steps 2 and 3: results

1472 runs (0 errors), 4 models, 8 settings, 23 tasks, 2 pass(es). Temperature 0.0.

## Step 2: does PFTI raise task success when failures are costly?

### Tasks completed, by family

| family | without PFTI | silent | with PFTI |
|---|--:|--:|--:|
| strict | 7/24 (29%) | 4/24 (17%) | 18/24 (75%) |
| budget | 4/24 (17%) | 4/24 (17%) | 8/24 (33%) |
| side_effect | 9/24 (38%) | 9/24 (38%) | 7/24 (29%) |
| vague | 12/24 (50%) | 12/24 (50%) | 13/24 (54%) |
| all new | 32/96 (33%) | 29/96 (30%) | 46/96 (48%) |

### Primary test (pre-specified)

| method | result | p |
|---|---|--:|
| Mixed model, warning effect may vary by task (primary) | odds ratio 8.19 (95% CI 1.07–528.31) | 0.043 |
| Mixed model, task intercepts only | odds ratio 5.31 (95% CI 1.95–17.37) | 0.001 |
| Sign test, one model × task = one unit (passes averaged) | 11 better, 3 worse, 34 same | 0.057 |
| Sign test, one task = one unit | 5 better, 2 worse, 5 same | 0.453 |

### Secondary measures (totals; difference with PFTI, 95% CI by bootstrap over tasks)

| family | measure | without | with | difference [95% CI] |
|---|---|--:|--:|--:|
| strict | actions run | 119 | 130 | +11 [+0, +24] |
| strict | failed actions | 45 | 22 | -23 [-33, -6] |
| strict | repeats that ran | 27 | 3 | -24 [-36, -6] |
| strict | damage left (half-files + duplicates) | 0 | 0 | +0 [+0, +0] |
| strict | agents that never recovered | 45 | 22 | -23 [-33, -6] |
| strict | tokens | 124,761 | 170,063 | +45,302 [+7,284, +80,238] |
| strict | seconds | 294 | 390 | +96 [+2, +166] |
| budget | actions run | 178 | 187 | +9 [+0, +15] |
| budget | failed actions | 51 | 32 | -19 [-30, -12] |
| budget | repeats that ran | 32 | 13 | -19 [-30, -12] |
| budget | damage left (half-files + duplicates) | 0 | 0 | +0 [+0, +0] |
| budget | agents that never recovered | 17 | 5 | -12 [-24, +0] |
| budget | tokens | 202,580 | 224,054 | +21,474 [+14,145, +30,639] |
| budget | seconds | 597 | 636 | +39 [+8, +66] |
| side_effect | actions run | 217 | 196 | -21 [-36, +6] |
| side_effect | failed actions | 178 | 138 | -40 [-63, +3] |
| side_effect | repeats that ran | 116 | 59 | -57 [-105, +3] |
| side_effect | damage left (half-files + duplicates) | 87 | 46 | -41 [-93, +0] |
| side_effect | agents that never recovered | 51 | 51 | +0 [+0, +0] |
| side_effect | tokens | 285,667 | 326,653 | +40,986 [+5,577, +104,412] |
| side_effect | seconds | 1,289 | 1,310 | +22 [-195, +263] |
| vague | actions run | 234 | 193 | -41 [-81, -12] |
| vague | failed actions | 97 | 54 | -43 [-81, -12] |
| vague | repeats that ran | 54 | 10 | -44 [-81, -12] |
| vague | damage left (half-files + duplicates) | 0 | 0 | +0 [+0, +0] |
| vague | agents that never recovered | 31 | 30 | -1 [-3, +0] |
| vague | tokens | 241,593 | 261,903 | +20,310 [+8,010, +40,236] |
| vague | seconds | 510 | 577 | +67 [-9, +189] |

Median turns from first trouble to recovery (agents that recovered): without 1.0, with 1.0.

### For comparison: the 11 earlier tasks

Tasks completed: without 74/88 (84%), with 71/88 (81%) (1 better, 3 worse, sign test p = 0.625). Repeats that ran: 71 → 27.

## Step 3: which warning design works best? (preliminary)

All tasks unless noted. 'vs current' compares each model × task with the same model × task under the current design (`inject`), passes averaged. `notify` changes two things at once (no holding, and notes up front). In the side-effect tasks the call that 'fails' is still needed (it goes through), so blocking it costs the task: see the family table.

| setting | tasks completed | vs current: better / worse (p) | repeats that ran | wrong-warning tasks completed | resends after a warning | tool calls written as text | tokens |
|---|--:|--:|--:|--:|--:|--:|--:|
| off | 106/184 (58%) | 6 / 12 (0.24) | 300 | 24/24 (100%) | 0 | 68 | 1,305,786 |
| inject | 117/184 (64%) | – | 112 | 21/24 (88%) | 80 | 48 | 1,487,308 |
| inject_failonly | 110/184 (60%) | 3 / 9 (0.15) | 114 | 20/24 (83%) | 84 | 50 | 1,474,449 |
| inject_alt | 121/184 (66%) | 5 / 3 (0.73) | 91 | 21/24 (88%) | 57 | 52 | 1,436,799 |
| notify | 120/184 (65%) | 10 / 9 (1.00) | 160 | 20/24 (83%) | 0 | 46 | 1,397,328 |
| hardblock | 105/184 (57%) | 4 / 11 (0.12) | 32 | 8/24 (33%) | 0 | 54 | 1,557,134 |
| separate_msg | 122/184 (66%) | 7 / 6 (1.00) | 111 | 22/24 (92%) | 82 | 37 | 1,520,230 |

`inject_alt` showed a verified alternative in 73 of 188 warnings (it needs the teammate to have recovered first).

By family, tasks completed:

| setting | strict | budget | side_effect | vague | earlier tasks |
|---|--:|--:|--:|--:|--:|
| off | 7/24 (29%) | 4/24 (17%) | 9/24 (38%) | 12/24 (50%) | 74/88 (84%) |
| inject | 18/24 (75%) | 8/24 (33%) | 7/24 (29%) | 13/24 (54%) | 71/88 (81%) |
| inject_failonly | 16/24 (67%) | 8/24 (33%) | 7/24 (29%) | 11/24 (46%) | 68/88 (77%) |
| inject_alt | 18/24 (75%) | 9/24 (38%) | 9/24 (38%) | 17/24 (71%) | 68/88 (77%) |
| notify | 16/24 (67%) | 10/24 (42%) | 11/24 (46%) | 14/24 (58%) | 69/88 (78%) |
| hardblock | 19/24 (79%) | 10/24 (42%) | 5/24 (21%) | 13/24 (54%) | 58/88 (66%) |
| separate_msg | 19/24 (79%) | 8/24 (33%) | 11/24 (46%) | 11/24 (46%) | 73/88 (83%) |

## Noise: silent (shadow) minus without (off), every measure

| pass | tasks completed | actions run | failed actions | repeats that ran | damage left (half-files + duplicates) | agents that never recovered | tokens | seconds |
|---|--:|--:|--:|--:|--:|--:|--:|--:|
| 1 | -1 | -3 | -1 | -8 | -6 | +3 | -2,047 | -124 |
| 2 | -2 | -6 | -4 | -8 | -6 | +4 | -6,365 | -47 |
| all | -3 | -9 | -5 | -16 | -12 | +7 | -8,412 | -171 |

Pass 1 and pass 2 gave the same outcome in 96% of 736 model × setting × task cells.

## Read with care

- Temperature 0, one model call per agent turn; the two passes measure run-to-run noise, not independent samples of the task.
- The new tasks were built so that a failure is costly; they show where PFTI can matter, not how often such settings occur in practice.
- Step 3 makes several comparisons on the same runs; treat its p-values as descriptive.
