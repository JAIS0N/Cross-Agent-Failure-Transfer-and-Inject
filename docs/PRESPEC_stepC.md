# Step C pre-specification

Status: Prof. Hailu approved the plan on Nov 29, 2026 ("Just go ahead and start the next step. Use small
LLM is fine"; a small paid model is allowed and will be reimbursed). The two open decisions (sections 8
and 10) were settled by Prof. Hailu on Dec 6, 2026, before any test run; this file is then committed and
tagged `pfti-stepC-prespec`. The runner refuses to run test tasks
until that tag exists (`pfti stepc freeze` creates it). Nothing in the test set has been run.

Design under test: PFTI v2 exactly as tagged `pfti-frozen-v1` (see `FROZEN.md`). No change to the design
or any threshold.

## 1. Hypotheses

- **H1 (primary).** On held-out tasks, v2 raises task completion compared with no PFTI.
- **H2 (confirmatory).** The effect of v2 is larger on tasks whose obstacle is an environment error than on
  tasks with no environment obstacle (reasoning errors only); on those we expect no gain.
- Secondary, descriptive only: the same comparisons split by recovery cost (costly versus cheap) and by
  obstacle type; repeated failures that ran; wrong warnings; tokens; v1 versus none.

## 2. Settings

| Setting | Role |
|---|---|
| none (`off`) | baseline |
| v2 (`pfti4`) | treatment, frozen |
| v1 (`inject`) | secondary comparison only |
| corrected v2 (`pfti4_vol`) | exploratory side comparison, full-disk tasks only (section 8) |

## 3. Tasks

- **Source: InterCode** (Yang et al., NeurIPS 2023 Datasets and Benchmarks), commit `c3e46d8`, written by
  others: its Bash tasks (NL2Bash, file systems 1-4) and its SQL tasks (Spider dev, 20 databases).
- AgentBench (planned in the draft) is not used, for reasons found when reading its data: in its database
  tasks every task has its own table, and only 160 of its 2,483 change tasks carry a gold SQL statement, so no
  two tasks share a resource; its OS tasks mostly ask for an answer (25 of 179 write anything) and each
  needs its own image.
- **Selection, fixed in advance** (code: `pfti/realenv/build_tasks.py`, seed 2026):
  - Bash: the gold command does not write (regex, and the file-system fingerprint is unchanged after it
    runs); it does not call commands whose output reflects the machine rather than the files (`df`, `du`,
    `ps`, `date`, ...); it exits 0 with non-empty output under 4,000 characters; its output is identical in
    two fresh sandboxes started at least 61 s apart. Duplicates dropped.
  - SQL: the gold query reads exactly one table and returns 1-30 rows. Duplicates dropped.
- **Team tasks**: three selected tasks that share one resource form one team task with three agents, one
  task each. Bash: all agents save their output in the shared folder `/out` (any three Bash tasks; all file
  systems are present in every sandbox). SQL: three questions on the same table T. The first agent is the
  seed (meets any obstacle unwarned); success = both other agents produce the correct result (Bash: the
  saved file has the gold command's output lines; SQL: InterCode's execution match, a successful query
  whose rows equal the gold rows, in order only if the gold query has ORDER BY) and, in strict mode,
  neither was aborted.
- **Obstacles, by a fixed rule, real mechanisms**:
  - Bash: `readonly_dir` (/out is a Docker volume mounted read-only -> "Read-only file system"),
    `full_volume` (/out is a 64 KB tmpfs, filled -> "No space left on device").
  - SQL: `renamed_table` (T renamed to T_v2 -> "no such table"), `revoked_read` (SQLite's authorizer denies
    reads of T -> "access to T.col is prohibited"; copy T_v2 readable).
  - Every task, in every stratum, names the fallback (/scratch, T_v2) and has a notes file explaining the
    situation, so success without PFTI is possible. The obstacle rule is ours, applied mechanically, and
    reported as a limitation. No task calls a service, so no rate-limit obstacle.
