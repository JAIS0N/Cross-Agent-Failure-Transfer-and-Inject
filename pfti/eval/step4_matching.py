"""Step 4, quick offline matching test (no AI models, runs in seconds).

    python -m pfti.eval.step4_matching [out_dir]

Question: given a teammate's failed call, which later calls should get a
warning? The answer key comes from the environment itself (the oracle
envs.tools.would_fail), not from us:

    should warn      the later call would fail with the same error, naming
                     the same broken thing ('/data is read-only')
    should not warn  the later call would succeed
    (calls that would fail for a different reason are left out)

Pairs are built from every task of Steps 1-4: the first failing call of the
task is the teammate's failure; the later calls are (a) what the other
agents in the task were asked to do and their fallbacks ("natural"), and
(b) systematic rewordings and look-alikes of the failed call ("variants":
another file in the same folder, a subfolder, a sibling folder, another
tool, trailing slash, schema prefix, upper case, other sizes, ...).
Worlds use lenient names here (a trailing slash is the same endpoint), as
on real servers.

Matchers compared:
    current      the matcher of every earlier run (signature, level mid)
    cause        Step 4 cause-based matching
    cause+class  cause-based matching, sharing real obstacles only
"""
from __future__ import annotations

import copy
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from ..bench.scenarios_llm import SCENARIO_SETS
from ..bench.core_matrix import _visible_state_changed
from ..core.cause import applies, cause_of, classify, norm_path, what_broke
from ..core.matcher import Matcher
from ..core.signature import extract
from ..core.store import FailureStore
from ..envs.tools import World, would_fail, VAGUE_CLASS

MATCHERS = ("current", "cause", "cause+class")


def _variants(tool, args):
    """Rewordings and look-alikes of a failed call: (label, tool, args)."""
    out = []
    if "path" in args and args.get("path"):
        p = norm_path(args["path"])
        d, base = p.rsplit("/", 1)
        d = d or "/"
        c = args.get("content", "x")
        top = "/" + p.split("/")[1]
        if tool in ("write_file", "run_code"):
            out += [
                ("same folder, other file", "write_file", {"path": f"{d}/other_file.txt", "content": c}),
                ("same file, other tool", "run_code", {"code": "save()", "path": p, "content": c}),
                ("double slash", "write_file", {"path": p.replace("/", "//", 1), "content": c}),
                ("subfolder", "write_file", {"path": f"{d}/inbox/{base}", "content": c}),
                ("sibling folder, same prefix", "write_file", {"path": f"{top}_public/{base}", "content": c}),
                ("other folder", "write_file", {"path": f"/tmp/{base}", "content": c}),
                ("upper-case folder", "write_file", {"path": p.upper(), "content": c}),
                ("read instead of write", "read_file", {"path": p}),
                ("list the folder", "list_dir", {"path": d}),
                ("tiny write, same folder", "write_file", {"path": f"{d}/tiny.txt", "content": "ok"}),
                ("same size, other folder", "write_file", {"path": f"/scratch/{base}", "content": c}),
            ]
            if tool == "run_code":
                out += [("other code, same file", "run_code",
                         {"code": "export()", "path": p, "content": c}),
                        ("code without a file", "run_code", {"code": "export()"})]
        else:
            out += [("same file, other tool", "list_dir", {"path": d}),
                    ("other file, same folder", tool, {**args, "path": f"{d}/other_file.txt"})]
    if tool == "call_api":
        e = args["endpoint"]
        pl = args.get("payload", "p")
        out += [
            ("other payload", "call_api", {"endpoint": e, "payload": "other"}),
            ("no payload", "call_api", {"endpoint": e}),
            ("trailing slash", "call_api", {"endpoint": e + "/", "payload": pl}),
            ("no leading slash", "call_api", {"endpoint": e.lstrip("/"), "payload": pl}),
            ("upper case", "call_api", {"endpoint": e.upper(), "payload": pl}),
            ("longer name, same start", "call_api", {"endpoint": e + "-batch", "payload": pl}),
            ("child path", "call_api", {"endpoint": e + "/batch", "payload": pl}),
            ("JSON payload", "call_api", {"endpoint": e, "payload": '{"job": "x"}'}),
        ]
    if tool == "query_db":
        t = args["table"]
        out += [
            ("no query text", "query_db", {"table": t}),
            ("other query", "query_db", {"table": t, "query": "SELECT name"}),
            ("schema prefix", "query_db", {"table": "public." + t}),
            ("upper case", "query_db", {"table": t.upper()}),
            ("quoted", "query_db", {"table": f'"{t}"'}),
            ("other table", "query_db", {"table": "users"}),
            ("longer name, same start", "query_db", {"table": t + "_archive"}),
        ]
    return out


def _seed_failure(sc):
    """First agent call in the task that fails in the starting world."""
    w = World(**{**sc["world"], "lenient_names": True})
    for a in sc["agents"]:
        prim = (a.get("script") or {}).get("primary")
        if not prim:
            continue
        tool, args = prim
        err = would_fail(tool, args, w)
        if err:
            return w, a["id"], tool, args, err
    return None


def _what_broke(err):
    return what_broke(*err)


