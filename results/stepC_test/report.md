# Step C results

Result folders: results/stepC_test, results/stepC_test_paid  
Runs: 1725 completed, 3 excluded (errors).

- v1: 1 of 576 runs excluded
- none: 1 of 576 runs excluded
- v2: 1 of 576 runs excluded

## Primary analysis (unit = task)

**H1** v2 vs none over 48 tasks: mean difference in completion rate +0.045 [95% CI -0.002, +0.099], exact sign-flip p = 0.1016 (two-sided).

**H2** effect on environment-obstacle tasks (32) minus effect on reasoning tasks (16): +0.076, permutation p = 0.1906 (two-sided, 100,000 relabellings).

## Descriptive (not tested)

### By error source and cost

| group | none | v2 | v1 |
|---|---|---|---|
| ('environment', 'cheap') | 72/191 | 66/191 | 73/191 |
| ('environment', 'costly') | 21/192 | 54/192 | 53/192 |
| ('reasoning', 'cheap') | 22/96 | 22/96 | 21/96 |
| ('reasoning', 'costly') | 28/96 | 27/96 | 28/96 |

### By obstacle

| group | none | v2 | v1 |
|---|---|---|---|
| full_volume | 0/96 | 1/96 | 2/96 |
| none | 50/192 | 49/192 | 49/192 |
| readonly_dir | 6/95 | 7/95 | 9/95 |
| renamed_table | 48/96 | 55/96 | 60/96 |
| revoked_read | 39/96 | 57/96 | 55/96 |

### By model

| group | none | v2 | v1 |
|---|---|---|---|
| gpt-4.1-mini | 38/144 | 48/144 | 51/144 |
| llama3.1:8b | 30/143 | 37/143 | 37/143 |
| qwen2.5:14b | 46/144 | 45/144 | 43/144 |
| qwen2.5:7b | 29/144 | 39/144 | 44/144 |

### By kind

| group | none | v2 | v1 |
|---|---|---|---|
| bash | 10/287 | 12/287 | 14/287 |
| sql | 133/288 | 157/288 | 161/288 |

### Warnings and cost

| setting | runs | held, would have failed | held, would have worked | missed | repeated failures run | failures | tokens | shadow disagreements |
|---|---|---|---|---|---|---|---|---|
| none | 575 | 0 | 0 | 75 | 460 | 944 | 4,305,841 | 0 |
| v1 | 575 | 282 | 54 | 9 | 217 | 710 | 4,541,943 | 4 |
| v2 | 575 | 202 | 19 | 11 | 262 | 760 | 4,417,963 | 1 |

### Excluded runs

- llama3.1:8b off Ctest_bash_09 seed None: SandboxError: agentd gave no reply (exit 1): Traceback (most recent call last):
  File "/opt/pfti/agentd.py", line 187, 
- llama3.1:8b pfti4 Ctest_bash_09 seed None: SandboxError: agentd gave no reply (exit 1): Traceback (most recent call last):
  File "/opt/pfti/agentd.py", line 187, 
- llama3.1:8b inject Ctest_bash_09 seed None: SandboxError: agentd gave no reply (exit 1): Traceback (most recent call last):
  File "/opt/pfti/agentd.py", line 187, 

## Exploratory side comparison (not a test; cannot replace the main result)

Corrected v2 tracks the full-disk warning per storage volume, so a successful write to another volume no longer ends it. Run on the full-disk tasks only; on all other tasks it is identical to v2 by design.

| setting | completed runs | tasks |
|---|---|---|
| none | 0/96 | 8 |
| v2 | 1/96 | 8 |
| v2 corrected | 1/96 | 8 |

v2 corrected minus v2 over 8 tasks: +0.000 [95% CI -0.031, +0.031] (descriptive)

v2 corrected minus none over 8 tasks: +0.010 [95% CI +0.000, +0.031] (descriptive)

| setting | held, would have failed | held, would have worked | missed |
|---|---|---|---|
| v2 | 13 | 11 | 1 |
| v2 corrected | 23 | 9 | 1 |

## Matching test (offline replay over no-PFTI runs)

Runs replayed: 575. Labels from the sandbox; a warning counts only if the later call failed because of the same obstacle.

| group | correct warnings | wrong warnings | missed | no warning, fine | precision | recall |
|---|---|---|---|---|---|---|
| all | 180 | 50 | 39 | 1007 | 0.78 | 0.82 |
| identical | 0 | 0 | 0 | 0 | - | - |
| different | 180 | 50 | 39 | 1007 | 0.78 | 0.82 |
| obstacle=full_volume | 11 | 18 | 19 | 344 | 0.38 | 0.37 |
| obstacle=none | 0 | 3 | 0 | 220 | 0.00 | - |
| obstacle=readonly_dir | 44 | 18 | 11 | 280 | 0.71 | 0.80 |
| obstacle=renamed_table | 54 | 4 | 9 | 68 | 0.93 | 0.86 |
| obstacle=revoked_read | 71 | 7 | 0 | 95 | 0.91 | 1.00 |

v2 runs (reported separately; warnings there change later calls): 19 held calls that would have worked, 11 repeats that ran unwarned.
