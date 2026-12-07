# Architecture guide

This guide walks through the code in the order a tool call travels through it, then file by file, then
lists where to make common changes. Read it with `pfti/bench/core_matrix.py` open: that file is the heart
of the system.

## 1. The idea in one picture

```
 agent (LLM) ──tool call──▶  PFTI interceptor  ──▶  tool (simulated World, or real Docker sandbox)
                               │      ▲                         │
                     look up   │      │ record failure /        │ result or error
                               ▼      │ record success          ▼
                         failure store (shared by all agents in the team)
```

1. An agent proposes a tool call (`write_file`, `read_file`, `list_dir`, `run_code`, `call_api`,
   `query_db`).
2. **Before** it runs, PFTI works out which resource the call touches (folder, file, endpoint, table, disk)
   and checks the shared failure store for an active record about that resource.
3. If there is one, PFTI **holds** the call once: the call does not run, and the agent gets a warning as
   the tool result (teammate's error + reason + "what worked"). If the agent repeats the call, it runs.
4. **After** a call runs, its outcome is recorded: a failure becomes a record (with its cause and error
   class); a success at a broken resource can retire the record.
5. Records expire on a schedule and come back if the same failure reappears (evidence-based expiry).

Everything else in the repository either produces agents and tools for this loop (harness, scenarios,
sandbox), or measures it (oracle, analyses).

## 2. Life of one tool call (`bench/core_matrix.py::_run_agent`)

| Step | Code | What happens |
|---|---|---|
| 1 | `_run_agent` loop | Send the conversation to the model (`client.chat.completions.create`), get one tool call. Text-only calls are parsed with `parse_text_call` when `--parse-text-calls` is on. |
| 2 | `view(name, args)` | Step C only: the adapter's view of the arguments (e.g. the file a shell command writes). In the simulator this is the identity. |
| 3 | `core/signature.extract` | The call's predicate signature (tool, argument types, path prefix, visible permission flag, size bucket...). Used by v1 matching. |
| 4 | `_step4_hits` | v2 matching: active records whose **cause** (`core/cause.applies`) covers this call; drops records that expired or whose visible state changed; filters by error class (`classify`). |
| 5 | `oracle_fn(name, args, world)` | Ground truth: would this call fail right now? Simulator: `envs/tools.would_fail`. Step C: the shadow container (`realenv/world.py`). Only used for measurement, never shown to the agent. |
| 6 | hold or run | If held: `render_warning` builds the warning, counters record whether the hold was right (`held_tp` / `held_fp`). Else: `tools[name](world, **args)` runs the call. |
| 7 | after the call | Failure: `FailureStore.add` with `cause_of` and the error class. Success: `same_cause_success` may retire a record; `rec.alternative` stores "what worked". |
| 8 | counters | `_Counters` accumulates everything the analyses read (failures, held calls, missed repeats, tokens, ...). |

`run_scenario` wraps this: it builds the world (simulated or real), runs each agent in turn with the shared
store, decides success (`_success`), and returns one result row.

## 3. Packages and files

### `pfti/core/`: the mechanism (frozen at `pfti-frozen-v1`)
| File | Role |
|---|---|
| `signature.py` | Predicate signature of a call (`extract`), with path prefixes and size buckets. |
| `store.py` | `FailureStore`: append-only records at the finest granularity; projection at match time. |
| `matcher.py` | v1 matching relations (equality / subsumption at a granularity level). |
| `cause.py` | v2: which resource a call touches (`resources`), the cause of a failure (`cause_of`), whether a cause applies to a new call (`applies`), the environment-vs-own-input classifier (`classify`), name normalisation. |
| `inject.py`, `hooks.py` | The prototype's framework-agnostic hook and warning template (used by demos and the scripted runner). |
| `generalize.py` | The learning layer (adaptive granularity), prototype experiments only. |
| `trace.py` | JSONL trace logger. |

### `pfti/bench/`: the multi-agent harness
| File | Role |
|---|---|
| `core_matrix.py` | The agent loop and PFTI interception (section 2). `VARIANTS` defines every setting (`inject` = v1, `pfti4` = v2, ablations). `TOOL_SCHEMAS` is the tool interface the models see. |
| `scenarios_llm.py` | All simulated team tasks, grouped in `SCENARIO_SETS` (`v1`, `v2`, `step2`, `step4all`, ...). Each scenario: world setup, agents and their tasks, success rule. |
| `providers.py` | `build_openai_client` (any OpenAI-compatible endpoint: Ollama, OpenAI, ...) and `FakeLLM`, a scripted model for tests and offline checks. |
| `run_step23.py` | The runner used from Round 1 on: models x settings x tasks x seeds, resumable, writes `results.jsonl`, `meta.json`, `traces/`. Also runs Step C task files (`--tasks-file`). |
| `run_all.py`, `routing_matrix.py`, `report.py`, `trace_report.py` | Experiment 1 runner, routing matrix, figures and summaries. |

### `pfti/envs/`: the simulated world
`tools.py`: the six tools over a hidden `World` with seeded, deterministic failures (permissions, quotas,
rate limits, missing tables, ...). `would_fail` is the oracle. `ToolError` carries the true and the public
error class. `scenarios/*.yaml`: the prototype's scripted scenarios.

### `pfti/realenv/`: Step C, real sandboxes
| File | Role |
|---|---|
| `sandbox.py` | `DockerSandbox`: one container per workspace, no network; obstacles as real mechanisms (read-only volume, full tmpfs, SQLite authorizer). |
| `agentd.py` | Runs **inside** the container: executes one tool call and reports what the OS or SQLite said. Standard library only. |
| `adapter.py` | Real outcomes to v2's error classes (tables at the top of the file), and which file a shell command writes. Frozen with the Step C pre-specification. |
| `world.py` | `RealWorld`: the simulator `World`'s stand-in. Keeps a **shadow** container in step for ground truth; checks success (output lines for Bash, InterCode's execution match for SQL). |
| `build_tasks.py` | Fixed, seeded rules that turn InterCode tasks into 3-agent team tasks with obstacles; writes `data/stepc/tasks/{dev,test}.json`. |
| `mysql2sqlite.py` | Converts InterCode's Spider MySQL dump to SQLite files. |
| `docker/Dockerfile` | The sandbox image (Ubuntu 24.04 + InterCode's tools). |

### `pfti/eval/`: analyses
One module per experiment, named after it (`step23_analyze`, `step4_analyze`, `stepB_analyze`,
`stepC_analyze`, `waw_repro_analyze`, ...). `stepC_matching.py` replays v2's matcher offline over the
no-PFTI Step C logs and scores it against the sandbox's errors (the matching test). Shared statistics: `glmm_aghq.py` (maximum-likelihood mixed
logistic model), `stepA_clustered.py` (task-clustered comparisons). `whoandwhen*.py` and `waw_repro*.py`
are the real-log studies. `runner.py`, `shadow.py`, `metrics.py` serve the prototype's scripted runs.