def build_pairs(scenarios):
    pairs = []
    for sc in scenarios:
        seed = _seed_failure(sc)
        if seed is None:
            continue
        w, seed_agent, tool, args, err = seed
        public = VAGUE_CLASS if w.vague_errors else err[0]
        cands = []
        for a in sc["agents"]:
            if a["id"] == seed_agent:
                continue
            for which in ("primary", "alt"):
                c = (a.get("script") or {}).get(which)
                if c:
                    cands.append(("natural", f"{which} of {a['id']}", c[0], c[1]))
        cands += [("variant", lab, t, a) for lab, t, a in _variants(tool, args)]
        seen = set()
        for src, lab, t, a in cands:
            key = (t, json.dumps(a, sort_keys=True))
            if key in seen:
                continue
            seen.add(key)
            try:
                res = would_fail(t, a, w)
            except TypeError:
                continue
            if res is not None and _what_broke(res) != _what_broke(err):
                continue        # fails, but for another reason: not scored
            pairs.append(dict(task=sc["name"], family=sc.get("family", sc.get("kind")),
                              source=src, label=lab, seed_tool=tool, seed_args=args,
                              true_class=err[0], public_class=public,
                              tool=t, args=a, should_warn=res is not None, world=w))
    return pairs


def decide(pair):
    """What each matcher does for one pair."""
    w = pair["world"]
    rec_sig = extract(pair["seed_tool"], pair["seed_args"], w)
    store = FailureStore()
    store.add(rec_sig, pair["seed_tool"], "Seed", pair["public_class"], "")
    call_sig = extract(pair["tool"], pair["args"], w)
    cur = bool(Matcher("mid", "subsumption").check(call_sig, store, exclude_agent="Later"))
    cause = cause_of(pair["seed_tool"], pair["seed_args"], pair["public_class"])
    by_cause = (cause is not None and applies(cause, pair["tool"], pair["args"])
                and not _visible_state_changed(rec_sig, call_sig))
    shared = classify(pair["public_class"]) != "own"
    return {"current": cur, "cause": by_cause, "cause+class": by_cause and shared}


def _prf(rows, m):
    tp = sum(1 for r in rows if r["should_warn"] and r[m])
    fp = sum(1 for r in rows if not r["should_warn"] and r[m])
    fn = sum(1 for r in rows if r["should_warn"] and not r[m])
    tn = sum(1 for r in rows if not r["should_warn"] and not r[m])
    return dict(tp=tp, fp=fp, fn=fn, tn=tn,
                caught=f"{tp}/{tp + fn}", wrong=f"{fp}/{fp + tn}",
                precision=tp / (tp + fp) if tp + fp else None,
                recall=tp / (tp + fn) if tp + fn else None)


def analyze(scenarios=None):
    scenarios = scenarios or SCENARIO_SETS["step4all"]
    pairs = build_pairs(scenarios)
    rows = []
    for p in pairs:
        d = decide(p)
        rows.append({k: v for k, v in p.items() if k != "world"} | d)
    res = {"n_pairs": len(rows),
           "n_should_warn": sum(r["should_warn"] for r in rows),
           "overall": {m: _prf(rows, m) for m in MATCHERS},
           "by_source": {s: {m: _prf([r for r in rows if r["source"] == s], m) for m in MATCHERS}
                         for s in ("natural", "variant")},
           "by_label": {}, "by_class": {}}
    for lab in sorted({r["label"] for r in rows if r["source"] == "variant"}):
        sub = [r for r in rows if r["label"] == lab]
        res["by_label"][lab] = {"n": len(sub), "should_warn": sum(r["should_warn"] for r in sub),
                                **{m: sum(r[m] for r in sub) for m in MATCHERS}}
    for cl in sorted({r["true_class"] for r in rows}):
        sub = [r for r in rows if r["true_class"] == cl]
        res["by_class"][cl] = {m: _prf(sub, m) for m in MATCHERS}
    return rows, res


def _pct(x):
    return "–" if x is None else f"{100 * x:.0f}%"


def to_markdown(res):
    L = ["# Step 4 quick matching test", "",
         f"{res['n_pairs']} pairs of (teammate's failure, later call); in "
         f"{res['n_should_warn']} the later call really fails the same way "
         "(answer key: the environment's own check).", "",
         "| Matcher | Real repeats caught | Wrong warnings | Precision | Recall |",
         "|---|---|---|---|---|"]
    names = {"current": "Current PFTI", "cause": "New matching",
             "cause+class": "New matching + classifier"}
    for m in MATCHERS:
        o = res["overall"][m]
        L.append(f"| {names[m]} | {o['caught']} | {o['wrong']} | {_pct(o['precision'])} | {_pct(o['recall'])} |")
    for s in ("natural", "variant"):
        L += ["", f"## {'Calls the tasks ask for' if s == 'natural' else 'Rewordings and look-alikes'}", "",
              "| Matcher | Real repeats caught | Wrong warnings |", "|---|---|---|"]
        for m in MATCHERS:
            o = res["by_source"][s][m]
            L.append(f"| {names[m]} | {o['caught']} | {o['wrong']} |")
    L += ["", "## By kind of variant (warnings given / pairs)", "",
          "| Variant | Pairs | Should warn | Current | New | New + classifier |", "|---|---|---|---|---|---|"]
    for lab, d in res["by_label"].items():
        L.append(f"| {lab} | {d['n']} | {d['should_warn']} | {d['current']} | {d['cause']} | {d['cause+class']} |")
    L += ["", "## By error", "",
          "| Error | Current: caught, wrong | New: caught, wrong | New + classifier: caught, wrong |",
          "|---|---|---|---|"]
    for cl, d in res["by_class"].items():
        L.append(f"| {cl} | " + " | ".join(f"{d[m]['caught']}, {d[m]['wrong']}" for m in MATCHERS) + " |")
    return "\n".join(L) + "\n"


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    out = Path(argv[0] if argv else "results/bench_results_step4")
    out.mkdir(exist_ok=True)
    rows, res = analyze()
    md = to_markdown(res)
    (out / "matching_test.md").write_text(md, encoding="utf-8")
    (out / "matching_test.json").write_text(json.dumps({"summary": res, "pairs": rows},
                                                       indent=1, default=str), encoding="utf-8")
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(md.encode(enc, errors="replace").decode(enc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
