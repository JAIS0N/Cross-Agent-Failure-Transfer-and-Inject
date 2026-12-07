"""Analysis for the Step 4 run (pfti.bench.run_step23 --scenarios step4all).

    python -m pfti.eval.step4_analyze results/bench_results_step4

Writes <out>/summary.md and <out>/analysis.json. Fixed before the real run
(Oct 30), so the analysis cannot be tuned to the results:

Primary: task success, new PFTI (`pfti4`) vs current PFTI (`inject`), on the
  12 Step 4 tasks. Same model as the Step 2 primary test: mixed-effects
  logistic regression (maximum likelihood, pfti/eval/glmm_aghq.py), random
  intercept per task and per model x task, warning effect allowed to vary
  by task, model as a fixed effect. Supporting: sign tests with one
  model x task and one task as the unit (passes averaged).
No-loss checks: pfti4 vs inject on the 12 Step 2 tasks and on the 11
  earlier tasks (difference in tasks completed, 95% CI by bootstrap over
  tasks; sign test).
What each change adds (descriptive): each ablation against pfti4, by group:
  tasks completed, wrong warnings (a call held that would have worked),
  missed warnings (a repeat of a teammate's failure that ran with no
  warning), repeats that ran.
Counter-cases (shared_schema, still_broken, lookalike_disk) are reported on
  their own: they are where the new design is expected to do worse.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np

from .step23_analyze import STEP2, B, boot_diff, glmm, k_n, load, paired, paired_task

STEP4 = ("own_mistake", "time_passes", "reworded", "lookalike")
COUNTER = ("shared_schema", "still_broken", "lookalike_disk")
SETTINGS = ("off", "inject", "pfti4", "pfti4_noclass", "pfti4_noexpire", "pfti4_nocause")
NAMES = {"off": "without PFTI", "inject": "current PFTI", "pfti4": "new PFTI",
         "pfti4_noclass": "new, no classifier", "pfti4_noexpire": "new, no expiry",
         "pfti4_nocause": "new, old matching"}
GROUP_NAMES = {"own_mistake": "own mistake", "time_passes": "time passes",
               "reworded": "different words", "lookalike": "look-alike"}


def _glmm_line(lab, g):
    if "error" in g:
        return f"| {lab} | did not fit ({g['error']}) | |"
    no_ci = not np.isfinite(g.get("OR_lo", np.nan)) or not np.isfinite(g.get("OR_hi", np.nan))
    if no_ci and abs(g["beta_inject"]) <= 7 and not g.get("separated"):
        return (f"| {lab} | odds ratio {g['OR']:.2f}; 95% interval not found: the effect differs "
                f"so much between tasks that the model cannot pin it down "
                f"(task-to-task spread at its limit: {', '.join(g.get('sd_at_bound', [])) or '–'}) "
                f"| {g['p']:.3f} |")
    if not np.isfinite(g.get("OR_lo", np.nan)) or not np.isfinite(g.get("OR_hi", np.nan)) \
            or abs(g["beta_inject"]) > 7:
        return (f"| {lab} | not estimable: one setting wins (almost) every run "
                f"(complete separation); use the sign tests below | {g['p']:.3f} |")
    return f"| {lab} | odds ratio {g['OR']:.2f} (95% CI {g['OR_lo']:.2f}–{g['OR_hi']:.2f}) | {g['p']:.3f} |"


def analyze(out):
    df, errs = load(out)
    meta = json.load(open(os.path.join(out, "meta.json"), encoding="utf-8"))
    L, R = ["# Step 4: results\n"], {"meta": meta, "errors": len(errs)}
    if df.empty:
        L.append("_No finished runs yet._")
        return "\n".join(L), R
    passes = sorted(df["repeat"].unique())
    modes = [m for m in SETTINGS if m in set(df["mode"])]
    L.append(f"{len(df)} runs ({len(errs)} errors), {df.model.nunique()} models, "
             f"{len(modes)} settings, {df.scenario.nunique()} tasks, {len(passes)} pass(es).\n")
    s4 = df[df["family"].isin(STEP4)]
    s2 = df[df["family"].isin(STEP2)]
    base = df[~df["family"].isin(STEP2 + STEP4)]

    # ------------------------------------------------------- overview
    L += ["## Tasks completed\n",
          "| setting | Step 4 tasks | Step 2 tasks | earlier tasks | wrong warnings | "
          "missed warnings | repeats that ran | tokens |",
          "|---|--:|--:|--:|--:|--:|--:|--:|"]
    R["overview"] = {}
    for m in modes:
        a = df[df["mode"] == m]
        R["overview"][m] = {k: int(a[c].sum()) for k, c in
                            (("success", "success"), ("wrong", "held_fp"), ("missed", "missed"),
                             ("repeats_ran", "same_cause_executed"),
                             ("repeats_ran_same_tool", "peer_doomed_executed"),
                             ("tokens", "total_tokens"))}
        L.append(f"| {NAMES[m]} | {k_n(s4[s4['mode'] == m].success)} | {k_n(s2[s2['mode'] == m].success)} | "
                 f"{k_n(base[base['mode'] == m].success)} | {int(a.held_fp.sum())} | "
                 f"{int(a.missed.sum()) if m != 'off' else '–'} | {int(a.same_cause_executed.sum())} | "
                 f"{int(a.total_tokens.sum()):,} |")
    L.append("\nWrong warning: a call held that would have worked. Repeat that ran: a call that "
             "failed the same way a teammate's call already had (same error naming the same "
             "folder, service or table, with any tool). Missed warning: such a repeat that ran "
             "with no warning. All counted by the environment's own check, over all tasks "
             "(analysis.json also keeps the Step 2 count, same tool only).\n")

    # ------------------------------------------------------- primary
    if {"inject", "pfti4"} <= set(s4["mode"]):
        pr, pt = paired(s4, "inject", "pfti4"), paired_task(s4, "inject", "pfti4")
        gm = glmm(s4, "inject", "pfti4")
        d, ci = boot_diff(s4, "inject", "pfti4", "success")
        R["primary"] = dict(per_run=pr, per_task=pt, glmm=gm, boot=dict(diff=d, ci=ci))
        L += ["## Primary test (fixed before the run): new vs current PFTI, 12 Step 4 tasks\n",
              "| method | result | p |", "|---|---|--:|",
              _glmm_line("Mixed model, effect may vary by task (primary)", gm["varies_by_task"]),
              _glmm_line("Mixed model, task intercepts only", gm["intercept"]),
              f"| Sign test, one model × task = one unit (passes averaged) | {pr['better']} better, "
              f"{pr['worse']} worse, {pr['same']} same | {pr['p']:.3f} |",
              f"| Sign test, one task = one unit | {pt['better']} better, {pt['worse']} worse, "
              f"{pt['same']} same | {pt['p']:.3f} |",
              f"| Bootstrap over tasks | {d:+.0f} runs [{ci[0]:+.0f}, {ci[1]:+.0f}] | – |", ""]

    # ------------------------------------------------------- by task
    if len(s4):
        L += ["### Step 4 tasks, one by one (runs completed)\n",
              "| group | task | " + " | ".join(NAMES[m] for m in modes) + " |",
              "|---|---|" + "--:|" * len(modes)]
        for fam in STEP4:
            for sc in sorted(s4[s4.family == fam].scenario.unique()):
                t = s4[s4.scenario == sc]
                lab = sc + (" (counter-case)" if sc in COUNTER else "")
                L.append(f"| {GROUP_NAMES[fam]} | {lab} | " + " | ".join(
                    f"{int(t[t['mode'] == m].success.sum())}/{len(t[t['mode'] == m])}" for m in modes) + " |")
        L.append("")

    # ------------------------------------------------------- no-loss checks
    R["no_loss"] = {}
    L += ["## No-loss checks: new vs current PFTI on the older tasks\n",
          "| tasks | current | new | difference in runs [95% CI] | better / worse (sign test p) |",
          "|---|--:|--:|--:|--:|"]
    for lab, s in (("12 Step 2 tasks", s2), ("11 earlier tasks", base)):
        if {"inject", "pfti4"} <= set(s["mode"]):
            d, ci = boot_diff(s, "inject", "pfti4", "success")
            p = paired(s, "inject", "pfti4")
            R["no_loss"][lab] = dict(diff=d, ci=ci, sign=p)
            L.append(f"| {lab} | {k_n(s[s['mode'] == 'inject'].success)} | {k_n(s[s['mode'] == 'pfti4'].success)} | "
                     f"{d:+.0f} [{ci[0]:+.0f}, {ci[1]:+.0f}] | {p['better']} / {p['worse']} ({p['p']:.2f}) |")
    if {"off", "pfti4"} <= set(s2["mode"]):
        d, ci = boot_diff(s2, "off", "pfti4", "success")
        R["no_loss"]["step2_vs_off"] = dict(diff=d, ci=ci)
        L.append(f"\nStep 2 tasks, new PFTI vs without: {d:+.0f} runs [{ci[0]:+.0f}, {ci[1]:+.0f}] "
                 f"(Step 2 found +14 for current PFTI).\n")

    # ------------------------------------------------------- what each change adds
    abl = [m for m in ("pfti4_noclass", "pfti4_noexpire", "pfti4_nocause") if m in modes]
    if abl and "pfti4" in modes:
        L += ["## What each change adds (descriptive)\n",
              "Each row turns one change off. Runs completed on the Step 4 tasks by group, "
              "then wrong and missed warnings over all tasks.\n",
              "| setting | " + " | ".join(GROUP_NAMES[f] for f in STEP4) +
              " | all 35 tasks | wrong warnings | missed warnings | vs new: better / worse (p) |",
              "|---|" + "--:|" * (len(STEP4) + 4)]
        R["ablations"] = {}
        for m in ["pfti4"] + abl:
            a = df[df["mode"] == m]
            vs = paired(df, "pfti4", m) if m != "pfti4" else None
            R["ablations"][m] = dict(vs_pfti4=vs)
            L.append(f"| {NAMES[m]} | " + " | ".join(k_n(s4[(s4.family == f) & (s4['mode'] == m)].success)
                                                    for f in STEP4)
                     + f" | {k_n(a.success)} | {int(a.held_fp.sum())} | {int(a.missed.sum())} | "
                     + (f"{vs['better']} / {vs['worse']} ({vs['p']:.2f})" if vs else "–") + " |")
        L.append("")

    # ------------------------------------------------------- counters + agreement
    if "pfti4" in modes:
        a = df[df["mode"] == "pfti4"]
        L.append(f"New PFTI: {int(a.own_skipped.sum())} matches not shared because they were the "
                 f"agent's own mistake, {int(a.expired_skipped.sum())} skipped because the warning "
                 f"had expired, {int(a.retired.sum())} warnings ended by a teammate's success; "
                 f"'what worked' shown in {int(a.alt_shown.sum())} of {int(a.warnings_delivered.sum())} warnings.\n")
    if len(passes) >= 2:
        w = df.pivot_table(index=["model", "mode", "scenario"], columns="repeat", values="success").dropna()
        agree = float((w[passes[0]] == w[passes[1]]).mean()) if len(w) else float("nan")
        R["pass_agreement"] = agree
        L.append(f"Pass 1 and pass 2 gave the same outcome in {agree * 100:.0f}% of {len(w)} cells.\n")
    L += ["## Read with care\n",
          "- The 12 Step 4 tasks were built to test the four changes: 9 where a change should help "
          "and 3 counter-cases where it should hurt. The fair checks are the counter-cases and the "
          "no-loss checks on the 23 older tasks.",
          f"- The expiry time ({meta.get('expiry_steps', 20)} steps, from the longest Step 2/3 job) "
          "and the 30-step gap were chosen by us.",
          "- Temperature 0; the two passes measure run-to-run noise, not independent samples.",
          "- The ablation rows make several comparisons on the same runs: descriptive only.", ""]
    return "\n".join(L), R


def main(argv=None):
    argv = argv if argv is not None else sys.argv[1:]
    out = argv[0] if argv else "results/bench_results_step4"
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
