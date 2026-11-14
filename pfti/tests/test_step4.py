"""Offline tests for Step 4 (no Ollama): cause-based matching, the
classifier, warning expiry, the new environment options and the 12 tasks."""
import json

from pfti.bench.core_matrix import (EXPIRY_STEPS, MODES, STEP4_MODES, VARIANTS,
                                    run_scenario)
from pfti.bench.providers import FakeLLM
from pfti.bench.scenarios_llm import GAP, SCENARIO_SETS, SCENARIOS_STEP4
from pfti.core.cause import (Cause, applies, cause_of, classify, norm_endpoint,
                             norm_path, norm_table, same_cause_success)
from pfti.envs.tools import TOOLS, ToolError, World, would_fail


def _task(name):
    return next(s for s in SCENARIOS_STEP4 if s["name"] == name)


def _run(name, mode, **kw):
    return run_scenario(_task(name), mode, FakeLLM(), "fake", use_fake=True, **kw)


# ---------------------------------------------------------------- setup --

def test_settings_and_tasks():
    assert MODES[:8] == ("off", "shadow", "inject", "inject_failonly", "inject_alt",
                         "notify", "hardblock", "separate_msg")
    assert set(STEP4_MODES) <= set(MODES)
    assert VARIANTS["pfti4"] == dict(content="alternative", strength="hold_once", channel="tool",
                                     match="cause", classify=True, expire=True)
    for m, off in (("pfti4_noclass", "classify"), ("pfti4_noexpire", "expire")):
        assert VARIANTS[m][off] is False and \
            {k: v for k, v in VARIANTS[m].items() if k != off} == \
            {k: v for k, v in VARIANTS["pfti4"].items() if k != off}
    assert VARIANTS["pfti4_nocause"]["match"] == "signature"
    fams = [s["family"] for s in SCENARIOS_STEP4]
    assert {f: fams.count(f) for f in set(fams)} == {
        "own_mistake": 3, "time_passes": 3, "reworded": 4, "lookalike": 3}
    assert len(SCENARIO_SETS["step4all"]) == 36
    assert GAP > EXPIRY_STEPS


def test_every_seed_fails_and_docs_are_named():
    for sc in SCENARIOS_STEP4:
        w = World(**sc["world"])
        first_fail = None
        for a in sc["agents"]:
            tool, args = a["script"]["primary"]
            if would_fail(tool, args, w):
                first_fail = a["id"]
                break
            TOOLS[tool](w, **args)
        assert first_fail is not None, sc["name"]
        for path in sc["world"].get("files", {}):
            assert any(path in a["task"] for a in sc["agents"]), (sc["name"], path)


# --------------------------------------------------------- normalizing --

def test_names_are_normalized():
    assert norm_path("data//x/") == "/data/x" and norm_path("/data/./x") == "/data/x"
    assert norm_path("/Data/x") == "/Data/x"                       # paths keep case
    assert norm_endpoint(" /Render/ ") == "/render" == norm_endpoint("render")
    assert norm_table('public."Accounts"') == "accounts" == norm_table(" ACCOUNTS ")


def test_lenient_world_only_when_asked():
    old = World(api_budget={"/render": 1})
    assert would_fail("call_api", {"endpoint": "/render/"}, old)[0] == "NotFound"
    new = World(api_budget={"/render": 1}, lenient_names=True)
    assert would_fail("call_api", {"endpoint": "/render/"}, new) is None
    TOOLS["call_api"](new, endpoint="render/")
    assert new.api_budget["/render"] == 0
    db = World(tables=["accounts"], lenient_names=True)
    assert would_fail("query_db", {"table": "public.ACCOUNTS"}, db) is None


def test_json_endpoints_nested_perms_and_folder_quotas():
    w = World(api_budget={"/events": 5}, json_endpoints=["/events"])
    assert would_fail("call_api", {"endpoint": "/events", "payload": "job1 done"}, w)[0] == "InvalidArgument"
    assert would_fail("call_api", {"endpoint": "/events", "payload": '{"job": "job1"}'}, w) is None
    w = World(dirs=["/", "/data", "/data/inbox"], perm={"/data": "ro", "/data/inbox": "rw"})
    assert would_fail("write_file", {"path": "/data/x", "content": "c"}, w)[0] == "PermissionDenied"
    assert would_fail("write_file", {"path": "/data/inbox/x", "content": "c"}, w) is None
    w = World(dirs=["/", "/tmp", "/scratch"], quotas={"/tmp": 40})
    assert would_fail("write_file", {"path": "/tmp/x", "content": "X" * 80}, w)[0] == "QuotaExceeded"
    assert would_fail("write_file", {"path": "/scratch/x", "content": "X" * 80}, w) is None


# ------------------------------------------------- classifier + causes --

