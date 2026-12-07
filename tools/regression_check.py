"""Regression check: simulated results must not change.

    python tools/regression_check.py                 # compare with the tag pfti-frozen-v1
    python tools/regression_check.py --ref <commit>  # compare with another commit

Runs every setting on every simulated task (step4all) with the scripted
model, once with the code at the reference (a temporary git worktree) and once
with the working copy, and compares every result field (except timings).
No models or network needed; takes a few minutes. Exit code 0 = identical.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SNAPSHOT = r"""
import json, sys
from pfti.bench.scenarios_llm import SCENARIO_SETS
from pfti.bench.core_matrix import run_scenario, MODES
from pfti.bench.providers import FakeLLM
out = {}
for sc in SCENARIO_SETS["step4all"]:
    for m in MODES:
        r = run_scenario(sc, m, FakeLLM(), "fake", use_fake=True, keep_transcripts=True)
        out[f"{sc['name']}|{m}"] = {k: v for k, v in r.items() if k not in ("seconds", "events")}
json.dump(out, open(sys.argv[1], "w"), default=str, sort_keys=True)
"""


def snapshot(code_dir: Path, out: Path):
    env = {**os.environ, "PYTHONPATH": str(code_dir)}
    subprocess.run([sys.executable, "-c", SNAPSHOT, str(out)], cwd=code_dir, env=env, check=True)
    return json.loads(out.read_text())


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", default="pfti-frozen-v1")
    a = ap.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        wt = tmp / "ref"
        subprocess.run(["git", "worktree", "add", "-q", "--detach", str(wt), a.ref],
                       cwd=ROOT, check=True)
        try:
            print(f"Running simulated tasks at {a.ref} ...", flush=True)
            ref = snapshot(wt, tmp / "ref.json")
            print("Running simulated tasks in the working copy ...", flush=True)
            now = snapshot(ROOT, tmp / "now.json")
        finally:
            subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=ROOT)
    diff = sorted(k for k in ref if ref[k] != now.get(k))
    print(f"{len(ref)} setting x task combinations compared; {len(diff)} differ.")
    for k in diff[:20]:
        print("  differs:", k)
    return 1 if diff else 0


if __name__ == "__main__":
    sys.exit(main())
