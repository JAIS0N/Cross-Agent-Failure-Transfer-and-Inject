## What changed

## Why

## How it was tested
- [ ] `pfti test` passes
- [ ] harness change: `python tools/regression_check.py` reports `0 differ` (paste the last line)

## Frozen code and pre-registered experiments
- [ ] does not touch `pfti/core/`, the `pfti4` setting, its constants or the warning text (`docs/FROZEN.md`)
- [ ] does not touch Step C frozen files after `pfti-stepC-prespec` (adapter, task lists, `stepC_analyze.py`, `[stepc]` settings)
- [ ] does not edit existing results in `results/`
