"""No secrets or private files in the repository (also runs in CI)."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import precommit_guard as G  # noqa: E402


def _tracked():
    p = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True)
    if p.returncode != 0:
        pytest.skip("not a git checkout")
    return [l for l in p.stdout.splitlines() if l]


def _read(path):
    b = (ROOT / path).read_bytes() if (ROOT / path).is_file() else b""
    return None if b"\0" in b[:8000] else b.decode("utf-8", errors="ignore")


def test_no_tracked_secrets_or_private_files():
    problems = [p for p in G.check(_tracked(), read=_read)
                if not p.startswith("paper/")]       # paper/ is checked below
    assert not problems, problems


def test_guard_catches_keys_env_and_paper():
    fake = "sk-proj-" + "A1b2C3d4" * 4
    assert G.scan_text(f"key = '{fake}'")
    assert G.check([".env"], read=lambda p: "")
    assert G.check(["paper/main.tex"], read=lambda p: "")
    assert not G.check([".env.example"], read=lambda p: "PFTI_API_KEY=")
    assert not G.check(["pfti/cli.py"], read=lambda p: "os.environ['PFTI_API_KEY']")


def test_dotenv_loader(tmp_path, monkeypatch):
    from pfti.cli import load_dotenv
    monkeypatch.delenv("PFTI_TEST_KEY", raising=False)
    monkeypatch.setenv("PFTI_TEST_KEEP", "outer")
    f = tmp_path / ".env"
    f.write_text("# comment\nPFTI_TEST_KEY='abc'\nPFTI_TEST_KEEP=inner\nexport X_EMPTY=\n")
    assert load_dotenv(f) == ["PFTI_TEST_KEY"]
    import os
    assert os.environ["PFTI_TEST_KEY"] == "abc" and os.environ["PFTI_TEST_KEEP"] == "outer"
    monkeypatch.delenv("PFTI_TEST_KEY")
