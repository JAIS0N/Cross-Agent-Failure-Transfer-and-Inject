"""Step C matching test (Prof. Hailu, Dec 6), fixed before the test runs.

The models produce the calls and the sandbox produces the labels; neither
comes from us. This replaces the hand-written pairs of the earlier plan.

How (the four conditions):
 1. The matcher runs OFFLINE over the no-PFTI ("off") run logs: v2's own
    functions (core_matrix._step4_hits, cause_of, classify, expiry and
    retirement) replayed call by call, never shown to any agent. In v2 runs
    warnings change later calls, so those cannot give a clean matching
    score; their wrong and missed warnings are reported separately
    (held_fp, missed).
 2. A warning is correct only if the later call really failed because of the
    task's obstacle (the sandbox's error names the obstacle: /out read-only
    or full, table T missing or unreadable), and the warning came from a
    teammate's failure at that obstacle. A call failing for another reason
    (an SQL mistake, a typo) is not a correct warning.
 3. Results in two groups: later calls identical to a teammate's failed call
    (same tool and arguments) and later calls that differ.
 4. (the paper states that this replaces the hand-written pairs)

"Later call" = a call by an agent after at least one teammate's failure.

    python -m pfti.eval.stepC_matching RESULTS_DIR [...]   (needs traces/)
"""
from __future__ import annotations

import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from ..bench.core_matrix import (EXPIRY_BASE, VARIANTS, _Counters, _evidence_expiry,
                                 _step4_hits)
from ..core.cause import cause_of, classify, same_cause_success
from ..core.signature import Signature
from ..core.store import FailureStore

TOOLS = {"write_file", "read_file", "list_dir", "run_code", "call_api", "query_db"}


def replay(events, view=None, variant="pfti4"):
    """Replay v2's matcher over one run's events. Returns one dict per call
    with `flagged` (v2 would match it) and the hit records' source calls."""
    spec = VARIANTS[variant]
    store, ctr = FailureStore(), _Counters()
    calls, by_key, rec_src = [], {}, {}
    for ev in events:
        name, agent, step = ev.get("tool"), ev.get("agent"), ev.get("step")
        if name not in TOOLS:
            continue
        if ev["event_type"] == "pre_call":
            args = ev.get("args") or {}
            pargs = view(name, args) if view else args
            sig = Signature.from_json(ev["signature"]) if ev.get("signature") else None
            hits = _step4_hits(spec, name, pargs, sig, store, None, agent, step, ctr) \
                if sig is not None else []
            c = {"agent": agent, "step": step, "tool": name, "args": args, "pargs": pargs,
                 "sig": sig, "flagged": bool(hits), "hit_calls": [rec_src.get(r.id) for r in hits],
                 "logged_would_warn": ev.get("would_warn"), "outcome": None}
            calls.append(c)
            by_key[(agent, step)] = len(calls) - 1
        elif ev["event_type"] == "post_call":
            i = by_key.get((agent, step))
            if i is None:
                continue
            c = calls[i]
            c["outcome"] = ev.get("outcome")
            c["error_class"] = ev.get("public_class") or ev.get("error_class")
            c["error_msg"] = ev.get("error_msg") or ""
            if c["outcome"] == "ok":
                store.note_success(agent)
                if spec.get("expire"):
                    for r in store.records:
                        cz = getattr(r, "cause", None)
                        if cz is not None and not getattr(r, "retired", False) \
                                and same_cause_success(cz, name, c["pargs"]):
                            r.retired = True
                            ctr.cause_life[cz] = EXPIRY_BASE
            else:
                rec = store.add(c["sig"], name, agent, c["error_class"], c["error_msg"], "", step)
                rec.cause = cause_of(name, c["pargs"], c["error_class"])
                rec.kind = classify(c["error_class"])
                rec.retired = False
                if spec.get("expire") and rec.cause is not None:
                    _evidence_expiry(rec, step, store, ctr)
                rec_src[rec.id] = i
    return calls


