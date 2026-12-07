# Step 4: results

1680 runs (0 errors), 4 models, 6 settings, 35 tasks, 2 pass(es).

## Tasks completed

| setting | Step 4 tasks | Step 2 tasks | earlier tasks | wrong warnings | missed warnings | repeats that ran | tokens |
|---|--:|--:|--:|--:|--:|--:|--:|
| without PFTI | 65/96 (68%) | 35/96 (36%) | 74/88 (84%) | 0 | – | 308 | 1,887,032 |
| current PFTI | 50/96 (52%) | 51/96 (53%) | 66/88 (75%) | 100 | 14 | 94 | 2,233,135 |
| new PFTI | 69/96 (72%) | 55/96 (57%) | 68/88 (77%) | 10 | 16 | 74 | 2,045,661 |
| new, no classifier | 71/96 (74%) | 54/96 (56%) | 69/88 (78%) | 46 | 10 | 67 | 2,076,479 |
| new, no expiry | 62/96 (65%) | 52/96 (54%) | 68/88 (77%) | 45 | 12 | 73 | 2,072,018 |
| new, old matching | 57/96 (59%) | 56/96 (58%) | 63/88 (72%) | 40 | 28 | 95 | 2,049,294 |

Wrong warning: a call held that would have worked. Repeat that ran: a call that failed the same way a teammate's call already had (same error naming the same folder, service or table, with any tool). Missed warning: such a repeat that ran with no warning. All counted by the environment's own check, over all tasks (analysis.json also keeps the Step 2 count, same tool only).

## Primary test (fixed before the run): new vs current PFTI, 12 Step 4 tasks

| method | result | p |
|---|---|--:|
| Mixed model, effect may vary by task (primary) | odds ratio 64.05; 95% interval not found: the effect differs so much between tasks that the model cannot pin it down (task-to-task spread at its limit: slope) | 0.155 |
| Mixed model, task intercepts only | odds ratio 4.92 (95% CI 2.09–12.92) | 0.000 |
| Sign test, one model × task = one unit (passes averaged) | 15 better, 5 worse, 28 same | 0.041 |
| Sign test, one task = one unit | 6 better, 2 worse, 4 same | 0.289 |
| Bootstrap over tasks | +19 runs [-5, +42] | – |

### Step 4 tasks, one by one (runs completed)

| group | task | without PFTI | current PFTI | new PFTI | new, no classifier | new, no expiry | new, old matching |
|---|---|--:|--:|--:|--:|--:|--:|
| own mistake | own_code | 8/8 | 4/8 | 8/8 | 6/8 | 8/8 | 8/8 |
| own mistake | own_query | 7/8 | 4/8 | 8/8 | 4/8 | 8/8 | 8/8 |
| own mistake | shared_schema (counter-case) | 4/8 | 6/8 | 4/8 | 6/8 | 4/8 | 4/8 |
| time passes | fixed_ratelimit | 8/8 | 2/8 | 8/8 | 8/8 | 0/8 | 8/8 |
| time passes | fixed_table | 8/8 | 2/8 | 8/8 | 8/8 | 2/8 | 8/8 |
| time passes | still_broken (counter-case) | 0/8 | 6/8 | 0/8 | 0/8 | 6/8 | 1/8 |
| different words | reword_endpoint | 4/8 | 3/8 | 5/8 | 7/8 | 6/8 | 3/8 |
| different words | reword_table | 6/8 | 6/8 | 6/8 | 6/8 | 6/8 | 6/8 |
| different words | reword_tool | 2/8 | 4/8 | 4/8 | 6/8 | 4/8 | 2/8 |
| look-alike | lookalike_disk (counter-case) | 2/8 | 2/8 | 2/8 | 4/8 | 2/8 | 2/8 |
| look-alike | lookalike_size | 8/8 | 8/8 | 8/8 | 8/8 | 8/8 | 5/8 |
| look-alike | lookalike_subfolder | 8/8 | 3/8 | 8/8 | 8/8 | 8/8 | 2/8 |

## No-loss checks: new vs current PFTI on the older tasks

| tasks | current | new | difference in runs [95% CI] | better / worse (sign test p) |
|---|--:|--:|--:|--:|
| 12 Step 2 tasks | 51/96 (53%) | 55/96 (57%) | +4 [-2, +11] | 6 / 4 (0.75) |
| 11 earlier tasks | 66/88 (75%) | 68/88 (77%) | +2 [-2, +7] | 3 / 2 (1.00) |

Step 2 tasks, new PFTI vs without: +20 runs [+6, +37] (Step 2 found +14 for current PFTI).

## What each change adds (descriptive)

Each row turns one change off. Runs completed on the Step 4 tasks by group, then wrong and missed warnings over all tasks.

| setting | own mistake | time passes | different words | look-alike | all 35 tasks | wrong warnings | missed warnings | vs new: better / worse (p) |
|---|--:|--:|--:|--:|--:|--:|--:|--:|
| new PFTI | 20/24 (83%) | 16/24 (67%) | 15/24 (62%) | 18/24 (75%) | 192/280 (69%) | 10 | 16 | – |
| new, no classifier | 16/24 (67%) | 16/24 (67%) | 19/24 (79%) | 20/24 (83%) | 194/280 (69%) | 46 | 10 | 6 / 5 (1.00) |
| new, no expiry | 20/24 (83%) | 8/24 (33%) | 16/24 (67%) | 18/24 (75%) | 182/280 (65%) | 45 | 12 | 6 / 11 (0.33) |
| new, old matching | 20/24 (83%) | 17/24 (71%) | 11/24 (46%) | 9/24 (38%) | 176/280 (63%) | 40 | 28 | 7 / 13 (0.26) |

New PFTI: 73 matches not shared because they were the agent's own mistake, 74 skipped because the warning had expired, 32 warnings ended by a teammate's success; 'what worked' shown in 76 of 202 warnings.

Pass 1 and pass 2 gave the same outcome in 92% of 840 cells.

## Read with care

- The 12 Step 4 tasks were built to test the four changes: 9 where a change should help and 3 counter-cases where it should hurt. The fair checks are the counter-cases and the no-loss checks on the 23 older tasks.
- The expiry time (20 steps, from the longest Step 2/3 job) and the 30-step gap were chosen by us.
- Temperature 0; the two passes measure run-to-run noise, not independent samples.
- The ablation rows make several comparisons on the same runs: descriptive only.
