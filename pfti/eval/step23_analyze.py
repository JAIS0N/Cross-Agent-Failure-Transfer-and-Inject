"""Analysis for the Step 2 + 3 run (pfti.bench.run_step23).

    python -m pfti.eval.step23_analyze results/bench_results_step23

Writes <out>/summary.md and <out>/analysis.json. Pre-specified before the
real run (Oct 11):

Step 2, primary: task success, PFTI (`inject`) vs without (`off`), on the
  12 new tasks. Mixed-effects logistic regression (maximum likelihood,
  pfti/eval/glmm_aghq.py) with a random intercept per task and the warning
  effect allowed to vary by task; model as a fixed effect; the two passes
  are the repeated trials. Supporting: exact sign tests with one run, and
  one task, as the unit.
Step 2, secondary: actions, failed actions, damage left (half-written files
  + duplicate sends), agents that never recovered, recovery turns, tokens,
  time. Paired bootstrap over tasks.
Step 3: each warning variant against the current design (`inject`) and
  against `off`: success on all tasks, repeats that ran, success on the
  wrong-warning tasks, resends, tool calls written as text. Marked
  preliminary (descriptive, many comparisons).
Noise: silent (`shadow`) minus `off` for every metric; pass-1 vs pass-2
  agreement.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd
from scipy.stats import binomtest

STEP2 = ("strict", "budget", "side_effect", "vague")
METRICS = [("success", "tasks completed"), ("actions", "actions run"),
           ("failures", "failed actions"), ("peer_doomed_executed", "repeats that ran"),
           ("damage", "damage left (half-files + duplicates)"),
           ("unrecovered", "agents that never recovered"),
           ("total_tokens", "tokens"), ("seconds", "seconds")]
B = 5000


def load(out):
    rows = [json.loads(l) for l in open(os.path.join(out, "results.jsonl"), encoding="utf-8") if l.strip()]
    errs = [r for r in rows if r.get("error")]
    df = pd.DataFrame([r for r in rows if not r.get("error")])
    if df.empty:
        return df, errs
    key = ["repeat", "model", "mode", "scenario"]
    df = df.drop_duplicates(key, keep="last")          # a retried run counts once
    # compare like with like: keep only (pass, model, task) units that have
    # every setting (matters if the night ran out mid-pass)
    n_modes = df["mode"].nunique()
    full = df.groupby(["repeat", "model", "scenario"])["mode"].transform("nunique") == n_modes
    df = df[full].copy()
    df["success"] = df["success"].astype(int)
    df["damage"] = df["partial_files_left"] + df["duplicate_deliveries"]
    df["unrecovered"] = df["recovery"].apply(lambda v: sum(1 for _, t in v if t is None))
    df["recovery_turns"] = df["recovery"].apply(lambda v: [t for _, t in v if t is not None])
    return df, errs


def sign_p(better, worse):
    return float(binomtest(better, better + worse, 0.5).pvalue) if better + worse else 1.0


def paired(df, mode_a, mode_b, unit=("model", "scenario"), col="success"):
    """mode_b vs mode_a per model x task (passes averaged first: at
    temperature 0 the second pass is close to a duplicate of the first)."""
    g = df[df["mode"].isin([mode_a, mode_b])].groupby(list(unit) + ["mode"])[col].mean().unstack()
    j = g.dropna().rename(columns={mode_a: "a", mode_b: "b"})
    d = j["b"] - j["a"]
    return dict(units=int(len(j)), better=int((d > 0).sum()), worse=int((d < 0).sum()),
                same=int((d == 0).sum()), p=sign_p(int((d > 0).sum()), int((d < 0).sum())))


def paired_task(df, mode_a, mode_b, col="success"):
    g = df[df["mode"].isin([mode_a, mode_b])].groupby(["scenario", "mode"])[col].mean().unstack()
    g = g.dropna()
    d = g[mode_b] - g[mode_a]
    b_, w_ = int((d > 1e-12).sum()), int((d < -1e-12).sum())
    return dict(units=int(len(g)), better=b_, worse=w_, same=int(len(g) - b_ - w_), p=sign_p(b_, w_))


def boot_diff(df, mode_a, mode_b, col, seed=0):
    """Paired bootstrap over tasks of the total difference (b - a)."""
    g = df[df["mode"].isin([mode_a, mode_b])].groupby(["scenario", "mode"])[col].sum().unstack().dropna()
    if g.empty:
        return np.nan, [np.nan, np.nan]
    d = (g[mode_b] - g[mode_a]).values
    rng = np.random.default_rng(seed)
    bs = d[rng.integers(0, len(d), size=(B, len(d)))].sum(1)
    return float(d.sum()), [float(x) for x in np.percentile(bs, [2.5, 97.5])]


def glmm(df, mode_a="off", mode_b="inject"):
    from pfti.eval.glmm_aghq import NestedGLMM
    sub = df[df["mode"].isin([mode_a, mode_b])]
    models = sorted(sub["model"].unique())
    units = []
    for (m, sc), g in sub.groupby(["model", "scenario"]):
        a, b = g[g["mode"] == mode_a], g[g["mode"] == mode_b]
        if a.empty or b.empty:
            continue
        units.append(dict(log=sc, case=sc, x=[1.0] + [float(m == mm) for mm in models[1:]],
                          k0=int(a.success.sum()), n0=len(a), k1=int(b.success.sum()), n1=len(b)))
    xn = ["Intercept"] + ["model=" + mm for mm in models[1:]]
    out = {}
    # passes enter as repeated trials of a model x task unit, with that
    # unit's own random intercept so near-duplicate passes are not treated
    # as independent evidence
    for lab, comps in (("intercept", ("case", "unit")),
                       ("varies_by_task", ("case", "unit", "slope", "corr"))):
        try:
            # 12 quadrature nodes: 4 random effects at 20 nodes is too slow on
            # a laptop, and 12 vs 20 changed nothing in the Step 1 checks
            out[lab] = NestedGLMM(units, xn, components=comps, q=12).summary()
        except Exception as e:      # e.g. complete separation
            out[lab] = {"error": f"{type(e).__name__}: {e}"}
    return out


def k_n(s):
    return f"{int(s.sum())}/{len(s)} ({s.mean() * 100:.0f}%)" if len(s) else "–"


def analyze(out):
    df, errs = load(out)
    meta = json.load(open(os.path.join(out, "meta.json"), encoding="utf-8"))
    L, R = ["# Steps 2 and 3: results\n"], {"meta": meta, "errors": len(errs)}
    if df.empty:
        L.append("_No finished runs yet._")
        return "\n".join(L), R
    passes = sorted(df["repeat"].unique())
    L.append(f"{len(df)} runs ({len(errs)} errors), {df.model.nunique()} models, "
             f"{df['mode'].nunique()} settings, {df.scenario.nunique()} tasks, "
             f"{len(passes)} pass(es). Temperature {meta.get('temperature', 0)}.\n")

    new = df[df["family"].isin(STEP2)]
    base = df[~df["family"].isin(STEP2)]

    # ------------------------------------------------------------ Step 2
    L += ["## Step 2: does PFTI raise task success when failures are costly?\n",
          "### Tasks completed, by family\n",
          "| family | without PFTI | silent | with PFTI |", "|---|--:|--:|--:|"]
    for fam in STEP2 + ("all new",):
        s = new if fam == "all new" else new[new.family == fam]
        L.append(f"| {fam} | " + " | ".join(k_n(s[s["mode"] == m].success)
                                            for m in ("off", "shadow", "inject")) + " |")
    L.append("")
    if {"off", "inject"} <= set(new["mode"]):
        pr, pt = paired(new, "off", "inject"), paired_task(new, "off", "inject")
        gm = glmm(new)
        R["step2"] = dict(per_run=pr, per_task=pt, glmm=gm)
        L += ["### Primary test (pre-specified)\n",
              "| method | result | p |", "|---|---|--:|"]
        for lab, key in (("Mixed model, warning effect may vary by task (primary)", "varies_by_task"),
                         ("Mixed model, task intercepts only", "intercept")):
            g = gm[key]
            if "error" in g:
                L.append(f"| {lab} | did not fit ({g['error']}) | |")
            elif not np.isfinite(g.get("OR_lo", np.nan)) or not np.isfinite(g.get("OR_hi", np.nan)) \
                    or abs(g["beta_inject"]) > 7:
                L.append(f"| {lab} | not estimable: one setting wins (almost) every run "
                         f"(complete separation); use the sign tests below | {g['p']:.3f} |")
            else:
                L.append(f"| {lab} | odds ratio {g['OR']:.2f} (95% CI {g['OR_lo']:.2f}–{g['OR_hi']:.2f}) | {g['p']:.3f} |")
        L += [f"| Sign test, one model × task = one unit (passes averaged) | {pr['better']} better, {pr['worse']} worse, {pr['same']} same | {pr['p']:.3f} |",
              f"| Sign test, one task = one unit | {pt['better']} better, {pt['worse']} worse, {pt['same']} same | {pt['p']:.3f} |", ""]

        L += ["### Secondary measures (totals; difference with PFTI, 95% CI by bootstrap over tasks)\n",
              "| family | measure | without | with | difference [95% CI] |", "|---|---|--:|--:|--:|"]
        for fam in STEP2:
            s = new[new.family == fam]
            for col, lab in METRICS[1:]:
                a, b = s[s["mode"] == "off"][col].sum(), s[s["mode"] == "inject"][col].sum()
                d, ci = boot_diff(s, "off", "inject", col)
                fmt = (lambda v: f"{v:,.0f}") if col in ("total_tokens", "seconds") else (lambda v: f"{v:g}")
                L.append(f"| {fam} | {lab} | {fmt(a)} | {fmt(b)} | {d:+,.0f} [{ci[0]:+,.0f}, {ci[1]:+,.0f}] |")
        rt = {m: [t for v in new[new["mode"] == m].recovery_turns for t in v] for m in ("off", "inject")}
        L.append(f"\nMedian turns from first trouble to recovery (agents that recovered): "
                 f"without {np.median(rt['off']) if rt['off'] else float('nan'):.1f}, "
                 f"with {np.median(rt['inject']) if rt['inject'] else float('nan'):.1f}.\n")

    # ------------------------------------------------- earlier tasks
    if {"off", "inject"} <= set(base["mode"]):
        pb = paired(base, "off", "inject")
        L += ["### For comparison: the 11 earlier tasks\n",
              f"Tasks completed: without {k_n(base[base['mode'] == 'off'].success)}, "
              f"with {k_n(base[base['mode'] == 'inject'].success)} "
              f"({pb['better']} better, {pb['worse']} worse, sign test p = {pb['p']:.3f}). "
              f"Repeats that ran: {int(base[base['mode'] == 'off'].peer_doomed_executed.sum())} → "
              f"{int(base[base['mode'] == 'inject'].peer_doomed_executed.sum())}.\n"]
        R["base"] = pb

    # ------------------------------------------------------------ Step 3
    variants = [m for m in ("inject_failonly", "inject_alt", "notify", "hardblock", "separate_msg")
                if m in set(df["mode"])]
    if variants and "inject" in set(df["mode"]):
        adv = df[df["kind"] == "adversarial_fp"]
        L += ["## Step 3: which warning design works best? (preliminary)\n",
              "All tasks unless noted. 'vs current' compares each model × task with the "
              "same model × task under the current design (`inject`), passes averaged. "
              "`notify` changes two things at once (no holding, and notes up front). "
              "In the side-effect tasks the call that 'fails' is still needed (it goes "
              "through), so blocking it costs the task: see the family table.\n",
              "| setting | tasks completed | vs current: better / worse (p) | repeats that ran | "
              "wrong-warning tasks completed | resends after a warning | tool calls written as text | tokens |",
              "|---|--:|--:|--:|--:|--:|--:|--:|"]
        R["step3"] = {}
        for m in ["off", "inject"] + variants:
            s = df[df["mode"] == m]
            vs = paired(df, "inject", m) if m != "inject" else None
            R["step3"][m] = dict(success=int(s.success.sum()), n=len(s), vs_inject=vs)
            L.append(f"| {m} | {k_n(s.success)} | "
                     + (f"{vs['better']} / {vs['worse']} ({vs['p']:.2f})" if vs else "–") + " | "
                     f"{int(s.peer_doomed_executed.sum())} | {k_n(adv[adv['mode'] == m].success)} | "
                     f"{int(s.ignored_warnings.sum())} | {int(s.text_calls.sum())} | {int(s.total_tokens.sum()):,} |")
        if "inject_alt" in variants:
            a = df[df["mode"] == "inject_alt"]
            L.append(f"\n`inject_alt` showed a verified alternative in {int(a.alt_shown.sum())} of "
                     f"{int(a.warnings_delivered.sum())} warnings (it needs the teammate to have "
                     "recovered first).")
        L.append("\nBy family, tasks completed:\n")
        L.append("| setting | " + " | ".join(STEP2) + " | earlier tasks |")
        L.append("|---|" + "--:|" * (len(STEP2) + 1))
        for m in ["off", "inject"] + variants:
            s = df[df["mode"] == m]
            L.append(f"| {m} | " + " | ".join(k_n(s[s.family == f].success) for f in STEP2)
                     + f" | {k_n(s[~s.family.isin(STEP2)].success)} |")
        L.append("")

    # ------------------------------------------------------------ noise
    if {"off", "shadow"} <= set(df["mode"]):
        L += ["## Noise: silent (shadow) minus without (off), every measure\n",
              "| pass | " + " | ".join(lab for _, lab in METRICS) + " |",
              "|---|" + "--:|" * len(METRICS)]
        for p in passes + ["all"]:
            s = df if p == "all" else df[df["repeat"] == p]
            cells = []
            for col, _ in METRICS:
                a, b = s[s["mode"] == "off"][col].sum(), s[s["mode"] == "shadow"][col].sum()
                cells.append(f"{b - a:+,.0f}" if col in ("total_tokens", "seconds") else f"{b - a:+g}")
            L.append(f"| {p if p == 'all' else p + 1} | " + " | ".join(cells) + " |")
        L.append("")
    if len(passes) >= 2:
        w = df.pivot_table(index=["model", "mode", "scenario"], columns="repeat", values="success")
        w = w.dropna()
        agree = float((w[passes[0]] == w[passes[1]]).mean()) if len(w) else float("nan")
        R["pass_agreement"] = agree
        L.append(f"Pass 1 and pass 2 gave the same outcome in {agree * 100:.0f}% of "
                 f"{len(w)} model × setting × task cells.\n")

    L += ["## Read with care\n",
          "- Temperature 0, one model call per agent turn; the two passes measure run-to-run noise, "
          "not independent samples of the task.",
          "- The new tasks were built so that a failure is costly; they show where PFTI can matter, "
          "not how often such settings occur in practice.",
          "- Step 3 makes several comparisons on the same runs; treat its p-values as descriptive.",
          ""]
    return "\n".join(L), R


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    out = argv[0] if argv else "results/bench_results_step23"
    md, R = analyze(out)
    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as f:
        f.write(md)
    with open(os.path.join(out, "analysis.json"), "w", encoding="utf-8") as f:
        json.dump(R, f, indent=1, default=float)
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    print(md.encode(enc, errors="replace").decode(enc))   # Windows consoles lack some symbols
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
