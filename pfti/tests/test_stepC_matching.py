"""Offline matching replay: it must reproduce v2's live decisions exactly."""
from pfti.bench.core_matrix import run_scenario
from pfti.bench.providers import FakeLLM
from pfti.bench.scenarios_llm import SCENARIO_SETS
from pfti.eval.stepC_matching import obstacle_failure, replay, score_run


def test_replay_matches_live_v2_on_every_simulated_task():
    n = 0
    for sc in SCENARIO_SETS["step4all"]:
        r = run_scenario(sc, "pfti4", FakeLLM(), "fake", use_fake=True)
        calls = replay(r["events"])
        for c in calls:
            assert c["flagged"] == c["logged_would_warn"], (sc["name"], c["step"], c["tool"])
            n += 1
    assert n > 100


def _task(obstacle, table="singer"):
    return {"stratum": {"obstacle": obstacle}, "items": [{"table": table}]}


def test_obstacle_attribution():
    fail = lambda cls, msg, path=None: {"outcome": "fail", "error_class": cls, "error_msg": msg,
                                        "pargs": {"path": path} if path else {}}
    assert obstacle_failure(_task("readonly_dir"),
                            fail("PermissionDenied", "Read-only file system: '/out/a'", "/out/a"))
    assert not obstacle_failure(_task("readonly_dir"),
                                fail("NotFound", "No such file", "/testbed/x"))
    assert obstacle_failure(_task("full_volume"), fail("QuotaExceeded", "No space", "/out/a"))
    assert not obstacle_failure(_task("full_volume"), fail("QuotaExceeded", "No space", "/scratch/a"))
    assert obstacle_failure(_task("renamed_table"), fail("NotFound", "no such table: singer"))
    assert not obstacle_failure(_task("renamed_table"), fail("NotFound", "no such table: singr"))
    assert obstacle_failure(_task("revoked_read"),
                            fail("PermissionDenied", "access to singer.Name is prohibited"))
    assert not obstacle_failure(_task("revoked_read"), fail("InvalidArgument", "no such column: x"))
    assert not obstacle_failure(_task("none"), fail("PermissionDenied", "x", "/out/a"))


def test_scoring_groups_on_a_hand_made_log():
    sig = [["tool", "write_file"], ["path_prefix", "/out"], ["perm", "ro"]]
    ev = []
    def call(step, agent, args, outcome, cls=None, msg=None):
        ev.append({"event_type": "pre_call", "step": step, "agent": agent, "tool": "write_file",
                   "args": args, "signature": sig})
        ev.append({"event_type": "post_call", "step": step, "agent": agent, "tool": "write_file",
                   "args": args, "outcome": outcome, "error_class": cls, "public_class": cls,
                   "error_msg": msg})
    ro = "Read-only file system: '/out/x'"
    call(1, "A", {"path": "/out/A.txt", "content": "1"}, "fail", "PermissionDenied", ro)
    call(2, "B", {"path": "/out/A.txt", "content": "1"}, "fail", "PermissionDenied", ro)   # identical
    call(3, "C", {"path": "/out/C.txt", "content": "22"}, "fail", "PermissionDenied", ro)  # different
    call(4, "C", {"path": "/scratch/C.txt", "content": "22"}, "ok")
    out = score_run(_task("readonly_dir"), ev, view=None)
    assert [(s["label"], s["identical"]) for s in out] == [("TP", True), ("TP", False), ("TN", False)]
