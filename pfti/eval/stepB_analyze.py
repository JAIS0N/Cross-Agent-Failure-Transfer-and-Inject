"""Analysis for the Step B run (Prof. Hailu, Nov 13).

    python -m pfti.eval.stepB_analyze results/bench_results_stepB

Step B is design work (evidence-based expiry, the "what worked" ablation, the
missing counter-case), not a confirmation: that is Step 5. So there is no
primary test here. Every comparison uses the TASK as the unit (passes and
models averaged inside a task): 95% interval by bootstrap over tasks, p by an
exact sign-flip randomization test over tasks (pfti/eval/stepA_clustered.py).
"""
from __future__ import annotations

import json
import os
import sys

from .stepA_clustered import compare, load

SETTINGS = ("off", "inject", "pfti4", "pfti4_noclass", "pfti4_noexpire",
            "pfti4_nocause", "pfti4_noalt")
NAMES = {"off": "without PFTI", "inject": "current PFTI", "pfti4": "new PFTI",
         "pfti4_noclass": "new, no classifier", "pfti4_noexpire": "new, no expiry",
         "pfti4_nocause": "new, old matching", "pfti4_noalt": "new, no 'what worked'"}
GROUPS = (("step4", "Step 4 tasks"), ("step2", "Step 2 tasks"), ("earlier", "earlier tasks"))
COUNTER = ("shared_schema", "still_broken", "lookalike_disk", "reword_counter")
STEP4_FAMILIES = ("own_mistake", "time_passes", "reworded", "lookalike")


def _kn(s):
    return f"{int(s.sum())}/{len(s)} ({100 * s.mean():.0f}%)" if len(s) else "–"


def _cmp_cell(df, a, b, col="success"):
    sub = df[df["mode"].isin([a, b])]
    if sub.empty or set(sub["mode"]) != {a, b}:
        return "–"
    r = compare(sub, a, b, col)
    return f"{r['diff']:+.0f} [{r['lo']:+.0f}, {r['hi']:+.0f}] p={r['p']:.2f}"


def analyze(out):
    df = load(os.path.join(out, "results.jsonl"))
    meta = json.load(open(os.path.join(out, "meta.json"), encoding="utf-8"))
    modes = [m for m in SETTINGS if m in set(df["mode"])]
    # keep only tasks every present setting finished (like-for-like)
    full = df.groupby("scenario")["mode"].nunique()
    df = df[df.scenario.isin(full[full == len(modes)].index)]
    L = ["# Step B: results\n",
         f"{len(df)} runs, {df.model.nunique()} models, {len(modes)} settings, "
         f"{df.scenario.nunique()} tasks. Expiry: starts at {meta.get('expiry', {}).get('base')} steps, "
         f"x{meta.get('expiry', {}).get('factor')} when the same failure comes back after expiry, "
         f"cap {meta.get('expiry', {}).get('cap')}.\n"]
    R = {"modes": modes}
    n = {g: df[df.group == g].scenario.nunique() for g, _ in GROUPS}
    L += ["## Runs completed\n",
          "| setting | " + " | ".join(f"{lab} ({n[g]})" for g, lab in GROUPS) +
          " | wrong warnings | missed warnings | repeats that ran | tokens |",
          "|---|" + "--:|" * 7]
    for m in modes:
        a = df[df["mode"] == m]
        L.append(f"| {NAMES[m]} | " + " | ".join(_kn(a[a.group == g].success) for g, _ in GROUPS) +
                 f" | {int(a.held_fp.sum())} | {int(a.missed.sum()) if m != 'off' else '–'} | "
                 f"{int(a.same_cause_executed.sum())} | {int(a.total_tokens.sum()):,} |")
    L.append("")
    pairs = [("off", "inject"), ("off", "pfti4"), ("inject", "pfti4")] + \
            [("pfti4", m) for m in ("pfti4_noclass", "pfti4_noexpire", "pfti4_nocause", "pfti4_noalt")]
    L += ["## Differences, task as the unit\n",
          "Runs completed, B minus A; 95% interval (bootstrap over tasks); exact randomization p.\n",
          "| A to B | " + " | ".join(lab for _, lab in GROUPS) + " | all tasks |", "|---|---|---|---|---|"]
    R["compare"] = {}
    for a, b in pairs:
        if a not in modes or b not in modes:
            continue
        cells = [_cmp_cell(df[df.group == g], a, b) for g, _ in GROUPS] + [_cmp_cell(df, a, b)]
        R["compare"][f"{a}->{b}"] = cells
        L.append(f"| {NAMES[a]} to {NAMES[b]} | " + " | ".join(cells) + " |")
    if {"off", "pfti4"} <= set(modes):
        L.append(f"\nTokens, without to new PFTI, all tasks: {_cmp_cell(df, 'off', 'pfti4', 'total_tokens')}.\n")
    s4 = df[df.group == "step4"]
    if len(s4):
        L += ["## Step 4 tasks, one by one\n",
              "| task | " + " | ".join(NAMES[m] for m in modes) + " |", "|---|" + "--:|" * len(modes)]
        for fam in STEP4_FAMILIES:
            for sc in sorted(s4[s4.family == fam].scenario.unique()):
                t = s4[s4.scenario == sc]
                L.append(f"| {sc}{' (counter-case)' if sc in COUNTER else ''} | " + " | ".join(
                    f"{int(t[t['mode'] == m].success.sum())}/{len(t[t['mode'] == m])}" for m in modes) + " |")
        L.append("")
    if "pfti4" in modes:
        a = df[df["mode"] == "pfti4"]
        L.append(f"New PFTI: {int(a.reactivated.sum())} warnings re-activated because the same failure "
                 f"came back after expiry; {int(a.expired_skipped.sum())} matches skipped as expired; "
                 f"{int(a.retired.sum())} warnings ended by a teammate's success.\n")
    reps = sorted(df["repeat"].unique())
    if len(reps) >= 2:
        w = df.pivot_table(index=["model", "mode", "scenario"], columns="repeat", values="success").dropna()
        L.append(f"Pass 1 and pass 2 agreed in {100 * float((w[reps[0]] == w[reps[1]]).mean()):.0f}% "
                 f"of {len(w)} cells.\n")
    L += ["## Read with care\n",
          "- Design work, not a confirmation: Step 5 tests the frozen design on tasks we did not write.",
          "- Temperature 0: passes are near-copies, so every interval uses the task as the unit.",
          "- The Step 4 tasks were built to test these changes; the four counter-cases are the fair check.", ""]
    return "\n".join(L), R


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    out = argv[0] if argv else "results/bench_results_stepB"
    md, R = analyze(out)
    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as f:
        f.write(md)
    with open(os.path.join(out, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(R, f, indent=2, default=float)
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(md.encode(enc, errors="replace").decode(enc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
