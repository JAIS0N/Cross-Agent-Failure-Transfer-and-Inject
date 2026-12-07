"""Install the git pre-commit guard (tools/precommit_guard.py) in this clone.

    python tools/install_hooks.py

Run once per clone. Works on Windows (Git for Windows) and macOS/Linux.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = """#!/bin/sh
# pfti secret guard: blocks API keys, .env files and paper/ from commits
ROOT="$(git rev-parse --show-toplevel)"
for PY in "$ROOT/.venv/Scripts/python.exe" "$ROOT/.venv/bin/python" python3 python; do
  if command -v "$PY" >/dev/null 2>&1 || [ -x "$PY" ]; then
    exec "$PY" "$ROOT/tools/precommit_guard.py"
  fi
done
echo "pfti secret guard: no Python found, commit blocked" >&2
exit 1
"""


def main():
    hooks = ROOT / ".git" / "hooks"
    if not hooks.parent.exists():
        raise SystemExit("Run this inside the git repository.")
    hooks.mkdir(exist_ok=True)
    path = hooks / "pre-commit"
    path.write_text(HOOK, encoding="utf-8", newline="\n")
    path.chmod(0o755)
    print(f"Installed {path}")


if __name__ == "__main__":
    main()