def test_classifier():
    assert classify("InvalidArgument") == "own"
    assert classify("Error") == "unknown"                 # vague errors
    for c in ("PermissionDenied", "NotFound", "RateLimited", "QuotaExceeded", "Timeout"):
        assert classify(c) == "environment"


def test_cause_matching_rules():
    ro = cause_of("write_file", {"path": "/data/a.csv", "content": "c"}, "PermissionDenied")
    assert ro == Cause("PermissionDenied", "dir", "/data")
    assert applies(ro, "run_code", {"code": "x()", "path": "/data//b.csv", "content": "c"})
    assert not applies(ro, "list_dir", {"path": "/data"})          # listing still works
    assert not applies(ro, "read_file", {"path": "/data/a.csv"})
    assert not applies(ro, "write_file", {"path": "/data/inbox/b", "content": "c"})
    full = cause_of("write_file", {"path": "/tmp/d", "content": "X" * 80}, "QuotaExceeded")
    assert applies(full, "write_file", {"path": "/tmp/e", "content": "X" * 90})
    assert not applies(full, "write_file", {"path": "/tmp/e", "content": "ok"})
    rl = cause_of("call_api", {"endpoint": "/render", "payload": "j"}, "RateLimited")
    assert applies(rl, "call_api", {"endpoint": "/render/"})
    assert not applies(rl, "call_api", {"endpoint": "/render-batch"})
    nf = cause_of("query_db", {"table": "accounts", "query": "q"}, "NotFound")
    assert applies(nf, "query_db", {"table": "public.Accounts"})
    gone = cause_of("write_file", {"path": "/exports/a", "content": "c"}, "NotFound")
    assert applies(gone, "list_dir", {"path": "/exports"})


def test_success_ends_only_real_obstacle_warnings():
    rl = cause_of("call_api", {"endpoint": "/render"}, "RateLimited")
    assert same_cause_success(rl, "call_api", {"endpoint": "/render", "payload": "x"})
    own = cause_of("call_api", {"endpoint": "/events", "payload": "bad"}, "InvalidArgument")
    assert not same_cause_success(own, "call_api", {"endpoint": "/events", "payload": "{}"})
    vague = cause_of("write_file", {"path": "/data/a", "content": "c"}, "Error")
    assert not same_cause_success(vague, "write_file", {"path": "/data/b", "content": "c"})


# --------------------------------------------------- behaviour, fake model --

def test_each_change_shows_its_effect_with_the_fake():
    """Fake agents heed every warning, so each change shows up on exactly the
    tasks built for it -- including the three counter-cases."""
    ok = lambda name, mode: _run(name, mode)["success"]
    for name in ("own_code", "own_query"):                       # classifier
        assert ok(name, "pfti4") and not ok(name, "pfti4_noclass") and not ok(name, "inject")
    for name in ("fixed_table", "fixed_ratelimit"):              # expiry
        assert ok(name, "pfti4") and not ok(name, "pfti4_noexpire") and not ok(name, "inject")
    for name in ("reword_tool", "reword_table"):                 # cause matching
        assert ok(name, "pfti4") and not ok(name, "pfti4_nocause") and not ok(name, "inject")
    for name in ("lookalike_subfolder", "lookalike_size"):
        assert ok(name, "pfti4") and not ok(name, "pfti4_nocause") and not ok(name, "inject")
    # counter-cases: the new design is expected to do worse here
    assert ok("shared_schema", "inject") and ok("shared_schema", "pfti4_noclass") \
        and not ok("shared_schema", "pfti4")
    assert ok("still_broken", "inject") and ok("still_broken", "pfti4_noexpire") \
        and not ok("still_broken", "pfti4")
    assert ok("lookalike_disk", "inject") and ok("lookalike_disk", "pfti4_nocause") \
        and not ok("lookalike_disk", "pfti4")


def test_gap_moves_the_clock_and_expired_warnings_are_skipped():
    r = _run("fixed_table", "pfti4")
    assert r["steps"] >= GAP and r["expired_skipped"] >= 1 and r["warnings_delivered"] == 0
    r = _run("fixed_table", "pfti4_noexpire")
    assert r["warnings_delivered"] >= 1 and r["held_fp"] >= 1


def test_own_mistakes_are_not_shared_but_still_recorded():
    r = _run("own_query", "pfti4")
    # only the seed fails (the fake retries its own failure once)
    assert r["own_skipped"] >= 1 and r["warnings_delivered"] == 0 and r["failures"] == 2
    assert r["success"]


def test_cause_warning_names_what_broke():
    r = _run("reword_tool", "pfti4", keep_transcripts=True)
    tool = [m["content"] for m in r["transcripts"]["Coder"] if m["role"] == "tool"][0]
    assert "PEER FAILURE WARNING" in tool and "(dir /data)" in tool


