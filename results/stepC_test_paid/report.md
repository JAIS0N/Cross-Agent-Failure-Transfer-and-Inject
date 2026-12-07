# Step C results

Result folders: results/stepC_test_paid  
Runs: 432 completed, 0 excluded (errors).

- v1: 0 of 144 runs excluded
- none: 0 of 144 runs excluded
- v2: 0 of 144 runs excluded

## Primary analysis (unit = task)

**H1** v2 vs none over 48 tasks: mean difference in completion rate +0.069 [95% CI +0.000, +0.146], exact sign-flip p = 0.1016 (two-sided).

**H2** effect on environment-obstacle tasks (32) minus effect on reasoning tasks (16): +0.104, permutation p = 0.2420 (two-sided, 100,000 relabellings).

## Descriptive (not tested)

### By error source and cost

| group | none | v2 | v1 |
|---|---|---|---|
| ('environment', 'cheap') | 20/48 | 20/48 | 24/48 |
| ('environment', 'costly') | 5/48 | 15/48 | 15/48 |
| ('reasoning', 'cheap') | 5/24 | 5/24 | 4/24 |
| ('reasoning', 'costly') | 8/24 | 8/24 | 8/24 |

### By obstacle

| group | none | v2 | v1 |
|---|---|---|---|
| full_volume | 0/24 | 1/24 | 2/24 |
| none | 13/48 | 13/48 | 12/48 |
| readonly_dir | 6/24 | 7/24 | 8/24 |
| renamed_table | 13/24 | 15/24 | 16/24 |
| revoked_read | 6/24 | 12/24 | 13/24 |

### By model

| group | none | v2 | v1 |
|---|---|---|---|
| gpt-4.1-mini | 38/144 | 48/144 | 51/144 |

### By kind

| group | none | v2 | v1 |
|---|---|---|---|
| bash | 8/72 | 10/72 | 11/72 |
| sql | 30/72 | 38/72 | 40/72 |

### Warnings and cost

| setting | runs | held, would have failed | held, would have worked | missed | repeated failures run | failures | tokens | shadow disagreements |
|---|---|---|---|---|---|---|---|---|
| none | 144 | 0 | 0 | 7 | 20 | 60 | 847,486 | 0 |
| v1 | 144 | 14 | 7 | 0 | 0 | 42 | 851,535 | 1 |
| v2 | 144 | 20 | 1 | 0 | 0 | 38 | 823,306 | 0 |

## Exploratory side comparison (not a test; cannot replace the main result)

Corrected v2 tracks the full-disk warning per storage volume, so a successful write to another volume no longer ends it. Run on the full-disk tasks only; on all other tasks it is identical to v2 by design.

| setting | completed runs | tasks |
|---|---|---|
| none | 0/24 | 8 |
| v2 | 1/24 | 8 |
| v2 corrected | 1/24 | 8 |

v2 corrected minus v2 over 8 tasks: +0.000 [95% CI -0.125, +0.125] (descriptive)

v2 corrected minus none over 8 tasks: +0.042 [95% CI +0.000, +0.125] (descriptive)

| setting | held, would have failed | held, would have worked | missed |
|---|---|---|---|
| v2 | 0 | 0 | 0 |
| v2 corrected | 0 | 0 | 0 |

## Matching test (offline replay over no-PFTI runs)

Runs replayed: 144. Labels from the sandbox; a warning counts only if the later call failed because of the same obstacle.

| group | correct warnings | wrong warnings | missed | no warning, fine | precision | recall |
|---|---|---|---|---|---|---|
| all | 17 | 0 | 0 | 118 | 1.00 | 1.00 |
| identical | 0 | 0 | 0 | 0 | - | - |
| different | 17 | 0 | 0 | 118 | 1.00 | 1.00 |
| obstacle=full_volume | 0 | 0 | 0 | 33 | - | - |
| obstacle=none | 0 | 0 | 0 | 24 | - | - |
| obstacle=readonly_dir | 0 | 0 | 0 | 31 | - | - |
| obstacle=renamed_table | 6 | 0 | 0 | 3 | 1.00 | 1.00 |
| obstacle=revoked_read | 11 | 0 | 0 | 27 | 1.00 | 1.00 |

v2 runs (reported separately; warnings there change later calls): 1 held calls that would have worked, 0 repeats that ran unwarned.