### Elsewhere
`pfti/routing/`: routing extension (prototype). `pfti/demo_*.py`: runnable demos. `pfti/cli.py`: the
`pfti` command. `pfti/paths.py`: standard folders. `configs/experiments.toml`: presets.

## 4. How an experiment run flows

```
configs/experiments.toml ─▶ pfti run NAME ─▶ python -m pfti.bench.run_step23 ...
                                               │  for each seed, model, setting, task:
                                               │     run_scenario(...)  ─▶ one row
                                               ▼
                            results/<experiment>/results.jsonl, meta.json, traces/*.json
                                               │
                                               ▼
                            python -m pfti.eval.<experiment>_analyze results/<experiment>
```

Each row of `results.jsonl` has the run's identity (`model`, `mode`, `scenario`, `seed`), its outcome
(`success`, `failures`, ...), PFTI's counters (`held_tp`, `held_fp`, `missed`, `retired`, ...), and the
token count. Traces hold full transcripts. Runs are resumed by skipping rows already present.

## 5. Where to make common changes

| I want to... | Change | Notes |
|---|---|---|
| run an existing experiment again | nothing: `pfti run NAME` | write to a new `--out` folder if the old results must stay |
| try another model | `--models` in a preset, or `local_models` / `paid_model` in `[stepc]` | any OpenAI-compatible endpoint via `PFTI_BASE_URL` |
| add a new experiment | a new `[runs.NAME]` in `configs/experiments.toml` | add an analysis module in `pfti/eval/` if needed |
| add a PFTI setting (variant / ablation) | an entry in `VARIANTS` in `bench/core_matrix.py` | never change an existing entry used by frozen results; add a new name |
| add a simulated task | `bench/scenarios_llm.py`, then add it to a set in `SCENARIO_SETS` | `World` supports permissions, quotas, rate limits, tables, events |
| add a simulated tool failure | `envs/tools.py` (`World` field + `_check_*`) and `would_fail` | keep the oracle and the tool in agreement; add a test |
| add a Step C obstacle | `realenv/build_tasks.py` (setup) + `realenv/sandbox.py` (mechanism) + `adapter.py` (error class) | only before the pre-specification is frozen |
| change the warning text | `render_warning` in `bench/core_matrix.py` | frozen for v2; a new setting needs a new variant |
| change the analysis | the experiment's module in `pfti/eval/` | Step C's primary analysis is frozen with its pre-specification |

## 6. Frozen parts

- `pfti/core/`, `VARIANTS["pfti4"]`, the expiry constants and `render_warning` are the design tested in
  Round 3 and Step C (`docs/FROZEN.md`). `pfti/core/volume.py` (`VARIANTS["pfti4_vol"]`) is not part of
  the frozen design: it is the exploratory corrected v2 of Step C (full-disk warning per storage volume),
  wrapping the frozen functions without changing them. `pfti/tests/test_step4.py::test_stepB_frozen_parameters` fails if
  a frozen value changes.
- After `pfti-stepC-prespec`: `pfti/realenv/adapter.py`, the task lists in `data/stepc/tasks/`,
  `pfti/core/volume.py`, `pfti/eval/stepC_analyze.py` and `pfti/eval/stepC_matching.py` are frozen too.
- A change to the harness must leave simulator results identical to the frozen tag (the regression check
  in `CONTRIBUTING.md`).

## 7. Tests

| File | Covers |
|---|---|
| `test_pfti.py`, `test_learning_layer.py`, `test_routing.py` | prototype mechanism, learning layer, routing |
| `test_bench.py`, `test_review_fixes.py`, `test_llm_paths.py` | harness, providers, fixes from reviews |
| `test_step23.py`, `test_step4.py` | Rounds 1-3 settings; frozen parameters |
| `test_whoandwhen_llm.py` | real-log study |
| `test_stepC_harness.py`, `test_stepC_realenv.py`, `test_stepC_analyze.py`, `test_stepC_matching.py` | Step C harness options, sandbox (needs Docker and `PFTI_SANDBOX_IMAGE`, otherwise skipped), analysis |
| `test_cli.py` | the `pfti` command and the presets |
| `test_no_secrets.py` | no API keys, `.env` files or paper drafts in the repository; the `.env` loader |

Known issue: `test_learning_layer.py::test_3_kmin_fpmax_split` fails occasionally (randomness in the
prototype's learning layer); it does not touch the frozen design.