def test_visible_permission_change_is_respected():
    sc = next(s for s in SCENARIO_SETS["step23"] if s["name"] == "stale_perm_control")
    r = run_scenario(sc, "pfti4", FakeLLM(), "fake", use_fake=True)
    assert r["success"] and r["warnings_delivered"] == 0


def test_old_settings_ignore_the_new_options():
    """The new counters exist but stay at zero for the old settings."""
    for sc in SCENARIO_SETS["step23"][:6]:
        r = run_scenario(sc, "inject", FakeLLM(), "fake", use_fake=True)
        assert r["own_skipped"] == r["expired_skipped"] == r["retired"] == 0


# ------------------------------------------------------- matching test --

def test_offline_matching_test():
    from pfti.eval.step4_matching import analyze
    rows, res = analyze()
    o = res["overall"]
    assert res["n_pairs"] > 150
    assert o["cause+class"]["fp"] < o["current"]["fp"]
    assert o["cause"]["tp"] > o["current"]["tp"]
    assert all(isinstance(r["should_warn"], bool) for r in rows)


# ------------------------------------------------------- runner + analysis --

def test_runner_and_analysis(tmp_path):
    from pfti.bench import run_step23
    from pfti.eval import step4_analyze
    args = ["--fake", "--repeats", "2", "--models", "fake", "--modes", ",".join(STEP4_MODES),
            "--scenarios", "step4all", "--out", str(tmp_path)]
    assert run_step23.main(args) == 0
    rows = [json.loads(l) for l in (tmp_path / "results.jsonl").read_text().splitlines()]
    assert len(rows) == 2 * 6 * 36 and all("missed" in r for r in rows)
    md, R = step4_analyze.analyze(str(tmp_path))
    assert "Primary test" in md and "No-loss checks" in md and R["errors"] == 0
    json.dumps(R, default=float)


# ------------------------------------------------------------- Step B --

def test_stepB_frozen_parameters():
    """B2 + B4: the expiry parameters come from the protocol and are frozen."""
    from pfti.bench import core_matrix as cm
    assert cm.MAX_TURNS == 8
    assert (cm.EXPIRY_BASE, cm.EXPIRY_FACTOR, cm.EXPIRY_CAP) == (16, 2, 128)
    assert cm.VARIANTS["pfti4_noalt"] == dict(content="reason", strength="hold_once",
                                              channel="tool", match="cause",
                                              classify=True, expire=True)
    assert cm.STEPB_AFFECTED == ("pfti4", "pfti4_noclass", "pfti4_nocause", "pfti4_noalt")


def test_failure_after_expiry_reactivates_and_doubles_lifetime():
    """B1: still_broken -- the warning expires in the gap; the next failure
    is evidence the problem never went away: the old warning comes back at
    once with twice the lifetime, so the agent after it is warned."""
    r = _run("still_broken", "pfti4", keep_transcripts=True)
    assert r["reactivated"] == 1 and r["warnings_delivered"] == 1
    planner = [m["content"] for m in r["transcripts"]["Planner"] if m["role"] == "tool"]
    assert "PEER FAILURE WARNING" in planner[0]


def test_lifetime_doubles_and_resets_on_success():
    from types import SimpleNamespace as NS
    from pfti.bench import core_matrix as cm
    from pfti.core.cause import Cause
    c = Cause("RateLimited", "endpoint", "/render")
    store = NS(records=[])
    ctr = NS(cause_life={}, reactivated=0)
    r1 = NS(cause=c, retired=False); store.records.append(r1)
    cm._evidence_expiry(r1, 1, store, ctr)
    assert r1.life == 16
    r2 = NS(cause=c, retired=False); store.records.append(r2)
    cm._evidence_expiry(r2, 1 + 17, store, ctr)          # came back after expiry
    assert r2.life == 32 and r1.life == 32 and r1.step == 18 and ctr.reactivated == 1
    for t in range(8):                                      # never above the cap
        rn = NS(cause=c, retired=False); store.records.append(rn)
        cm._evidence_expiry(rn, 1000 * (t + 2), store, ctr)
    assert rn.life == 128


def test_wording_counter_case_and_noalt():
    """A4: the job runner may write /data, so matching on what broke warns
    wrongly; the old matcher does not. B3: noalt shows no 'What worked'."""
    ok = lambda name, mode: _run(name, mode)["success"]
    assert ok("reword_counter", "inject") and ok("reword_counter", "pfti4_nocause")
    assert not ok("reword_counter", "pfti4")
    r = _run("reword_tool", "pfti4_noalt", keep_transcripts=True)
    tool = [m["content"] for a in r["transcripts"].values() for m in a if m["role"] == "tool"]
    assert any("PEER FAILURE WARNING" in t for t in tool)
    assert not any("What worked" in t for t in tool)
