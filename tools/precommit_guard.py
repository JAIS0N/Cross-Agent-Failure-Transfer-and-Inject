"""Pre-commit guard: refuses a commit that would add a secret or a private file.

Installed as .git/hooks/pre-commit by `python tools/install_hooks.py`.
Checks every staged file:
  * paths that must never be committed: .env files (except .env.example), paper/
  * contents that look like secrets: API keys (OpenAI, Anthropic, GitHub, AWS), private keys
Run by hand: python tools/precommit_guard.py   (exit code 1 = something blocked)
"""
from __future__ import annotations

import re
import subprocess
import sys

BLOCKED_PATHS = [
    (re.compile(r"(^|/)\.env(\..+)?$"), "an .env file (secrets)"),
    (re.compile(r"^paper/"), "the paper (private until submission)"),
]
ALLOWED_PATHS = [re.compile(r"(^|/)\.env\.example$")]
SECRET_PATTERNS = [
    (re.compile(r"(?<![A-Za-z0-9])sk-(proj-|ant-)?[A-Za-z0-9_\-]{20,}"), "an OpenAI/Anthropic-style API key"),
    (re.compile(r"ghp_[A-Za-z0-9]{36}"), "a GitHub token"),
    (re.compile(r"github_pat_[A-Za-z0-9_]{40,}"), "a GitHub token"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "an AWS access key"),
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"), "a private key"),
]


def staged_files():
    out = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
                         capture_output=True, text=True, check=True).stdout
    return [l for l in out.splitlines() if l.strip()]


def staged_text(path):
    blob = subprocess.run(["git", "show", f":{path}"], capture_output=True).stdout
    if b"\0" in blob[:8000]:
        return None                      # binary
    return blob.decode("utf-8", errors="ignore")


def scan_text(text):
    return [why for rx, why in SECRET_PATTERNS if rx.search(text)]


def check(paths, read=staged_text):
    problems = []
    for p in paths:
        if any(rx.search(p) for rx in ALLOWED_PATHS):
            continue
        for rx, why in BLOCKED_PATHS:
            if rx.search(p):
                problems.append(f"{p}: {why}")
                break
        else:
            text = read(p)
            if text:
                problems += [f"{p}: contains {why}" for why in scan_text(text)]
    return problems


def main():
    problems = check(staged_files())
    if problems:
        print("Commit blocked by the PFTI secret guard:")
        for pr in problems:
            print("  -", pr)
        print("Unstage with:  git restore --staged <file>   (keys belong in .env only)")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