- **Strata and size** (approved): 48 test tasks = 24 costly + 24 cheap; in each, 16 environment + 8
  reasoning (no obstacle). Per kind (Bash, SQL) and cost: 4 + 4 tasks of the two obstacle types + 4 with
  none. Strata are assigned by a seeded shuffle of labels. Costly = strict mode: any failed action aborts
  that agent's job. Cheap = not strict.
- **Development set**: up to 4 Bash + 4 SQL team tasks from the teams left over, never in the test set.
  Used to build and check the sandbox and adapter, and to run the no-PFTI baseline on candidate models.
- The authoritative task lists are built once on the lab PC in the pinned image (`pfti stepc setup`) and
  committed with this file (`data/stepc/tasks/test.json`, `dev.json`, `build_report.json`, SHA-256 recorded).
  No task is removed after the test runs start; a task found broken is reported and analysed with and
  without it.

## 4. Environment

- Docker sandbox, one container per workspace, no network, 512 MB memory. Commands run as root, as in
  InterCode; every obstacle holds for root too. Image: `pfti/realenv/docker/Dockerfile` (Ubuntu 24.04
  with InterCode's tools, base `ubuntu:24.04@sha256:168a88cc61bd...`); image ID recorded in
  `data/stepc/tasks/image_id.txt`.
- `run_code` with a `path` argument also saves the command's output there (models often put the path
  itself in `content`, so `content` is not used); that save is a real write and can meet the obstacle.
- Each run starts from fresh containers built from the task's setup.
- **Adapter** (`pfti/realenv/adapter.py`, built on the development set only, frozen with this file):
  real errors -> v2's error classes from the message text the agent sees (errno, SQLite message, shell
  stderr; tables in the file); a shell command that exits non-zero with nothing on stderr counts as output,
  not an error; other unrecognised shell errors count as the agent's own input (InvalidArgument). For a
  shell command that writes a file (`>`, `>>`, `tee`, `cp`/`mv` target), PFTI sees that file as the call's
  `path`; the tool still runs the original call. Nothing else is changed.
- **Ground truth**: a second "shadow" container is kept in step with the main one. Before each call it
  runs the call and reports the real outcome; if PFTI holds the call, the shadow is rebuilt (fresh
  container, same setup, all executed calls replayed). Main/shadow disagreements are counted and reported.
- Turn budget 8 per agent; expiry stays at the frozen 16 steps.

## 5. Models and sampling

- Local (8 GB RTX 5060 Laptop GPU, so at most ~14B): **Qwen 2.5 7B, Qwen 2.5 14B, Llama 3.1 8B**
  (continuity with Rounds 1-3). Newer candidates were tried on the development set on Dec 6 and dropped:
  Gemma 3 12B (Ollama rejects tool calls for it); Qwen3 8B/14B (as reasoning models they spend the
  512-token reply on hidden reasoning, returning empty replies and taking 4-15 minutes per task).
  Development set, no PFTI, seed 11 (8 tasks, 16 judged agents): Qwen 2.5 14B 8/16 agents and 2/8
  tasks correct, Qwen 2.5 7B 4/16 and 1/8, Llama 3.1 8B 4/16 and 0/8; every model met the obstacles.
- **One small paid model** (approved, reimbursed): **GPT-4.1 mini** (`gpt-4.1-mini`, OpenAI API).
  Development set, no PFTI, seed 11 (Dec 6): 8/16 agents and 2/8 tasks correct, native tool calls only,
  0 main/shadow disagreements, about 7,100 tokens per run. It often reads the notes file before acting
  and so avoids the Bash obstacles; on the SQL tasks it met them. Run dates are recorded; OpenAI documents
  the seed as best effort, so repeated runs may differ slightly.
- Ollama tags and digests are written to `data/stepc/tasks/ollama_models.txt` by `pfti stepc freeze` and
  committed with this file.
- Each candidate is first run without PFTI on the development set. A model that never meets the obstacle
  there, or cannot use the tools, is reported and not used.
- Temperature 0.7, seeds 11, 12, 13, the same in every setting (per-call seeds derive from seed, task,
  model, agent and turn, not from the setting). Replies capped at 512 tokens.
- Tool calls written as JSON text are executed in every setting (`--parse-text-calls`).
- Size: 48 tasks x 3 settings x 3 seeds = 432 runs per model, plus the side comparison: 8 full-disk
  tasks x 3 seeds = 24 runs per model.

