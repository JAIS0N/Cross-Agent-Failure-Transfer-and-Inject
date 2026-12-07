"""Step C analysis, fixed before the test runs (PRESPEC_stepC.md, section 6).

    python -m pfti.eval.stepC_analyze RESULTS_DIR [RESULTS_DIR ...] [--out report.md]

Several result folders (e.g. local models and the paid model) are pooled.

Primary (unit = task):
  For each task and setting, the completion rate = mean of `success` over
  every model and seed. Per-task difference d_i = rate(v2) - rate(none).
  H1: exact sign-flip randomization test of sum(d_i) over the 48 tasks,
      two-sided. Exact: the d_i are integer multiples of 1/n (n runs per task
      and setting), so the null distribution of the sum is computed exactly
      by convolution, not sampled.
      Effect: mean d_i (in completion rate) with a 95% percentile bootstrap
      interval over tasks (10,000 resamples, seed 2026).
  H2: mean d_i on environment-obstacle tasks minus mean d_i on reasoning
      (no-obstacle) tasks; two-sided permutation test over the stratum labels
      (100,000 random relabellings, seed 2026; the exact count is too large).
Everything else is descriptive.

Exploratory side comparison (decided Dec 6, before any test run): corrected v2
(full-disk warning tracked per storage volume, setting pfti4_vol) on the
full-disk tasks only, next to frozen v2 and none on the same tasks. It is
labelled exploratory and can never replace the main result. On every other
task it is identical to v2 by design, so it is not run there.

Matching test: pfti.eval.stepC_matching (offline replay over no-PFTI runs).
Errored runs are excluded and listed; a setting with more than 5% excluded
is flagged.
"""
from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from fractions import Fraction
from pathlib import Path

SEED = 2026
SETTINGS = {"off": "none", "pfti4": "v2", "inject": "v1", "pfti4_vol": "v2 corrected"}


def load(dirs):
    rows, errors = [], []
    for d in dirs:
        for line in Path(d, "results.jsonl").read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            (errors if r.get("error") else rows).append(r)
    # a run that errored and later succeeded on restart counts once, as success/fail
    done = {(r["model"], r["mode"], r["scenario"], r.get("seed", r.get("repeat"))) for r in rows}
    errors = [e for e in errors
              if (e["model"], e["mode"], e["scenario"], e.get("seed", e.get("repeat"))) not in done]
    return rows, errors


def task_rates(rows, mode):
    acc = defaultdict(list)
    meta = {}
    for r in rows:
        if r["mode"] == mode:
            acc[r["scenario"]].append(1 if r["success"] else 0)
            meta[r["scenario"]] = r.get("stratum", {})
    return {t: (sum(v), len(v)) for t, v in acc.items()}, meta


def diffs(rows, a="pfti4", b="off"):
    ra, meta = task_rates(rows, a)
    rb, _ = task_rates(rows, b)
    tasks = sorted(set(ra) & set(rb))
    d = {t: Fraction(ra[t][0], ra[t][1]) - Fraction(rb[t][0], rb[t][1]) for t in tasks}
    return d, meta


def exact_signflip_p(values):
    """Two-sided exact sign-flip p-value for sum(values) (Fractions)."""
    if not values:
        return float("nan")
    den = 1
    for v in values:
        den = den * v.denominator // _gcd(den, v.denominator)
    ints = [abs(int(v * den)) for v in values]
    obs = abs(sum(int(v * den) for v in values))
    dist = {0: 1}                      # sum -> number of sign patterns
    for x in ints:
        nd = defaultdict(int)
        for s, c in dist.items():
            nd[s + x] += c
            nd[s - x] += c
        dist = nd
    total = 2 ** len(ints)
    extreme = sum(c for s, c in dist.items() if abs(s) >= obs)
    return extreme / total


def _gcd(a, b):
    while b:
        a, b = b, a % b
    return a


