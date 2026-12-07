"""Step 1 of Prof. Hailu's Oct 8 plan: refine the statistics of both experiments.

    python -m pfti.eval.step1_refine

Reads only saved results (no models needed):
  results/waw_repro_results/results.jsonl            real-log (Who&When) study
  results/bench_results_v2/core_matrix.json          test environment, 11 scenarios
  results/bench_results_v2_reasoning/core_matrix.json, results/bench_results_v2_llama_textcalls/core_matrix.json

Writes results/review_reanalysis/step1_refined_results.md and .json.

What it adds, per his list:
  1. Screening vs evaluation: kept as designed (screen, then fresh 6+6 samples);
     reports the screening rate next to the fresh rate so the size of the
     regression-to-the-mean correction is visible.
  2. Case-clustered mixed-effects logistic regression as the primary result
     (maximum likelihood, pfti/eval/glmm_aghq.py), plus the case-level counts.
  3. Confidence intervals for 57% -> 44% (cluster bootstrap over logs) and for
     72 -> 37 (cluster bootstrap over scenarios); shadow - off gap for every metric.
  4. Cost per avoided failure (extra tokens / failed calls prevented).
  5. The small-n results, listed so they can be marked preliminary.
"""
from __future__ import annotations

import json
import os
import sys

import numpy as np
import pandas as pd
from scipy.stats import binomtest, wilcoxon

from pfti.eval.glmm_aghq import NestedGLMM

B = 10000
RNG_SEED = 0
MODELS_ORDER = ["qwen2.5:3b", "qwen2.5:7b", "qwen2.5:14b", "llama3.1:8b"]


# ----------------------------------------------------------------- real logs
def load_waw(path="results/waw_repro_results"):
    rows = [json.loads(l) for l in open(os.path.join(path, "results.jsonl"), encoding="utf-8") if l.strip()]
    df = pd.DataFrame(rows)
    df["graded"] = df["status"] == "graded"
    df["y"] = (df["graded"] & df["same_error"].fillna(False).astype(bool)).astype(int)      # ITT repeat
    df["fail"] = (~df["graded"] | df["failed"].fillna(True).astype(bool)).astype(int)      # ITT any failure
    df["inj"] = (df["arm"] == "inject").astype(int)
    return df


def log_bootstrap(t, col="y", B=B, seed=RNG_SEED):
    """Cluster bootstrap over logs: CIs for the off rate, the inject rate and the difference."""
    rng = np.random.default_rng(seed)
    logs = t["log"].unique()
    g = t.groupby(["log", "inj"])[col].agg(["sum", "count"]).unstack("inj", fill_value=0)
    s0, n0 = g[("sum", 0)].reindex(logs).values, g[("count", 0)].reindex(logs).values
    s1, n1 = g[("sum", 1)].reindex(logs).values, g[("count", 1)].reindex(logs).values
    idx = rng.integers(0, len(logs), size=(B, len(logs)))
    r0 = s0[idx].sum(1) / n0[idx].sum(1)
    r1 = s1[idx].sum(1) / n1[idx].sum(1)
    pt0, pt1 = s0.sum() / n0.sum(), s1.sum() / n1.sum()
    q = lambda a: [float(v) for v in np.percentile(a, [2.5, 97.5])]
    return dict(off=float(pt0), off_ci=q(r0), inj=float(pt1), inj_ci=q(r1),
                diff=float(pt1 - pt0), diff_ci=q(r1 - r0), n_logs=int(len(logs)))


def waw_units(t, models):
    units = []
    for (m, c, lg), g in t.groupby(["model", "case_id", "log"]):
        o, i = g[g.inj == 0], g[g.inj == 1]
        x = [1.0] + [1.0 if m == mm else 0.0 for mm in models[1:]]
        units.append(dict(log=lg, case=c, x=x, k0=int(o.y.sum()), n0=len(o),
                          k1=int(i.y.sum()), n1=len(i)))
    return units, ["Intercept"] + ["model=" + mm for mm in models[1:]]


