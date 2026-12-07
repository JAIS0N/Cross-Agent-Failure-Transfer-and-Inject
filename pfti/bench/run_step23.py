"""Overnight runner for Steps 2 and 3 of Prof. Hailu's Oct 8 plan.

    python -m pfti.bench.run_step23                       # everything, 2 passes
    python -m pfti.bench.run_step23 --fake --repeats 1    # offline plumbing check

Step 2: do warnings raise task success when a failed call is costly?
        (12 new tasks: strict, budget, side_effect, vague)
Step 3: which warning design works best? (5 variants of `inject`, one factor
        changed at a time; see core_matrix.VARIANTS)

Resumable: every finished (pass, model, setting, task) is one line in
<out>/results.jsonl, and a restart skips what is already there. Order is
pass -> model -> setting -> task, so each model is loaded once per pass and
pass 1 is complete before pass 2 starts (if the night runs out, pass 1 still
stands on its own).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from .core_matrix import (EXPIRY_BASE, EXPIRY_CAP, EXPIRY_FACTOR, EXPIRY_STEPS,
                          MODES, run_scenario)
from .core_matrix import TraceLogger
from .providers import MODEL_MATRIX
from .scenarios_llm import SCENARIO_SETS

KEEP = ("success", "failures", "warnings_delivered", "ignored_warnings",
        "total_tokens", "steps", "held_tp", "held_fp", "doomed_attempts",
        "peer_doomed_attempts", "peer_doomed_executed", "text_calls",
        "actions", "held", "aborted", "budget_exhausted", "notes_shared",
        "alt_shown", "partial_files_left", "duplicate_deliveries",
        "recovery", "seconds",
        # Step 4
        "missed", "same_cause_executed", "own_skipped", "expired_skipped", "retired",
        "reactivated",
        # Step C (real sandbox)
        "judged", "oracle_mismatch", "shadow_rebuilds", "tool_calls_run")


def _keep_awake(on: bool):
    """Windows only: stop the PC from sleeping while this process runs.
    Not a settings change; it ends when the process ends."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
        flags = ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


def _done_keys(path: Path):
    done = set()
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if r.get("error"):         # errored runs are tried again on restart
                continue
            done.add((r["repeat"], r["model"], r["mode"], r["scenario"]))
    return done