def bootstrap_ci(values, n=10_000, seed=SEED):
    rng = random.Random(seed)
    v = [float(x) for x in values]
    k = len(v)
    means = sorted(sum(rng.choice(v) for _ in range(k)) / k for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n) - 1]


def h2_permutation(d, meta, n=100_000, seed=SEED):
    tasks = sorted(d)
    lab = [meta[t].get("error_source") == "environment" for t in tasks]
    v = [float(d[t]) for t in tasks]
    def stat(labels):
        e = [x for x, l in zip(v, labels) if l]
        r = [x for x, l in zip(v, labels) if not l]
        return (sum(e) / len(e)) - (sum(r) / len(r)) if e and r else float("nan")
    obs = stat(lab)
    rng = random.Random(seed)
    lab2 = lab[:]
    hits = 0
    for _ in range(n):
        rng.shuffle(lab2)
        if abs(stat(lab2)) >= abs(obs) - 1e-12:
            hits += 1
    return obs, (hits + 1) / (n + 1)


def describe(rows, key):
    """Completion by setting within groups (descriptive)."""
    out = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for r in rows:
        g = key(r)
        c = out[g][SETTINGS.get(r["mode"], r["mode"])]
        c[0] += 1 if r["success"] else 0
        c[1] += 1
    return out


def counters(rows):
    out = defaultdict(lambda: defaultdict(int))
    for r in rows:
        s = SETTINGS.get(r["mode"], r["mode"])
        for k in ("held_tp", "held_fp", "missed", "peer_doomed_executed", "failures",
                  "total_tokens", "oracle_mismatch"):
            out[s][k] += r.get(k) or 0
        out[s]["runs"] += 1
    return out


def report(dirs):
    rows, errors = load(dirs)
    L = [f"# Step C results\n", f"Result folders: {', '.join(map(str, dirs))}  ",
         f"Runs: {len(rows)} completed, {len(errors)} excluded (errors).\n"]
    per_setting = defaultdict(int)
    for r in rows + errors:
        per_setting[r["mode"]] += 1
    for m, n in sorted(per_setting.items()):
        e = sum(1 for x in errors if x["mode"] == m)
        flag = "  **FLAG: more than 5% excluded**" if n and e / n > 0.05 else ""
        L.append(f"- {SETTINGS.get(m, m)}: {e} of {n} runs excluded{flag}")
    L.append("")

    d, meta = diffs(rows)
    vals = [d[t] for t in sorted(d)]
    if vals:
        mean = float(sum(vals)) / len(vals)
        lo, hi = bootstrap_ci(vals)
        p = exact_signflip_p(vals)
        L += ["## Primary analysis (unit = task)", "",
              f"**H1** v2 vs none over {len(vals)} tasks: mean difference in completion rate "
              f"{mean:+.3f} [95% CI {lo:+.3f}, {hi:+.3f}], exact sign-flip p = {p:.4f} "
              f"(two-sided).", ""]
        obs, p2 = h2_permutation(d, meta)
        ne = sum(1 for t in d if meta[t].get("error_source") == "environment")
        L += [f"**H2** effect on environment-obstacle tasks ({ne}) minus effect on "
              f"reasoning tasks ({len(d) - ne}): {obs:+.3f}, permutation p = {p2:.4f} "
              f"(two-sided, 100,000 relabellings).", ""]
    L += ["## Descriptive (not tested)", ""]
    for title, key in [("By error source and cost", lambda r: (r.get("stratum", {}).get("error_source"),
                                                              r.get("stratum", {}).get("cost"))),
                       ("By obstacle", lambda r: r.get("stratum", {}).get("obstacle")),
                       ("By model", lambda r: r["model"]),
                       ("By kind", lambda r: r.get("kind"))]:
        L += [f"### {title}", "", "| group | none | v2 | v1 |", "|---|---|---|---|"]
        for g, cells in sorted(describe(rows, key).items(), key=lambda x: str(x[0])):
            f = lambda s: f"{cells[s][0]}/{cells[s][1]}" if cells[s][1] else "-"
            L.append(f"| {g} | {f('none')} | {f('v2')} | {f('v1')} |")
        L.append("")
    L += ["### Warnings and cost", "",
          "| setting | runs | held, would have failed | held, would have worked | "
          "missed | repeated failures run | failures | tokens | shadow disagreements |",
          "|---|---|---|---|---|---|---|---|---|"]
    for s, c in sorted(counters(rows).items()):
        L.append(f"| {s} | {c['runs']} | {c['held_tp']} | {c['held_fp']} | {c['missed']} | "
                 f"{c['peer_doomed_executed']} | {c['failures']} | {c['total_tokens']:,} | "
                 f"{c['oracle_mismatch']} |")
    if errors:
        L += ["", "### Excluded runs", ""]
        L += [f"- {e['model']} {e['mode']} {e['scenario']} seed {e.get('seed')}: "
              f"{str(e.get('error'))[:120]}" for e in errors]
    return "\n".join(L) + "\n"


