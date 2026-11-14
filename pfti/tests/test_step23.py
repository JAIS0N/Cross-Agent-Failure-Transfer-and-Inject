"""Offline tests for Steps 2 and 3 (no Ollama): new environment rules, new
tasks, warning variants, the resumable runner and the analysis."""
import json

from pfti.bench.core_matrix import (MODES, VARIANTS, render_warning,
                                    run_scenario)
from pfti.bench.providers import FakeLLM
from pfti.bench.scenarios_llm import SCENARIO_SETS, SCENARIOS_STEP2
from pfti.core.inject import render
from pfti.envs.tools import TOOLS, VAGUE_MSG, ToolError, World, would_fail


def _task(name):
    return next(s for s in SCENARIO_SETS["step23"] if s["name"] == name)


def _run(name, mode, **kw):
    return run_scenario(_task(name), mode, FakeLLM(), "fake", use_fake=True, **kw)


# ---------------------------------------------------------------- setup --

def test_settings_and_task_sets():
    assert MODES[:8] == ("off", "shadow", "inject", "inject_failonly", "inject_alt",
                         "notify", "hardblock", "separate_msg")
    assert VARIANTS["inject"] == dict(content="reason", strength="hold_once", channel="tool")
    assert len(SCENARIOS_STEP2) == 12
    fams = [s["family"] for s in SCENARIOS_STEP2]
    assert {f: fams.count(f) for f in set(fams)} == {
        "strict": 3, "budget": 3, "side_effect": 3, "vague": 3}
    assert len(SCENARIO_SETS["step23"]) == 23


def test_current_warning_text_is_unchanged():
    r = _run("perm_denied", "inject")
    assert r["warnings_delivered"] >= 1
    from pfti.core.store import FailureStore
    from pfti.core.signature import extract
    st = FailureStore()
    rec = st.add(extract("write_file", {"path": "/data/x", "content": "c"}, World()),
                 "write_file", "A", "PermissionDenied", "ro")
    assert render_warning(rec, "mid", "reason") == render(rec, "mid")
    assert "failed with" not in render_warning(rec, "mid", "failure")


def test_every_task_runs_in_every_setting():
    for sc in SCENARIO_SETS["step23"]:
        for mode in MODES:
            r = run_scenario(sc, mode, FakeLLM(), "fake", use_fake=True)
            assert r["actions"] + r["held"] >= 1, (sc["name"], mode)


# ------------------------------------------------------ environment rules --

def test_vague_errors_hide_the_cause_but_counters_keep_it():
    w = World(dirs=["/", "/data"], perm={"/data": "ro"}, vague_errors=True)
    try:
        TOOLS["write_file"](w, path="/data/a", content="x")
    except ToolError as e:
        assert e.public_msg == VAGUE_MSG and e.error_class == "PermissionDenied"
    r = _run("vague_perm", "off", keep_transcripts=True)
    tool_msgs = [m["content"] for m in r["transcripts"]["Coder"] if m["role"] == "tool"]
    assert any("E17" in t for t in tool_msgs)
    assert not any("read-only" in t for t in tool_msgs)
    assert r["peer_doomed_attempts"] >= 1          # oracle still sees the true class


def test_partial_write_leaves_a_half_file_and_cleanup_removes_it():
    w = World(dirs=["/", "/tmp"], disk_quota=10, partial_writes=True)
    try:
        TOOLS["write_file"](w, path="/tmp/big", content="X" * 30)
    except ToolError:
        pass
    assert w.files["/tmp/big"] == "X" * 10 and "/tmp/big" in w.partial
    assert would_fail("write_file", {"path": "/tmp/s", "content": "y"}, w)  # disk now full
    r = _run("partial_write", "off")
    assert r["partial_files_left"] >= 1 and not r["success"]


def test_commit_then_error_delivers_and_retry_duplicates():
    w = World(api_budget={"/notify": 5}, commit_then_error={"/notify": "Timeout"})
    for _ in range(2):
        try:
            TOOLS["call_api"](w, endpoint="/notify", payload="j")
        except ToolError as e:
            assert e.error_class == "Timeout"
    assert w.delivered["j"] == 2 and "/outbox/j-2" in w.files
    r = _run("dup_notify", "off")                 # the fake retries once
    assert r["duplicate_deliveries"] >= 1 and not r["success"]


def test_strict_mode_aborts_and_pfti_prevents_it():
    off, inj = _run("strict_perm", "off"), _run("strict_perm", "inject")
    assert off["aborted"] == 3 and not off["success"]
    assert inj["aborted"] == 1 and inj["success"]  # only the unwarned seed


