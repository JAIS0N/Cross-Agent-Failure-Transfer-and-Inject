# Contributing

Thanks for working on PFTI. This is research code, so two rules matter more than style: **frozen code
stays frozen**, and **pre-registered experiments run exactly as written**. Everything else is ordinary
good practice.

## Set up

```bash
python -m venv .venv
.venv\Scripts\activate             # macOS/Linux: source .venv/bin/activate
pip install -e ".[all]"
python tools/install_hooks.py      # pre-commit guard against keys, .env and paper/
pfti doctor
pfti test
```

Start with [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): it explains how a tool call moves through the
system and where common changes go.

## Workflow

1. Create a branch from `main`: `git checkout -b short-description`.
2. Make the change, with a test for new behaviour (`pfti/tests/`).
3. Run `pfti test`. For harness changes, also run the regression check below.
4. Open a pull request. The template asks what changed, how it was tested, and whether frozen code or
   pre-registered results are affected. Continuous integration runs the tests on every push.
5. Commit messages: a short summary line (what changed), a blank line, then why. One topic per commit.

## Frozen code and pre-registered experiments

- **The tested design is frozen** at the git tag `pfti-frozen-v1` (`docs/FROZEN.md`): `pfti/core/`, the
  `pfti4` setting and its constants in `bench/core_matrix.py`, and the warning text. Do not edit them. To
  try an idea, add a **new** setting to `VARIANTS` under a new name.
- **Step C is pre-registered** (`docs/PRESPEC_stepC.md`). After the tag `pfti-stepC-prespec`, do not
  change `pfti/realenv/adapter.py`, `data/stepc/tasks/`, `pfti/eval/stepC_analyze.py`, or the `[stepc]`
  settings. The test runner refuses to run test tasks before that tag exists.
- **Do not edit or delete results** in `results/`. A rerun goes to a new folder.
- **Never tune anything on test tasks.** Develop on the development set (`pfti stepc dev`) only.

### Regression check (for any harness change)

Simulated runs must give identical results before and after a change to `pfti/bench/` or `pfti/envs/`:

```bash
python tools/regression_check.py          # compares the working copy with pfti-frozen-v1
```

It runs every setting on every simulated task with the scripted model at the frozen tag and in your working
copy, and must report `0 differ`. Paste its last line into the pull request.

## Adding things

| Addition | Where | Also |
|---|---|---|
| An experiment | `[runs.NAME]` in `configs/experiments.toml` | `pfti run NAME --dry-run` to check; `test_cli.py` checks every preset |
| A setting or ablation | `VARIANTS` in `bench/core_matrix.py` | a test in `test_step4.py` style |
| A simulated task | `bench/scenarios_llm.py` + a set in `SCENARIO_SETS` | check it with `--fake` first |
| An analysis | `pfti/eval/<experiment>_analyze.py` | read `results.jsonl`; write a `report.md` next to it |
| A model provider | any OpenAI-compatible endpoint via `PFTI_BASE_URL`; otherwise `bench/providers.py` | keep `FakeLLM` working |

## Results and data

- Commit: result folders an analysis or the paper relies on (`results.jsonl`, `meta.json`, `traces/`,
  reports), task lists, small input data.
- Do not commit: `logs/`, `archive/`, `data/external/`, `data/stepc/build/`, virtual environments, API
  keys or `.env` files (all in `.gitignore`).
- **Secrets:** API keys live only in your local `.env` (copy `.env.example`), never in code, configs,
  results, logs, issues or chat. The pre-commit guard (`tools/install_hooks.py`) and the test
  `test_no_secrets.py` (also run in CI) block keys, `.env` files and `paper/` from the repository. If a
  key is ever exposed, revoke it at the provider and create a new one; deleting the file is not enough.
- **Paper drafts** stay in `paper/`, which is not committed until submission.

## Code style

- Python 3.11+, standard library first; keep new dependencies optional where possible
  (`pyproject.toml` extras).
- Every module starts with a docstring saying what it is for and how to run it.
- Prefer clear names and small functions over cleverness; comment the *why*.
- Paths are relative to the repository root (`pfti/paths.py`), never absolute.
- Code must work on Windows, macOS and Linux (no shell-specific scripts; use the `pfti` command).