def analyze_waw(path="results/waw_repro_results"):
    df = load_waw(path)
    meta = json.load(open(os.path.join(path, "meta.json"), encoding="utf-8"))
    scr, t = df[df.phase == "screen"], df[df.phase == "test"].copy()
    R = {}

    # 1. screening vs fresh evaluation
    rows = []
    for m in MODELS_ORDER:
        s = scr[scr.model == m]
        per = s.groupby("case_id")["y"].sum()
        kept = set(per[per >= meta["min_repro"]].index)
        sk = s[s.case_id.isin(kept)]
        tf = t[(t.model == m) & (t.inj == 0)]
        rows.append(dict(model=m, screened=int(per.size), kept=len(kept),
                         screen_rate_all=float(s.y.mean()),
                         screen_rate_kept=float(sk.y.mean()) if len(sk) else np.nan,
                         fresh_off_rate=float(tf.y.mean()) if len(tf) else np.nan))
    sk_all = pd.concat([scr[(scr.model == r["model"])] for r in rows])
    R["screening"] = rows
    kept_pairs = set(t.groupby(["model", "case_id"]).groups.keys())
    sk = scr[[(m, c) in kept_pairs for m, c in zip(scr.model, scr.case_id)]]
    R["screening_pooled"] = dict(screen_rate_kept=float(sk.y.mean()),
                                 fresh_off_rate=float(t[t.inj == 0].y.mean()))

    # 2. headline rates with cluster-bootstrap CIs
    R["repeat_all"] = log_bootstrap(t, "y")
    R["fail_all"] = log_bootstrap(t, "fail")
    R["repeat_by_model"] = {m: log_bootstrap(t[t.model == m], "y") for m in MODELS_ORDER}
    ff = t.later_ec == "FileNotFoundError"
    R["repeat_missing_file"] = log_bootstrap(t[ff], "y")
    R["repeat_other_errors"] = log_bootstrap(t[~ff], "y")
    R["n_cases_missing_file"] = int(t[ff].case_id.nunique())
    R["n_cases_other"] = int(t[~ff].case_id.nunique())

    # 3. case-level counts
    def paired(level):
        g = t.groupby(level + ["inj"])["y"].mean().unstack("inj").dropna()
        d = g[1] - g[0]
        b, w, s = int((d < 0).sum()), int((d > 0).sum()), int((d == 0).sum())
        sp = float(binomtest(b, b + w, 0.5).pvalue) if b + w else 1.0
        try:
            wp = float(wilcoxon(g[1], g[0], zero_method="wilcox").pvalue)
        except ValueError:
            wp = 1.0
        return dict(units=int(len(g)), better=b, worse=w, tied=s, sign_p=sp, wilcoxon_p=wp,
                    mean_change=float(d.mean()))
    R["per_distinct_case"] = paired(["case_id"])
    R["per_model_case"] = paired(["model", "case_id"])

    # 3b. exact randomization test with the case (or log) as the unit:
    # under "the warning does nothing", swapping the off/inject labels of every
    # sample of a case leaves the data equally likely, which flips the sign of
    # that case's (inject repeats - off repeats). Enumerate all 2^n flips.
    def sign_flip(level):
        g = t.groupby([level, "inj"])["y"].sum().unstack("inj", fill_value=0)
        d = (g[1] - g[0]).values.astype(np.int64)
        n = len(d)
        obs = int(d.sum())
        cnt, tot = 0, 0
        chunk = 1 << 16
        for start in range(0, 1 << n, chunk):
            m = np.arange(start, min(start + chunk, 1 << n), dtype=np.int64)
            bits = ((m[:, None] >> np.arange(n)) & 1) * 2 - 1
            s = bits @ d
            cnt += int((np.abs(s) >= abs(obs)).sum())
            tot += len(m)
        return dict(units=n, observed=obs, p_two_sided=cnt / tot)
    R["flip_case"] = sign_flip("case_id")
    R["flip_log"] = sign_flip("log")

    # 4. mixed-effects logistic regression (maximum likelihood)
    units, xn = waw_units(t, MODELS_ORDER)
    fits = {}
    specs = {
        "M1": ("random intercepts for log and case", ("log", "case")),
        "M2": ("M1 + random intercept for model x case", ("log", "case", "unit")),
        "M3": ("M1 + warning effect allowed to vary by case (random slope, uncorrelated)", ("log", "case", "slope")),
        "M4": ("M1 + warning effect allowed to vary by case (random slope, correlated with the case intercept)", ("log", "case", "slope", "corr")),
    }
    for k, (lab, comps) in specs.items():
        s = NestedGLMM(units, xn, components=comps, q=20).summary()
        s["label"] = lab
        fits[k] = s
    R["glmm"] = fits
    # where the effect comes from: same model, missing-file cases vs the rest
    sub = {}
    for lab, mask in (("missing_file", t.later_ec == "FileNotFoundError"),
                      ("other", t.later_ec != "FileNotFoundError")):
        u2, xn2 = waw_units(t[mask], MODELS_ORDER)
        s = NestedGLMM(u2, xn2, components=("log", "case"), q=20).summary()
        sub[lab] = s
    R["glmm_subgroups"] = sub
    R["design"] = dict(samples=int(len(t)), units=int(t.groupby(["model", "case_id"]).ngroups),
                       cases=int(t.case_id.nunique()), logs=int(t.log.nunique()))
    return R