def test_budget_stops_the_agent_and_held_calls_are_free():
    sc = dict(_task("budget_files"), action_budget=1)
    r = run_scenario(sc, "off", FakeLLM(), "fake", use_fake=True)
    assert r["budget_exhausted"] >= 1
    r = run_scenario(sc, "inject", FakeLLM(), "fake", use_fake=True)
    assert r["held"] >= 1 and r["actions"] <= 3     # 1 per agent at most


# --------------------------------------------------------- warning designs --

def test_alternative_is_quoted_once_someone_found_it():
    r = _run("strict_perm", "inject_alt", keep_transcripts=True)
    assert r["alt_shown"] >= 1
    planner = [m["content"] for m in r["transcripts"]["Planner"] if m["role"] == "tool"][0]
    assert "What worked: Coder then succeeded with write_file" in planner


def test_notify_shares_notes_and_holds_nothing():
    r = _run("perm_denied", "notify", keep_transcripts=True)
    assert r["notes_shared"] >= 1 and r["held"] == 0 and r["warnings_delivered"] == 0
    first_user = [m for m in r["transcripts"]["Coder"] if m["role"] == "user"][0]["content"]
    assert "Notes from teammates" in first_user


def test_hard_block_never_lets_the_call_through():
    sc = _task("prefix_collision")           # wrong warning: hard block cannot be overruled
    for mode in ("inject", "hardblock"):
        r = run_scenario(sc, mode, FakeLLM(), "fake", use_fake=True)
        assert r["held"] >= 1
    r = run_scenario(sc, "hardblock", FakeLLM(), "fake", use_fake=True, keep_transcripts=True)
    tool = [m["content"] for a in r["transcripts"].values() for m in a if m["role"] == "tool"]
    assert any("will not be" in t for t in tool)


def test_separate_message_channel():
    r = _run("perm_denied", "separate_msg", keep_transcripts=True)
    coder = r["transcripts"]["Coder"]
    assert not any(m["role"] == "system" for m in coder[1:])   # Ollama would hoist it
    i = next(i for i, m in enumerate(coder)
             if m["role"] == "tool" and m["content"].startswith("[This call was NOT executed. PFTI held"))
    assert coder[i + 1]["role"] == "user" and "PEER FAILURE WARNING" in coder[i + 1]["content"]


def test_failure_only_keeps_the_advice_and_alternative_needs_same_tool():
    r = _run("dup_notify", "inject_alt", keep_transcripts=True)
    tool = [m["content"] for a in r["transcripts"].values() for m in a if m["role"] == "tool"]
    assert not any("succeeded with list_dir" in t for t in tool)   # not a same-tool fix
    r = _run("perm_denied", "inject_failonly", keep_transcripts=True)
    tool = [m["content"] for a in r["transcripts"].values() for m in a if m["role"] == "tool"]
    assert any("Consider: (a)" in t and "failed with" not in t for t in tool)


def test_new_tasks_name_their_docs_and_docs_exist():
    for sc in SCENARIOS_STEP2:
        docs = [p for p in sc["world"].get("files", {})]
        if not docs:            # the two duplicate-send tasks need none
            continue
        for a in sc["agents"]:
            assert any(d in a["task"] for d in docs), (sc["name"], a["id"])


def test_partial_write_task_is_winnable():
    sc = _task("partial_write")
    w = World(**sc["world"])
    assert not would_fail("write_file", {"path": "/tmp/b_summary.txt", "content": "Xb"}, w)
    assert would_fail("write_file", {"path": "/tmp/b_full.txt", "content": "X" * 80}, w)


# ------------------------------------------------------- runner + analysis --

def test_runner_resumes_and_analysis_runs(tmp_path):
    from pfti.bench import run_step23
    from pfti.eval import step23_analyze
    args = ["--fake", "--repeats", "2", "--models", "fake", "--modes", "off,shadow,inject,notify",
            "--scenarios", "step2", "--out", str(tmp_path)]
    assert run_step23.main(args) == 0
    n = len((tmp_path / "results.jsonl").read_text().splitlines())
    assert n == 2 * 4 * 12
    assert run_step23.main(args) == 0          # nothing left to do
    assert len((tmp_path / "results.jsonl").read_text().splitlines()) == n
    md, R = step23_analyze.analyze(str(tmp_path))
    assert "Step 2" in md and "Noise" in md and R["errors"] == 0
    json.dumps(R, default=float)
