"""The `pfti` command and configs/experiments.toml stay consistent with the code."""
import importlib.util

import pytest

from pfti import cli
from pfti.paths import ROOT

CFG = cli.load_config()


def test_every_preset_points_at_real_modules_and_tests():
    for name, r in CFG["runs"].items():
        for t in r.get("tests", []):
            assert (ROOT / t).exists(), f"{name}: missing test file {t}"
        for step in r["steps"]:
            assert importlib.util.find_spec(step[0]), f"{name}: no module {step[0]}"


def test_presets_write_under_results():
    for name, r in CFG["runs"].items():
        for step in r["steps"]:
            if "--out" in step:
                assert step[step.index("--out") + 1].startswith("results/"), name


def test_stepc_config():
    c = CFG["stepc"]
    assert (ROOT / c["prespec"]).exists()
    assert (ROOT / c["dockerfile_dir"] / "Dockerfile").exists()
    for t in c["tests"]:
        assert (ROOT / t).exists()
    assert set(c["modes"]) == {"off", "pfti4", "inject"}
    for k in ("results_dev", "results_test"):
        assert c[k].startswith("results/")


def test_dry_run_prints_commands(capsys):
    assert cli.main(["run", "stepB", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "pfti.bench.run_step23" in out and "results/bench_results_stepB" in out


def test_list(capsys):
    assert cli.main(["list"]) == 0
    assert "stepB" in capsys.readouterr().out


def test_unknown_preset():
    assert cli.main(["run", "nope"]) == 2


def test_stepc_runner_args_match_the_prespec():
    c = CFG["stepc"]
    a = cli._runner_args(c, "data/stepc/tasks/test.json", c["local_models"], c["modes"],
                         c["seeds"], c["results_test"])
    assert a[a.index("--seeds") + 1] == "11,12,13"
    assert a[a.index("--temperature") + 1] == 0.7
    assert "--parse-text-calls" in a
    assert a[a.index("--run-timeout") + 1] == 900


def test_paid_needs_a_key(monkeypatch):
    monkeypatch.delenv("PFTI_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        cli._stepc_env(CFG["stepc"], paid=True)