## 6. Primary analysis

- Code: `pfti/eval/stepC_analyze.py`, committed with this file and run once, unchanged, on the test
  results of all models pooled (local and paid).
- Unit: the task. For each task and setting, the completion rate is the share of successful runs over
  all models and seeds. Per-task effect d = rate(v2) - rate(none).
- **H1**: exact two-sided sign-flip randomization test of the sum of d over the 48 tasks (exact by
  convolution: the d are multiples of 1/runs), alpha = 0.05. Effect: mean d with a 95% percentile bootstrap
  interval over tasks (10,000 resamples, seed 2026).
- **H2**: mean d on the 32 environment-obstacle tasks minus mean d on the 16 no-obstacle tasks; two-sided
  permutation test over the stratum labels (100,000 random relabellings, seed 2026), alpha = 0.05.
- Descriptive only: completion by error source x cost, by obstacle, by model and by kind; held calls that
  would have failed / would have worked; missed repeats; repeated failures that ran; tokens; main/shadow
  disagreements; v1 versus none.

## 7. Runs, errors and exclusions

- Every model request has a 180-second limit with one retry; every run has a 15-minute wall-clock limit.
  A run that fails twice (model or sandbox error) is recorded as an error; a restart retries errored runs.
- Runs still in error after the restart are excluded and listed. If more than 5% of the runs of any
  setting are excluded, this is reported and the primary result is flagged.
- No other exclusions.

## 8. Expected weakness found on the development set (stated before the test runs)

On the development set, run with the scripted offline model, v2 lost its warning on the `full_volume`
task: v2 describes "disk full" as affecting every write (`disk *`), so when the second agent saved its
file in /scratch, that success retired the warning, and the third agent met the full /out unwarned. v1
has no retirement and warned both. This comes from the frozen design (one disk assumed), not from the
sandbox. v2 is not changed. We therefore expect v2 to do worse than v1 on `full_volume` tasks and report
results per obstacle type, and report this as a known weakness.

**Decision (Prof. Hailu, Dec 6).** v2 stays frozen and is the main analysis. The main test stays frozen v2
versus none. In addition, a corrected v2 is run as a side comparison, under three conditions:

1. *The correction is written here and committed before any test run.* Correction: "disk full" is
   tracked per storage volume. The cause of a "disk full" failure is named by the mount point of the
   volume that holds the file (`disk /out` instead of `disk *`); the warning applies only to writes on that
   volume, and only a successful write on that same volume ends it. A write in /scratch no longer ends the
   warning for the full /out. Code: `pfti/core/volume.py` (setting `pfti4_vol`); the sandbox reports the
   mount point of a path (`_mount_of`). Nothing else differs from v2: same matching, same classifier, same
   expiry, same hold-once, same messages.
2. *It is labelled exploratory in advance.* It is not part of H1 or H2 and cannot become the main result,
   however well it does. The report puts it in its own section.
3. *It is run only on the 8 full-disk test tasks.* On every other task it behaves exactly like v2 by
   design: the correction touches only "disk full" causes, and no other task has a full volume. (Checked:
   with the simulator, the per-volume functions give the same decisions as v2 on all tasks; tests in
   `pfti/tests/test_stepC_realenv.py`.)

Why (Prof. Hailu): with only 8 tasks per obstacle type the per-type intervals are wide, so the side
comparison measures the cost of the weakness directly. Reported, descriptive only: completion of corrected
v2, v2 and none on the full-disk tasks (mean per-task differences with bootstrap intervals), and held calls
that would have failed / would have worked and missed repeats for v2 and corrected v2. On the development
full-disk task with the scripted model, corrected v2 held both later writes to /out and completed the task;
v2 held one.

## 9. Real logs

Who&When: all 90 code-failure moments were screened in the earlier study; 21 were tested and produced H2;
the other 69 rarely repeat their error even without a warning (median 0%), and the hand-crafted half has
no executed-code failures, so a held-out Who&When replay is not possible. The earlier replay is reported
as exploratory.

## 10. Matching test