def side_report(rows, side_rows, obstacle="full_volume"):
    """Exploratory: corrected v2 vs frozen v2 vs none on the full-disk tasks."""
    side_tasks = {r["scenario"] for r in side_rows
                  if r.get("stratum", {}).get("obstacle") == obstacle}
    allr = [r for r in rows + side_rows if r["scenario"] in side_tasks]
    L = ["## Exploratory side comparison (not a test; cannot replace the main result)", "",
         "Corrected v2 tracks the full-disk warning per storage volume, so a successful write "
         "to another volume no longer ends it. Run on the full-disk tasks only; on all other "
         "tasks it is identical to v2 by design.", ""]
    if not side_tasks:
        return L + ["(no side runs found)", ""]
    rates = {m: task_rates(allr, m)[0] for m in ("off", "pfti4", "pfti4_vol")}
    L += ["| setting | completed runs | tasks |", "|---|---|---|"]
    for m in ("off", "pfti4", "pfti4_vol"):
        k = sum(v[0] for v in rates[m].values())
        n = sum(v[1] for v in rates[m].values())
        L.append(f"| {SETTINGS[m]} | {k}/{n} | {len(rates[m])} |")
    for a, b in (("pfti4_vol", "pfti4"), ("pfti4_vol", "off")):
        d, _ = diffs(allr, a, b)
        vals = [d[t] for t in sorted(d)]
        if vals:
            lo, hi = bootstrap_ci(vals)
            L.append(f"\n{SETTINGS[a]} minus {SETTINGS[b]} over {len(vals)} tasks: "
                     f"{float(sum(vals)) / len(vals):+.3f} [95% CI {lo:+.3f}, {hi:+.3f}] "
                     f"(descriptive)")
    c = counters(allr)
    L += ["", "| setting | held, would have failed | held, would have worked | missed |",
          "|---|---|---|---|"]
    for m in ("v2", "v2 corrected"):
        if m in c:
            L.append(f"| {m} | {c[m]['held_tp']} | {c[m]['held_fp']} | {c[m]['missed']} |")
    return L + [""]


def full_report(dirs, side_dirs=(), tasks_file=None):
    text = report(dirs)
    rows, _ = load(dirs)
    if side_dirs:
        side_rows, _ = load(side_dirs)
        text += "\n" + "\n".join(side_report(rows, side_rows))
    if tasks_file:
        from .stepC_matching import report as matching_report
        v2 = [r for r in rows if r["mode"] == "pfti4"]
        text += "\n" + matching_report(dirs, tasks_file, v2)
    return text


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("dirs", nargs="+")
    ap.add_argument("--side", nargs="*", default=[], help="side-comparison result folders")
    ap.add_argument("--tasks", default=None, help="test.json, for the matching test")
    ap.add_argument("--out", default=None)
    a = ap.parse_args(argv)
    text = full_report(a.dirs, a.side, a.tasks)
    if a.out:
        Path(a.out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
