"""One-time move from the old flat layout (Dec 2026) to the standard layout.

    python tools/migrate_layout.py            # do it
    python tools/migrate_layout.py --dry-run  # only show what would happen

Safe to run twice: anything already moved is skipped. Tracked files move with
`git mv` (history follows them); untracked ones are moved on disk. Nothing is
deleted from disk: replaced scripts and stray files go to archive/ (ignored
by git). Old .bat files that git tracks are removed from the repository (the
`pfti` command replaces them; they stay in git history).
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DRY = "--dry-run" in sys.argv

MOVES = [
    # documents
    ("PRESPEC_stepC.md", "docs/PRESPEC_stepC.md"),
    ("PRESPEC_stepC.pdf", "archive/PRESPEC_stepC_draft.pdf"),
    ("FROZEN.md", "docs/FROZEN.md"),
    ("REVIEW_NOTES.md", "docs/notes/REVIEW_NOTES.md"),
    ("PFTI_progress_report.md", "docs/notes/PFTI_progress_report.md"),
    ("whoandwhen_results_note.md", "docs/notes/whoandwhen_results_note.md"),
    ("PFTI_Steps2-3_Results.pptx", "docs/slides/PFTI_Steps2-3_Results.pptx"),
    ("e1_convergence.png", "docs/figures/e1_convergence.png"),
    ("e1_recall_precision.png", "docs/figures/e1_recall_precision.png"),
    ("routing_tradeoff.png", "docs/figures/routing_tradeoff.png"),
    ("pfti/e1_convergence.png", "docs/figures/prototype/e1_convergence.png"),
    ("pfti/e1_recall_precision.png", "docs/figures/prototype/e1_recall_precision.png"),
    ("pfti/routing_tradeoff.png", "docs/figures/prototype/routing_tradeoff.png"),
    ("pfti/README.md", "docs/prototype/README.md"),
    ("pfti/RUN_WITH_LLMS.md", "docs/prototype/RUN_WITH_LLMS.md"),
    # data
    ("whoandwhen_data", "data/whoandwhen"),
    ("stepc_tasks", "data/stepc/tasks"),
    ("stepc_data", "data/stepc/build"),
    ("stepc_src/intercode", "data/external/intercode"),
    # results
    ("bench_results", "results/bench_results"),
    ("bench_results_v2", "results/bench_results_v2"),
    ("bench_results_v2_reasoning", "results/bench_results_v2_reasoning"),
    ("bench_results_v2_llama_textcalls", "results/bench_results_v2_llama_textcalls"),
    ("bench_results_step23", "results/bench_results_step23"),
    ("bench_results_step4", "results/bench_results_step4"),
    ("bench_results_stepB", "results/bench_results_stepB"),
    ("bench_results_stepC_dev", "results/stepC_dev_r1"),
    ("bench_results_stepC_dev2", "results/stepC_dev_r2"),
    ("bench_results_stepC_dev3", "results/stepC_dev_r3"),
    ("bench_results_stepC_dev_paid", "results/stepC_dev_paid"),
    ("waw_results", "results/waw_results"),
    ("waw_repro_results", "results/waw_repro_results"),
    ("review_reanalysis", "results/review_reanalysis"),
    ("smoke_step23", "results/smoke_step23"),
    ("smoke_step4", "results/smoke_step4"),
]

# replaced by the `pfti` command; tracked ones leave the repository, every
# file is kept on disk in archive/old_scripts/
OLD_SCRIPTS = [
    "commit_steps1-4.bat", "run_exp1_v2.bat", "run_exp1_v2_followup.bat",
    "run_pfti_bench_repo.bat", "run_review_reanalysis.bat", "run_step23.bat",
    "run_step23_smoke.bat", "run_step4.bat", "run_step4_smoke.bat", "run_stepB.bat",
    "run_waw_repro.bat", "run_waw_repro_7b.bat", "run_whoandwhen_llm_repo.bat",
    "stepC_setup.bat", "stepC_dev.bat", "stepC_dev_paid.bat", "stepC_freeze.bat",
    "stepC_test.bat", "stepC_test_paid.bat", "push_github.bat", "tag_frozen.bat",
]
# logs and scratch files: out of the repository, kept in logs/legacy/ or archive/
TO_LOGS = ["stepB_log.txt", "step23_log.txt", "step23_smoke_log.txt", "step4_log.txt",
           "step4_smoke_log.txt", "bench_log_repo.txt", "bench_v2_log.txt",
           "bench_v2_followup_log.txt", "waw_log.txt", "waw_repro_log.txt"]
TO_ARCHIVE = ["zi34u3Av", "_commit_msg.txt", "git_commit_log.txt", "git_push_log.txt"]


def git(*args, check=True):
    if DRY:
        print("   git", " ".join(args))
        return ""
    p = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if check and p.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout


def tracked(rel):
    p = subprocess.run(["git", "ls-files", "--", rel], cwd=ROOT, capture_output=True, text=True)
    return bool(p.stdout.strip())


def move(src, dst, keep_in_git=True):
    s, d = ROOT / src, ROOT / dst
    if not s.exists():
        return
    if d.exists():
        print(f"  skip  {src}  ({dst} already exists)")
        return
    print(f"  move  {src}  ->  {dst}")
    if DRY:
        return
    d.parent.mkdir(parents=True, exist_ok=True)
    if tracked(src):
        if keep_in_git:
            git("mv", src, dst)
            return
        git("rm", "-r", "-q", "--cached", src)
    shutil.move(str(s), str(d))


def main():
    if not (ROOT / ".git").exists():
        raise SystemExit("Run this inside the git repository.")
    print("Moving to the standard layout" + (" (dry run)" if DRY else ""))
    for src, dst in MOVES:
        move(src, dst)
    for f in OLD_SCRIPTS:
        move(f, f"archive/old_scripts/{f}", keep_in_git=False)
    for f in TO_LOGS:
        move(f, f"logs/legacy/{f}", keep_in_git=False)
    for f in TO_ARCHIVE:
        move(f, f"archive/{f}", keep_in_git=False)
    # compiled Python files were committed by mistake
    out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout
    pyc = sorted({str(Path(l).parent) for l in out.splitlines() if "__pycache__" in l})
    for d in pyc:
        print(f"  untrack {d}")
        git("rm", "-r", "-q", "--cached", d)
    # GitHub settings (CI workflow, templates) arrive as tools/github/ and are
    # installed as .github/ here
    gh_src, gh_dst = ROOT / "tools" / "github", ROOT / ".github"
    if gh_src.exists() and not gh_dst.exists():
        print("  install tools/github  ->  .github")
        if not DRY:
            shutil.move(str(gh_src), str(gh_dst))
    old = ROOT / "stepc_src"
    if old.exists() and not any(old.iterdir()) and not DRY:
        old.rmdir()
    print("\nDone. Next:  pip install -e \".[all]\"   then   pfti doctor   then   pfti test")


if __name__ == "__main__":
    main()