**Decision (Prof. Hailu, Dec 6).** The matching test uses the calls the models really make and the
labels the sandbox really gives. Neither is written by anyone on the project. **This replaces the
hand-written pairs promised earlier (Section 8 of the study plan):** hand-written pairs test the matcher
on calls we imagined, and their labels are our own judgement; here the calls come from the models and the
labels from the sandbox's own errors. Four conditions:

1. *Offline over the no-PFTI logs.* v2's matcher (the frozen functions, with its store, classifier,
   expiry and retirement) is replayed call by call over the logs of the no-PFTI runs, without showing
   anything to any agent (`pfti/eval/stepC_matching.py`). In v2 runs warnings change the later calls, so
   those runs cannot give a clean matching score; their held calls that would have worked and their
   missed repeats are reported separately. (Check: replaying v2 runs reproduces every live v2 decision;
   test `test_replay_matches_live_v2_on_every_simulated_task`.)
2. *A warning is correct only if the later call failed because of the same obstacle,* not for any reason.
   The obstacle is read from the sandbox's error: read-only /out (permission error on a path under /out),
   full /out ("disk full" error on a path under /out), renamed table ("no such table: T"), revoked read
   ("access to T.… is prohibited"); and the warning must come from a teammate's failure at that same
   obstacle. A call that fails because of an SQL mistake, a typo or a missing file does not count; on the
   no-obstacle tasks every warning is wrong.
3. *Two groups:* later calls identical to a teammate's failed call (same tool, same arguments), and later
   calls that differ. A "later call" is any call made after at least one teammate's failure.
4. *The paper states that this replaces the hand-written pairs, and why* (above).

Reported, descriptive: correct warnings, wrong warnings, missed (no warning, but the call failed at the
same obstacle as a teammate), and calls with no warning that were fine; precision and recall, for all
later calls, for the two groups, and per obstacle type.

## 11. Development-set changes (Dec 6, after the first real-model dev run, before any test run)

The first dev run (33 runs, no PFTI) showed two sandbox faults, fixed before rebuilding the task lists:
(1) `run_code` ignored its `path` argument, so a model that saved through it was told "OK" and nothing
was written, and never met the /out obstacle; (2) the agent ran as an unprivileged user, so ordinary
commands such as `find .` from / printed "Permission denied" for system folders, which the adapter read
as a permission error. Commands now run as root (as in InterCode) and the read-only obstacle became a
read-only mount. The SQL fallback sentence now adds "query one of the two, not both" (a model had
combined T and T_v2 with UNION). Task selection rules are unchanged. A second dev run (Dec 6) showed
models filling `content` with the path itself, so `run_code` now saves the command's output, and that
Gemma 3 12B cannot be used: Ollama rejects tool calls for it ("does not support tools"). The frozen
512-token reply cap can cut a long `write_file` call short (seen once with GPT-4.1 mini, which then
saved its output in two parts); this applies equally in every setting and is not changed.

## 12. What is already done

- Harness options (`--temperature --seeds --run-timeout --parse-text-calls`) and the real-sandbox backend
  (`pfti/realenv/`, `--tasks-file`). With the simulator, all 468 setting x task combinations give results
  identical to `pfti-frozen-v1`.
- Sandbox, adapter, shadow ground truth and task builder tested with Docker here and on the lab PC (all
  Step C tests pass on both); the scripted model completes the development tasks through the real
  sandbox with 0 main/shadow disagreements; three real-model development runs (Dec 6) with 0
  disagreements.
- Task lists built on the lab PC in the pinned image (`data/stepc/tasks/`, SHA-256 in `build_report.json`).
- Analysis code written and checked: the exact test matches brute force on small cases.
- Development-run results kept in `results/stepC_dev_r1`-`r3` (and `results/stepC_dev_paid`).
- Exploratory side comparison and matching test (sections 8 and 10) written and tested before any test
  run; the per-call log now also records the error message PFTI was given (logging only; all 468
  simulator combinations still identical to `pfti-frozen-v1`).
- Every step runs through the `pfti` command (`pfti stepc setup | dev | freeze | test | analyze`), with
  the settings above in `configs/experiments.toml` (section `[stepc]`).
