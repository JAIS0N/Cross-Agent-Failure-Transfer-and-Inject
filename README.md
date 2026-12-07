# PFTI: cross-agent failure transfer for multi-agent LLM systems

When one agent in a team hits a broken resource (a read-only folder, a full disk, a missing table, a
rate-limited endpoint), its teammates usually walk into the same failure. **PFTI** sits between the agents
and their tools. It records what broke, and when a teammate is about to call the same broken resource,
it holds that call once and returns a short warning instead: the teammate's error, the reason, and what
worked. A held call can be retried, so a stale or wrong warning costs one turn, not the task.

Research code by the group of Prof. Hailu Xu. The design under test is frozen (git tag `pfti-frozen-v1`);
the held-out confirmation (Step C) is pre-specified in [`docs/PRESPEC_stepC.md`](docs/PRESPEC_stepC.md).

## Status

| Stage | What | Results |
|---|---|---|
| Experiments 1-2 | Prototype; simulated testbed and Who&When real logs | `results/bench_results*`, `results/waw_*` |
| Steps 2-3 (Round 1) | Delivery formats on costly tasks | `results/bench_results_step23` |
| Step 4 (Round 2) | v2: cause matching, error classifier, expiry; ablations | `results/bench_results_step4` |
| Step B (Round 3) | Frozen v2 with evidence-based expiry; ablations | `results/bench_results_stepB` |
| **Step C** | Held-out confirmation in real Docker sandboxes on InterCode tasks | in progress: `results/stepC_*` |

## Quick start

Requirements: Python 3.11+, Git. For runs with local models: [Ollama](https://ollama.com). For Step C:
Docker Desktop (Windows/macOS) or Docker Engine (Linux).

```bash
git clone https://github.com/JAIS0N/Cross-Agent-Failure-Transfer-and-Inject.git
cd Cross-Agent-Failure-Transfer-and-Inject
python -m venv .venv
.venv\Scripts\activate            # Windows   (macOS/Linux: source .venv/bin/activate)
pip install -e ".[all]"
python tools/install_hooks.py     # once per clone: blocks API keys, .env and paper/ from commits

pfti doctor                       # checks Python, packages, Docker, Ollama, models
                                  # (if pfti.exe is blocked, e.g. by Device Guard: python -m pfti doctor)
pfti test                         # the test suite (no models needed)
python -m pfti.demo_figure1       # the mechanism end to end, no models needed
```

## Running experiments

Every experiment is a preset in [`configs/experiments.toml`](configs/experiments.toml), so reproducing or
changing one is a configuration change, not a code change.

```bash
pfti list                         # all presets
pfti run stepB --dry-run          # show the exact commands
pfti run stepB                    # run its tests, then the experiment; log in logs/stepB.log
```

Runs can be stopped and restarted: finished runs are kept and errored runs are retried.

### Step C (held-out confirmation)

```bash
pfti stepc setup                  # InterCode at a pinned commit, sandbox image, task lists, tests
pfti stepc dev                    # development tasks only, no PFTI (model check)
pfti stepc dev --paid             # same for the small paid model (set PFTI_API_KEY first)
pfti stepc freeze --push          # record model versions, commit, tag pfti-stepC-prespec
pfti stepc test                   # the 48 held-out tasks (refuses to run before the tag)
pfti stepc test --paid
pfti stepc analyze                # the pre-specified analysis -> results/stepC_test/report.md
```

### Secrets and settings

Copy `.env.example` to `.env` and put the paid model's key there (`PFTI_API_KEY=...`). The `pfti` command
reads `.env` at start; the file is in `.gitignore`, and the pre-commit guard refuses any commit that
contains a key, an `.env` file or the `paper/` folder. `PFTI_BASE_URL` sets the endpoint (default Ollama,
`http://localhost:11434/v1`). `pfti doctor` shows only whether a key is set, never the key.

## Repository layout

```
pfti/                 the Python package
  core/               the mechanism: signatures, failure store, matching, cause matching (frozen)
  bench/              the multi-agent harness, scenarios, model providers, experiment runners
  realenv/            Step C: Docker sandbox, adapter, ground truth, benchmark task builder
  eval/               analyses (one module per experiment) and statistics
  envs/               the simulated tools and world used by the controlled experiments
  routing/            the model-routing extension (prototype)
  tests/              pytest suite
  cli.py              the `pfti` command
configs/              experiments.toml: every preset and the Step C settings
data/                 inputs: Who&When logs, Step C task lists (built data and checkouts are not tracked)
results/              outputs, one folder per experiment
docs/                 pre-specification, frozen-design record, architecture guide, notes, slides, figures
paper/                paper drafts (local only, not committed until submission)
tools/                one-off maintenance scripts
.github/              continuous integration and issue / pull-request templates
```

## Documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): how the code fits together, file by file, and where to
  make common changes
- [`CONTRIBUTING.md`](CONTRIBUTING.md): workflow, tests, and the rules for frozen code and pre-registered
  experiments
- [`docs/FROZEN.md`](docs/FROZEN.md): the frozen design and its parameters
- [`docs/PRESPEC_stepC.md`](docs/PRESPEC_stepC.md): the Step C pre-specification
- [`docs/README.md`](docs/README.md): index of all documents

## Data sources

- Who&When (multi-agent failure attribution logs), in `data/whoandwhen/`.
- InterCode (Yang et al., NeurIPS 2023 Datasets and Benchmarks), Bash and SQL tasks, fetched at a pinned
  commit by `pfti stepc setup`.

Please cite the original datasets when using them.

## License

Not yet chosen. Until a license is added, ask the authors before reusing the code.