def _has_tag(tag):
    import subprocess
    try:
        p = subprocess.run(["git", "tag", "-l", tag], capture_output=True, text=True,
                           cwd=Path(__file__).resolve().parents[2])
        return p.stdout.strip() == tag
    except OSError:
        return False


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="results/bench_results_step23")
    ap.add_argument("--models", default=None)
    ap.add_argument("--modes", default=",".join(MODES))
    ap.add_argument("--scenarios", default="step23", choices=sorted(SCENARIO_SETS))
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--fake", action="store_true")
    ap.add_argument("--save-traces", action="store_true")
    # Step C harness options (defaults keep earlier rounds' behaviour)
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--seeds", default=None,
                    help="comma-separated seeds; one run per seed replaces --repeats")
    ap.add_argument("--run-timeout", type=float, default=None,
                    help="wall-clock limit per run, seconds")
    ap.add_argument("--parse-text-calls", action="store_true",
                    help="execute tool calls written as JSON text, in every setting")
    ap.add_argument("--tasks-file", default=None,
                    help="Step C: tasks built by pfti.realenv.build_tasks (dev.json / test.json)")
    ap.add_argument("--data-dir", default="data/stepc/build",
                    help="Step C: folder with spider/*.sqlite")
    ap.add_argument("--only-obstacle", default=None,
                    help="Step C side comparison: run only tasks with this obstacle "
                         "(e.g. full_volume)")
    ap.add_argument("--allow-untagged", action="store_true",
                    help="Step C: run test tasks without the pfti-stepC-prespec tag (do not)")
    args = ap.parse_args(argv)

    models = ([m.strip() for m in args.models.split(",")] if args.models
              else [m.strip() for m in os.environ.get("PFTI_MODELS", "").split(",") if m.strip()]
              or list(MODEL_MATRIX))
    modes = [m.strip() for m in args.modes.split(",") if m.strip()]
    bad = [m for m in modes if m not in MODES]
    if bad:
        ap.error(f"unknown setting(s) {bad}; choose from {MODES}")
    if args.tasks_file:
        scen = json.loads(Path(args.tasks_file).read_text(encoding="utf-8"))
        if args.only_obstacle:
            scen = [sc for sc in scen
                    if sc.get("stratum", {}).get("obstacle") == args.only_obstacle]
            if not scen:
                ap.error(f"no task has the obstacle {args.only_obstacle!r}")
        for sc in scen:
            sc["data_dir"] = args.data_dir
        if any(sc["name"].startswith("Ctest_") for sc in scen) and not args.allow_untagged \
                and not _has_tag("pfti-stepC-prespec"):
            print("These are Step C TEST tasks, and the git tag pfti-stepC-prespec does not "
                  "exist yet. Commit and tag the pre-specification first.", flush=True)
            return 3
    else:
        scen = SCENARIO_SETS[args.scenarios]
    seeds = [int(x) for x in args.seeds.split(",")] if args.seeds else None

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    res = out / "results.jsonl"
    trace_dir = out / "traces" if args.save_traces else None
    if trace_dir:
        trace_dir.mkdir(exist_ok=True)

    if args.fake:
        from .providers import FakeLLM
        client = FakeLLM()
    else:
        from .providers import build_openai_client
        client = build_openai_client()

    meta = {"models": models, "modes": modes,
            "scenario_set": args.tasks_file or args.scenarios,
            "scenarios": [s["name"] for s in scen], "repeats": args.repeats,
            "only_obstacle": args.only_obstacle,
            "fake": args.fake, "temperature": args.temperature,
            "seeds": seeds, "run_timeout": args.run_timeout,
            "parse_text_calls": args.parse_text_calls,
            "expiry_steps": EXPIRY_STEPS,
            "expiry": {"base": EXPIRY_BASE, "factor": EXPIRY_FACTOR, "cap": EXPIRY_CAP},
            "started": time.strftime("%Y-%m-%d %H:%M:%S")}
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    reps = range(len(seeds)) if seeds else range(args.repeats)
    plan = [(rep, m, md, sc) for rep in reps for m in models
            for md in modes for sc in scen]
    done = _done_keys(res)
    todo = [p for p in plan if (p[0], p[1], p[2], p[3]["name"]) not in done]
    print(f"Steps 2+3: {len(plan)} runs planned, {len(plan) - len(todo)} already "
          f"done, {len(todo)} to go.  ({len(models)} models x {len(modes)} settings "
          f"x {len(scen)} tasks x {len(reps)} passes)", flush=True)

    _keep_awake(True)
    t_start, n_ok, consecutive_err = time.time(), 0, 0
    try:
        for i, (rep, model, mode, sc) in enumerate(todo, start=1):
            r, err = None, None
            for attempt in range(2):
                try:
                    r = run_scenario(sc, mode, client, model, use_fake=args.fake,
                                     logger=TraceLogger(),
                                     keep_transcripts=trace_dir is not None,
                                     parse_text_calls=args.parse_text_calls,
                                     sampling={"temperature": args.temperature,
                                               "seed": seeds[rep] if seeds else None},
                                     run_timeout=args.run_timeout)
                    break
                except Exception as e:      # server hiccup / model not pulled
                    err = f"{type(e).__name__}: {e}"
                    print(f"  ! {model} {mode} {sc['name']}: {err} (attempt {attempt + 1})",
                          flush=True)
                    time.sleep(0 if args.fake else 10)
            if r is None:
                consecutive_err += 1
                if consecutive_err >= 5:
                    print("Five runs in a row failed: is Ollama running? Stopping. "
                          "Start the same command again to resume.", flush=True)
                    return 2
                row = {"repeat": rep, "model": model, "mode": mode,
                       "scenario": sc["name"], "error": err}
            else:
                consecutive_err = 0
                n_ok += 1
                row = {"repeat": rep, "seed": seeds[rep] if seeds else None,
                       "model": model, "mode": mode,
                       "scenario": sc["name"], "kind": sc.get("kind"),
                       "family": sc.get("family", sc.get("kind")),
                       **({"stratum": sc["stratum"]} if "stratum" in sc else {}),
                       **{k: r.get(k) for k in KEEP}}
                if trace_dir is not None:
                    safe = model.replace(":", "_").replace("/", "_")
                    (trace_dir / f"{safe}__{mode}__{sc['name']}__r{rep}.json").write_text(
                        json.dumps({**row, "events": r["events"],
                                    "transcripts": r["transcripts"]},
                                   indent=1, default=str), encoding="utf-8")
            with res.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, default=str) + "\n")
            el = time.time() - t_start
            eta = el / i * (len(todo) - i)
            if r is not None:
                print(f"[{i}/{len(todo)}] pass {rep + 1} {model:<12} {mode:<15} "
                      f"{sc['name']:<18} {'OK  ' if r['success'] else 'fail'} "
                      f"{r['seconds']:5.1f}s  ETA {eta / 3600:4.1f} h", flush=True)
    finally:
        _keep_awake(False)
    meta["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    meta["hours"] = round((time.time() - t_start) / 3600, 2)
    (out / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"Done: {n_ok} runs in {meta['hours']} h. Results: {res}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