# ---------------------------------------------------------- test environment
METRICS = [
    ("success", "Tasks completed"),
    ("doomed_attempts", "Actions tried that were certain to fail"),
    ("peer_doomed_attempts", "Repeats of another agent's failure, tried"),
    ("peer_doomed_executed", "Repeats that actually ran"),
    ("failures", "Actions that ran and failed"),
    ("total_tokens", "Tokens"),
]


def bench_cells(path):
    j = json.load(open(path, encoding="utf-8"))
    rows = []
    for r in j:
        for sc, v in r["per_scenario"].items():
            rows.append(dict(model=r["model"], mode=r["mode"], scenario=sc,
                             success=int(v["success"]), **{k: v[k] for k, _ in METRICS if k != "success"}))
    return pd.DataFrame(rows)


BROKEN = ("retired_endpoint", "guess_dir")   # could not be solved in this run; fixed and re-run separately


def analyze_bench(path="results/bench_results_v2/core_matrix.json", exclude=BROKEN):
    c = bench_cells(path)
    c = c[~c.scenario.isin(exclude)]
    keys = [k for k, _ in METRICS]
    R = {}
    tot = c.groupby("mode")[keys].sum()
    R["totals"] = {m: {k: int(tot.loc[m, k]) for k in keys} for m in tot.index}
    per = c.groupby(["model", "mode"])[keys].sum()
    R["per_model"] = {m: {md: {k: int(per.loc[(m, md), k]) for k in keys}
                          for md in ("off", "shadow", "inject")} for m in MODELS_ORDER}

    # cluster bootstrap over scenarios (all 4 models move together)
    rng = np.random.default_rng(RNG_SEED)
    scen = sorted(c.scenario.unique())
    S = {md: c[c["mode"] == md].groupby("scenario")[keys].sum().reindex(scen) for md in ("off", "shadow", "inject")}
    idx = rng.integers(0, len(scen), size=(B, len(scen)))

    def boot(md_a, md_b, k):
        a, b = S[md_a][k].values, S[md_b][k].values
        A, Bb = a[idx].sum(1), b[idx].sum(1)
        return A, Bb

    q = lambda a: [float(v) for v in np.nanpercentile(a, [2.5, 97.5])]
    ci = {}
    for k in keys:
        for base in ("off", "shadow"):
            other = "inject" if base == "off" else "off"
            if base == "shadow":       # shadow - off gap
                A, Bb = boot("off", "shadow", k)
                ci[f"{k}:shadow-off"] = dict(diff=float(S["shadow"][k].sum() - S["off"][k].sum()),
                                             diff_ci=q(Bb - A))
            else:
                A, Bb = boot("off", "inject", k)
                with np.errstate(divide="ignore", invalid="ignore"):
                    ratio = Bb / A
                ci[f"{k}:inject-off"] = dict(diff=float(S["inject"][k].sum() - S["off"][k].sum()),
                                             diff_ci=q(Bb - A),
                                             ratio=float(S["inject"][k].sum() / S["off"][k].sum()),
                                             ratio_ci=q(ratio))
    # inject vs shadow for repeats that ran (noise-aware comparison)
    A, Bb = boot("shadow", "inject", "peer_doomed_executed")
    ci["peer_doomed_executed:inject-shadow"] = dict(
        diff=float(S["inject"]["peer_doomed_executed"].sum() - S["shadow"]["peer_doomed_executed"].sum()),
        diff_ci=q(Bb - A), ratio=float(S["inject"]["peer_doomed_executed"].sum() / S["shadow"]["peer_doomed_executed"].sum()),
        ratio_ci=q(Bb / A))
    R["ci"] = ci

    # cost per avoided failure
    def cost(base):
        dt = S["inject"]["total_tokens"].values - S[base]["total_tokens"].values
        out = {}
        for k in ("failures", "peer_doomed_executed"):
            dk = S[base][k].values - S["inject"][k].values        # failures avoided
            pt = dt.sum() / dk.sum()
            with np.errstate(divide="ignore", invalid="ignore"):
                bs = dt[idx].sum(1) / dk[idx].sum(1)
            bs = bs[np.isfinite(bs) & (dk[idx].sum(1) > 0)]
            out[k] = dict(extra_tokens=int(dt.sum()), avoided=int(dk.sum()),
                          tokens_per_avoided=float(pt), ci=q(bs),
                          share_boot_no_saving=float(1 - len(bs) / B))
        return out
    R["cost_vs_off"] = cost("off")
    R["cost_vs_shadow"] = cost("shadow")
    R["cost_per_model"] = {}
    for m in MODELS_ORDER:
        o, i = R["per_model"][m]["off"], R["per_model"][m]["inject"]
        dt = i["total_tokens"] - o["total_tokens"]
        d = {}
        for k in ("failures", "peer_doomed_executed"):
            av = o[k] - i[k]
            d[k] = dict(extra_tokens=dt, avoided=av, tokens_per_avoided=(dt / av) if av > 0 else None)
        R["cost_per_model"][m] = d
    R["n_scenarios"] = len(scen)
    rep = S["off"]["peer_doomed_executed"].sort_values(ascending=False)
    R["repeats_off_by_scenario"] = {k: int(v) for k, v in rep.items()}
    return R