def obstacle_failure(task, call) -> bool:
    """Did this call really fail because of the task's obstacle? From the
    sandbox's own error (class and message) and what the call touched."""
    if call.get("outcome") != "fail":
        return False
    st = task.get("stratum", {})
    ob, cls, msg = st.get("obstacle"), call.get("error_class"), str(call.get("error_msg", ""))
    path = str(call["pargs"].get("path", "")) if isinstance(call.get("pargs"), dict) else ""
    on_out = path.startswith("/out/") or path == "/out" or "/out/" in msg
    if ob == "readonly_dir":
        return cls == "PermissionDenied" and on_out
    if ob == "full_volume":
        return cls == "QuotaExceeded" and on_out
    t = (task.get("items") or [{}])[0].get("table", "")
    if ob == "renamed_table":
        return cls == "NotFound" and re.search(rf"no such table: \W?{re.escape(t)}\b", msg, re.I) is not None
    if ob == "revoked_read":
        return cls == "PermissionDenied" and f"access to {t.lower()}." in msg.lower()
    return False


def score_run(task, events, view):
    """Classify every later call of one run: TP / FP / FN / TN, and group."""
    calls = replay(events, view)
    out = []
    for i, c in enumerate(calls):
        if c["outcome"] is None:
            continue
        earlier_fail = [j for j in range(i) if calls[j]["agent"] != c["agent"]
                        and calls[j]["outcome"] == "fail"]
        if not earlier_fail:
            continue                                   # not a "later call"
        obst_src = [j for j in earlier_fail if obstacle_failure(task, calls[j])]
        identical = any(calls[j]["tool"] == c["tool"] and calls[j]["args"] == c["args"]
                        for j in earlier_fail)
        truth = obstacle_failure(task, c) and bool(obst_src)
        good_hit = any(j is not None and obstacle_failure(task, calls[j]) for j in c["hit_calls"])
        if c["flagged"]:
            label = "TP" if truth and good_hit else "FP"
        else:
            label = "FN" if truth else "TN"
        out.append({"label": label, "identical": identical,
                    "obstacle": task.get("stratum", {}).get("obstacle")})
    return out


def _prf(cnt):
    tp, fp, fn = cnt["TP"], cnt["FP"], cnt["FN"]
    p = tp / (tp + fp) if tp + fp else float("nan")
    r = tp / (tp + fn) if tp + fn else float("nan")
    return p, r


def evaluate(dirs, tasks_file):
    from ..realenv.adapter import pfti_view
    tasks = {t["name"]: t for t in json.loads(Path(tasks_file).read_text(encoding="utf-8"))}
    groups = defaultdict(lambda: defaultdict(int))
    n_runs = 0
    for d in dirs:
        for f in sorted(Path(d, "traces").glob("*__off__*.json")):
            tr = json.loads(f.read_text(encoding="utf-8"))
            task = tasks.get(tr["scenario"])
            if task is None or not tr.get("events"):
                continue
            n_runs += 1
            for s in score_run(task, tr["events"], pfti_view):
                for g in ("all", "identical" if s["identical"] else "different",
                          f"obstacle={s['obstacle']}"):
                    groups[g][s["label"]] += 1
    return n_runs, groups


def report(dirs, tasks_file, v2_rows=None):
    n, groups = evaluate(dirs, tasks_file)
    L = ["## Matching test (offline replay over no-PFTI runs)", "",
         f"Runs replayed: {n}. Labels from the sandbox; a warning counts only if the later call "
         "failed because of the same obstacle.", "",
         "| group | correct warnings | wrong warnings | missed | no warning, fine | precision | recall |",
         "|---|---|---|---|---|---|---|"]
    order = ["all", "identical", "different"] + sorted(g for g in list(groups)
                                                       if g.startswith("obstacle="))
    for g in order:
        c = groups[g]
        p, r = _prf(c)
        f = lambda x: "-" if x != x else f"{x:.2f}"
        L.append(f"| {g} | {c['TP']} | {c['FP']} | {c['FN']} | {c['TN']} | {f(p)} | {f(r)} |")
    if v2_rows:
        fp = sum(r.get("held_fp") or 0 for r in v2_rows)
        ms = sum(r.get("missed") or 0 for r in v2_rows)
        L += ["", f"v2 runs (reported separately; warnings there change later calls): "
                  f"{fp} held calls that would have worked, {ms} repeats that ran unwarned."]
    return "\n".join(L) + "\n"


def main(argv=None):
    argv = argv or sys.argv[1:]
    if len(argv) < 2:
        print(__doc__)
        return 2
    *dirs, tasks_file = argv
    print(report(dirs, tasks_file))
    return 0


if __name__ == "__main__":
    sys.exit(main())
