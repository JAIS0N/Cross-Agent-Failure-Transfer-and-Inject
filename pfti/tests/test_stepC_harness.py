"""Offline tests for the Step C harness options (temperature, seeds, time
limits, text-call policy). None of these change the frozen v2 design."""
import json

import pytest

from pfti.bench.core_matrix import RunTimeout, _call_seed, run_scenario
from pfti.bench.providers import FakeLLM
from pfti.bench.scenarios_llm import SCENARIO_SETS


def _task(name):
    return next(s for s in SCENARIO_SETS["step4all"] if s["name"] == name)


class _Recorder(FakeLLM):
    """FakeLLM that remembers every request's sampling arguments."""
    def __init__(self):
        super().__init__()
        self.calls = []
        inner = self.chat.completions.create

        def create(**kw):
            self.calls.append({k: kw.get(k) for k in ("temperature", "seed", "timeout")})
            return inner(**kw)
        self.chat.completions.create = create


def test_default_sampling_is_unchanged():
    c = _Recorder()
    run_scenario(_task("perm_denied"), "pfti4", c, "fake", use_fake=True)
    assert c.calls and all(x == {"temperature": 0.0, "seed": None, "timeout": None}
                           for x in c.calls)


def test_seeds_are_shared_across_settings_and_differ_across_seeds():
    def seeds(mode, seed):
        c = _Recorder()
        run_scenario(_task("perm_denied"), mode, c, "fake", use_fake=True,
                     sampling={"temperature": 0.7, "seed": seed})
        return [x["seed"] for x in c.calls]
    a, b = seeds("off", 1), seeds("pfti4", 1)
    assert a[0] == b[0]                     # same first draw in every setting
    assert seeds("off", 2)[0] != a[0]       # a different seed, a different draw
    assert all(0 <= s < 2 ** 31 for s in a)
    assert _call_seed(1, "t|m|A", 0) == _call_seed(1, "t|m|A", 0)


def test_temperature_and_call_timeout_are_passed():
    c = _Recorder()
    run_scenario(_task("perm_denied"), "off", c, "fake", use_fake=True,
                 sampling={"temperature": 0.7, "seed": 3, "call_timeout": 90})
    assert all(x["temperature"] == 0.7 and x["timeout"] == 90 for x in c.calls)


def test_run_timeout_stops_a_run():
    with pytest.raises(RunTimeout):
        run_scenario(_task("perm_denied"), "off", FakeLLM(), "fake", use_fake=True,
                     run_timeout=-1)


def test_runner_seeds_option(tmp_path):
    from pfti.bench import run_step23
    args = ["--fake", "--models", "fake", "--modes", "off,pfti4", "--scenarios", "step4",
            "--seeds", "11,12,13", "--temperature", "0.7", "--run-timeout", "600",
            "--parse-text-calls", "--out", str(tmp_path)]
    assert run_step23.main(args) == 0
    rows = [json.loads(l) for l in (tmp_path / "results.jsonl").read_text().splitlines()]
    assert len(rows) == 3 * 2 * 13
    assert sorted({r["seed"] for r in rows}) == [11, 12, 13]
    meta = json.loads((tmp_path / "meta.json").read_text())
    assert meta["temperature"] == 0.7 and meta["seeds"] == [11, 12, 13]
    assert meta["parse_text_calls"] is True and meta["run_timeout"] == 600


def test_only_obstacle_filter(tmp_path):
    import json as _j
    from pfti.bench import run_step23
    tasks = [{"name": "Cdev_a", "stratum": {"obstacle": "none"}},
             {"name": "Cdev_b", "stratum": {"obstacle": "full_volume"}}]
    f = tmp_path / "t.json"
    f.write_text(_j.dumps(tasks))
    import pytest as _p
    with _p.raises(SystemExit):
        run_step23.main(["--tasks-file", str(f), "--only-obstacle", "nothing", "--fake",
                         "--models", "fake", "--modes", "off", "--out", str(tmp_path / "o")])