def analyze_followups():
    out = {}
    for name, p in (("reasoning", "results/bench_results_v2_reasoning/core_matrix.json"),
                    ("llama_textcalls", "results/bench_results_v2_llama_textcalls/core_matrix.json")):
        if os.path.exists(p):
            c = bench_cells(p)
            tot = c.groupby("mode")[[k for k, _ in METRICS]].sum()
            out[name] = {m: {k: int(tot.loc[m, k]) for k, _ in METRICS} for m in tot.index}
    return out


# ------------------------------------------------------------------- report
def fp(p):
    return "< 0.001" if p < 0.001 else f"{p:.3f}"


def pct(v):
    return f"{v * 100:.0f}%"


def ci_pct(c):
    return f"[{c[0] * 100:.0f}%, {c[1] * 100:.0f}%]"


def ci_pts(c):
    return f"[{c[0] * 100:+.0f}, {c[1] * 100:+.0f}] pts"


def report(W, Bn, Bn11, F):
    L = ["# Step 1: refined statistics\n",
         "Generated by `python -m pfti.eval.step1_refine` from saved results only. "
         f"Bootstrap: {B} resamples, seed {RNG_SEED}.\n"]

    # ---- real logs
    d = W["design"]
    L += ["## A. Real failure logs (Who&When)\n",
          f"Design: {d['samples']} fresh samples, {d['units']} model × case pairs, "
          f"{d['cases']} distinct cases, {d['logs']} logs. Screening and evaluation use separate samples.\n",
          "### A1. Screening vs fresh evaluation (regression to the mean)\n",
          "| model | cases kept | repeat rate in screening (kept cases) | repeat rate in fresh off samples |",
          "|---|--:|--:|--:|"]
    for r in W["screening"]:
        L.append(f"| {r['model']} | {r['kept']} | {pct(r['screen_rate_kept'])} | {pct(r['fresh_off_rate'])} |")
    sp = W["screening_pooled"]
    L.append(f"| all | {d['units']} | {pct(sp['screen_rate_kept'])} | {pct(sp['fresh_off_rate'])} |\n")

    L += ["### A2. Mixed-effects logistic regression (maximum likelihood)\n",
          "Outcome: the new code repeats the historical error (no runnable code counts as no repeat). "
          "Fixed effects: warning, model. p from a likelihood-ratio test; 95% CI from the profile likelihood. "
          "**Primary: M4**, the most conservative fit (the warning's effect may differ by case, as in lme4's default "
          "`(1 + warning | case)`). M1 is the intercepts-only model as first specified. Model x case variance "
          "is estimated at 0 (M2), so it is left out of M3 and M4.\n",
          "| model | random effects | odds ratio, warning | 95% CI | p | random-effect SDs |",
          "|---|---|--:|--:|--:|---|"]
    for k, f in W["glmm"].items():
        sds = ", ".join(f"{c} {v:.2f}" for c, v in f["sd"].items())
        L.append(f"| {k} | {f['label']} | {f['OR']:.2f} | [{f['OR_lo']:.2f}, {f['OR_hi']:.2f}] | {fp(f['p'])} | {sds} |")
    L.append("")

    pc, pm = W["per_distinct_case"], W["per_model_case"]
    L += ["### A3. Case-level counts\n",
          "| unit | units | better with warning | worse | tied | sign test p | Wilcoxon p |",
          "|---|--:|--:|--:|--:|--:|--:|",
          f"| distinct case (models pooled) | {pc['units']} | {pc['better']} | {pc['worse']} | {pc['tied']} | {pc['sign_p']:.2f} | {pc['wilcoxon_p']:.2f} |",
          f"| model × case pair | {pm['units']} | {pm['better']} | {pm['worse']} | {pm['tied']} | {pm['sign_p']:.3f} | {pm['wilcoxon_p']:.3f} |\n",
          "Exact randomization test (swap the arm labels of a whole case or log; all 2^n swaps enumerated; "
          "uses the size of each case's change, not only its direction):\n",
          f"- case as the unit ({W['flip_case']['units']} cases): p = {W['flip_case']['p_two_sided']:.3f}",
          f"- log as the unit ({W['flip_log']['units']} logs): p = {W['flip_log']['p_two_sided']:.3f}\n"]
    sg = W["glmm_subgroups"]
    L += ["Where the effect comes from (model M1 fitted separately):\n",
          "| cases | odds ratio, warning | 95% CI | p |", "|---|--:|--:|--:|"]
    for lab, k in (("missing-file errors", "missing_file"), ("all other errors", "other")):
        s = sg[k]
        L.append(f"| {lab} ({s['n_cases']} cases) | {s['OR']:.2f} | [{s['OR_lo']:.2f}, {s['OR_hi']:.2f}] | {fp(s['p'])} |")
    L.append("")

    L += ["### A4. Rates with 95% confidence intervals (cluster bootstrap over logs)\n",
          "| outcome | without PFTI | with PFTI | difference |", "|---|--:|--:|--:|"]
    for lab, k in (("Same error again (all)", "repeat_all"), ("Failed for any reason (all)", "fail_all"),
                   ("Same error again, missing-file cases", "repeat_missing_file"),
                   ("Same error again, all other cases", "repeat_other_errors")):
        r = W[k]
        L.append(f"| {lab} | {pct(r['off'])} {ci_pct(r['off_ci'])} | {pct(r['inj'])} {ci_pct(r['inj_ci'])} | "
                 f"{r['diff'] * 100:+.0f} pts {ci_pts(r['diff_ci'])} |")
    for m, r in W["repeat_by_model"].items():
        L.append(f"| Same error again, {m} | {pct(r['off'])} {ci_pct(r['off_ci'])} | {pct(r['inj'])} {ci_pct(r['inj_ci'])} | "
                 f"{r['diff'] * 100:+.0f} pts {ci_pts(r['diff_ci'])} |")
    L.append(f"\nMissing-file subgroup: {W['n_cases_missing_file']} distinct cases; other: {W['n_cases_other']}.\n")

    # ---- test environment
    T, ci = Bn["totals"], Bn["ci"]
    T11 = Bn11["totals"]
    L += ["## B. Test environment (9 working tasks × 4 models, one run per cell)\n",
          "The two tasks that could not be solved in this run (retired_endpoint, guess_dir) are left out of "
          "every metric, as they already were for tasks completed (out of 36). They were fixed and re-run "
          "separately (B4). Earlier reports pooled all 11 tasks for the other metrics:\n",
          "| metric | 11 tasks: off → inject | 9 working tasks: off → inject |", "|---|--:|--:|"]
    for k, lab in METRICS:
        L.append(f"| {lab} | {T11['off'][k]:,} → {T11['inject'][k]:,} | {T['off'][k]:,} → {T['inject'][k]:,} |")
    L += ["",
          "### B1. Every metric, with the silent (shadow) gap as the noise level\n",
          f"CIs: cluster bootstrap over the {Bn['n_scenarios']} tasks.\n",
          "| metric | without (off) | silent (shadow) | with (inject) | shadow − off [95% CI] | inject − off [95% CI] |",
          "|---|--:|--:|--:|--:|--:|"]
    for k, lab in METRICS:
        a, b_ = ci[f"{k}:shadow-off"], ci[f"{k}:inject-off"]
        L.append(f"| {lab} | {T['off'][k]:,} | {T['shadow'][k]:,} | {T['inject'][k]:,} | "
                 f"{a['diff']:+,.0f} [{a['diff_ci'][0]:+,.0f}, {a['diff_ci'][1]:+,.0f}] | "
                 f"{b_['diff']:+,.0f} [{b_['diff_ci'][0]:+,.0f}, {b_['diff_ci'][1]:+,.0f}] |")
    r = ci["peer_doomed_executed:inject-off"]
    r2 = ci["peer_doomed_executed:inject-shadow"]
    L += ["", f"Repeats that ran, ratio with/without: {r['ratio']:.2f} [{r['ratio_ci'][0]:.2f}, {r['ratio_ci'][1]:.2f}]; "
              f"with/silent: {r2['ratio']:.2f} [{r2['ratio_ci'][0]:.2f}, {r2['ratio_ci'][1]:.2f}].\n",
          "Caution: one run per model × task, and the off-arm repeats come from few tasks: "
          + ", ".join(f"{k} {v}" for k, v in Bn["repeats_off_by_scenario"].items() if v)
          + f" (of {T['off']['peer_doomed_executed']}). With {Bn['n_scenarios']} clusters these intervals are rough.\n",
          f"Tasks completed did not improve ({T['off']['success']} → {T['inject']['success']}) while tokens rose "
          f"{(T['inject']['total_tokens'] / T['off']['total_tokens'] - 1) * 100:.0f}%: the cost below buys fewer failed "
          "actions, not more finished tasks.\n",
          "### B2. Silent − off gap per model\n",
          "| model | tasks | certain-to-fail tried | repeats tried | repeats ran | failed actions | tokens |",
          "|---|--:|--:|--:|--:|--:|--:|"]
    for m in MODELS_ORDER:
        o, s = Bn["per_model"][m]["off"], Bn["per_model"][m]["shadow"]
        cells = [f"{s[k] - o[k]:+,}" if k != "total_tokens" else f"{s[k] - o[k]:+,} ({(s[k] - o[k]) / o[k] * 100:+.1f}%)"
                 for k, _ in METRICS]
        L.append(f"| {m} | " + " | ".join(cells) + " |")
    L.append("")

    L += ["### B3. Cost per avoided failure\n",
          "| baseline | extra tokens | failed actions avoided | tokens per avoided failed action [95% CI] | repeats avoided | tokens per avoided repeat [95% CI] |",
          "|---|--:|--:|--:|--:|--:|"]
    for lab, k in (("without PFTI (off)", "cost_vs_off"), ("silent PFTI (shadow)", "cost_vs_shadow")):
        f_, p_ = Bn[k]["failures"], Bn[k]["peer_doomed_executed"]
        L.append(f"| {lab} | {f_['extra_tokens']:,} | {f_['avoided']} | {f_['tokens_per_avoided']:,.0f} "
                 f"[{f_['ci'][0]:,.0f}, {f_['ci'][1]:,.0f}] | {p_['avoided']} | {p_['tokens_per_avoided']:,.0f} "
                 f"[{p_['ci'][0]:,.0f}, {p_['ci'][1]:,.0f}] |")
    L += ["", "| model | extra tokens | failed actions avoided | tokens per avoided failed action | repeats avoided | tokens per avoided repeat |",
          "|---|--:|--:|--:|--:|--:|"]
    for m, d_ in Bn["cost_per_model"].items():
        f_, p_ = d_["failures"], d_["peer_doomed_executed"]
        fmt = lambda v: "no saving" if v is None else f"{v:,.0f}"
        L.append(f"| {m} | {f_['extra_tokens']:,} | {f_['avoided']} | {fmt(f_['tokens_per_avoided'])} | "
                 f"{p_['avoided']} | {fmt(p_['tokens_per_avoided'])} |")
    L.append("\nToken counts were not logged in the real-log study, so cost is reported for the test environment only.\n")

    # ---- follow-ups
    L += ["### B4. Silent − off gap in the two follow-up runs\n",
          "| run | metric | off | shadow | inject |", "|---|---|--:|--:|--:|"]
    for run, tot in F.items():
        for k, lab in METRICS:
            L.append(f"| {run} | {lab} | {tot['off'][k]:,} | {tot['shadow'][k]:,} | {tot['inject'][k]:,} |")
    L.append("")

    L += ["## C. Small-sample results to mark as preliminary\n",
          "| result | sample |", "|---|---|",
          "| Reasoning-error tasks (Table 4) | 2 tasks × 4 models, one run each |",
          "| Wrong-warning tasks | 3 tasks × 4 models; 9 wrong warnings, 1 task lost |",
          "| Llama in the real-log study | 5 cases |",
          "| Llama tool-call re-run | 1 model × 11 tasks, one run each |",
          f"| Real-log study overall | {d['cases']} distinct cases from {d['logs']} logs, all from the automatically generated half of Who&When |",
          "| Test environment overall | 9 working tasks × 4 models, one run each at temperature 0; repeats come from 4 tasks; noise estimated only from the silent run |",
          ""]
    return "\n".join(L)


def main(argv=None):
    W = analyze_waw()
    Bn = analyze_bench()
    Bn11 = analyze_bench(exclude=())
    F = analyze_followups()
    os.makedirs("results/review_reanalysis", exist_ok=True)
    md = report(W, Bn, Bn11, F)
    with open("results/review_reanalysis/step1_refined_results.md", "w", encoding="utf-8") as f:
        f.write(md)
    with open("results/review_reanalysis/step1_refined_results.json", "w", encoding="utf-8") as f:
        json.dump(dict(waw=W, bench=Bn, bench_all11=Bn11, followups=F), f, indent=1, default=float)
    print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
