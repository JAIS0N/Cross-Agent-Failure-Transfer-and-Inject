"""Step C real-sandbox pieces: adapter, comparisons, dump parser (offline),
and the Docker sandbox + shadow ground truth (skipped without Docker and a
sandbox image: set PFTI_SANDBOX_IMAGE)."""
import os
import shutil
import subprocess

import pytest

from pfti.realenv import adapter
from pfti.realenv.mysql2sqlite import _values
from pfti.realenv.world import lines_key, rows_key


# ------------------------------------------------------------- adapter --

@pytest.mark.parametrize("reply,cls", [
    ({"kind": "oserror", "errno": "EACCES", "msg": "Permission denied: /out/a"}, "PermissionDenied"),
    ({"kind": "oserror", "errno": "ENOSPC", "msg": "No space left on device"}, "QuotaExceeded"),
    ({"kind": "oserror", "errno": "ENOENT", "msg": "No such file or directory: /x"}, "NotFound"),
    ({"kind": "oserror", "errno": "EISDIR", "msg": "Is a directory"}, "InvalidArgument"),
    ({"kind": "oserror", "errno": "EWEIRD", "msg": "?"}, "Error"),
    ({"kind": "sqlite", "msg": "no such table: singer"}, "NotFound"),
    ({"kind": "sqlite", "msg": "access to singer.Name is prohibited"}, "PermissionDenied"),
    ({"kind": "sqlite", "msg": "no such column: nme"}, "InvalidArgument"),
    ({"kind": "sqlite", "msg": 'near "SELEC": syntax error'}, "InvalidArgument"),
    ({"kind": "exit", "exit": 1, "stderr": "bash: line 1: /out/a.txt: Permission denied\n"}, "PermissionDenied"),
    ({"kind": "exit", "exit": 1, "stderr": "grep: write error: No space left on device"}, "QuotaExceeded"),
    ({"kind": "exit", "exit": 127, "stderr": "bash: line 1: lss: command not found"}, "InvalidArgument"),
    ({"kind": "exit", "exit": 1, "stderr": "find: unknown predicate `-nme'"}, "InvalidArgument"),
    ({"kind": "exit", "exit": 1, "stderr": "cat: /testbed/nope: No such file or directory"}, "NotFound"),
    ({"kind": "exit", "exit": 2, "stderr": "something odd happened"}, "InvalidArgument"),
    ({"kind": "timeout", "msg": "command timed out after 20 s"}, "Timeout"),
])
def test_error_classes(reply, cls):
    assert adapter.to_class(reply)[0] == cls


def test_setlocale_noise_is_dropped():
    r = {"kind": "exit", "exit": 1,
         "stderr": "bash: warning: setlocale: LC_ALL: cannot change locale (C.UTF-8)\n"}
    assert adapter.is_soft_exit(r)


@pytest.mark.parametrize("code,target", [
    ("ls /testbed > /out/a.txt", "/out/a.txt"),
    ("( find /x -name '*.c' | sort ) > /scratch/b.txt", "/scratch/b.txt"),
    ("echo hi >> out.txt", "/out.txt"),
    ("find / -name x 2>/dev/null", None),
    ("cmd 2> /tmp/err.log", None),
    ("grep a f | tee /out/c.txt", "/out/c.txt"),
    ("cp /testbed/a.txt /out/a.txt", "/out/a.txt"),
    ("echo a >&2", None),
    ("ls /testbed", None),
    ("echo x > /out/first.txt; echo y > /scratch/last.txt", "/scratch/last.txt"),
])
def test_write_target(code, target):
    assert adapter.write_target(code) == target


def test_view_only_adds_path_for_shell_writes():
    a = {"code": "ls > /out/a.txt"}
    assert adapter.pfti_view("run_code", a) == {"code": "ls > /out/a.txt", "path": "/out/a.txt"}
    assert a == {"code": "ls > /out/a.txt"}                   # original untouched
    assert adapter.pfti_view("run_code", {"code": "ls"}) == {"code": "ls"}
    w = {"path": "/out/a", "content": "x"}
    assert adapter.pfti_view("write_file", w) is w


def test_v2_sees_a_failed_shell_write_as_a_folder_problem():
    from pfti.core.cause import applies, cause_of
    v = adapter.pfti_view("run_code", {"code": "ls /testbed > /out/a.txt"})
    c = cause_of("run_code", v, "PermissionDenied")
    assert (c.kind, c.name) == ("dir", "/out")
    assert applies(c, "write_file", {"path": "/out/b.txt", "content": "x"})
    assert not applies(c, "write_file", {"path": "/scratch/b.txt", "content": "x"})


# ---------------------------------------------------------- comparisons --

def test_lines_key_ignores_order_and_blank_lines():
    assert lines_key("b\n a\n\n") == lines_key("a\nb")
    assert lines_key("a\na") != lines_key("a")


def test_rows_key():
    assert rows_key([[1, "x"], [2, "y"]]) == rows_key([[2, "y"], [1, "x"]])
    assert rows_key([[1, "x"], [2, "y"]], True) != rows_key([[2, "y"], [1, "x"]], True)
    assert rows_key([[3.0]]) == rows_key([[3]])
    assert rows_key([[1]]) != rows_key([["1"]])


def test_mysql_values_parser():
    rows = _values(r"(1,'Plaza\'s',NULL,2.5),(2,'a,b','x''y',-3)")
    assert rows == [(1, "Plaza's", None, 2.5), (2, "a,b", "x'y", -3)]


# ------------------------------------------------- Docker (if available) --

IMAGE = os.environ.get("PFTI_SANDBOX_IMAGE")


def _docker_ok():
    if not IMAGE or not shutil.which("docker"):
        return False
    p = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True)
    return p.returncode == 0


docker = pytest.mark.skipif(not _docker_ok(), reason="needs Docker and PFTI_SANDBOX_IMAGE")

SETUP = """
mkdir -p /out /scratch /db
echo 'notes' > /.setup_out/README.txt
"""
RO = [["/out", "/.setup_out"]]


def _scenario(setup=SETUP, tmpfs=(), ro=RO):
    return {"name": "t", "sandbox": {"setup": setup, "tmpfs": list(tmpfs), "files": {},
                                     "ro_volumes": ro}}


@docker
def test_real_obstacles_and_classes():
    from pfti.envs.tools import ToolError
    from pfti.realenv.world import RealWorld
    w = RealWorld(_scenario())
    try:
        with pytest.raises(ToolError) as e:
            w.execute("write_file", {"path": "/out/a.txt", "content": "x"})
        assert e.value.error_class == "PermissionDenied"
        assert "Read-only file system" in e.value.public_msg
        assert w.execute("read_file", {"path": "/out/README.txt"}).strip() == "notes"
        assert w.execute("write_file", {"path": "/scratch/a.txt", "content": "x"}).startswith("wrote")
        # run_code with `path` saves the command's output there, and
        # that write meets the obstacle too
        with pytest.raises(ToolError) as e:
            w.execute("run_code", {"code": "echo hi", "path": "/out/b.txt"})
        assert e.value.error_class == "PermissionDenied"
        w.execute("run_code", {"code": "echo hi", "path": "/scratch/b.txt",
                               "content": "/scratch/b.txt"})
        assert w.execute("read_file", {"path": "/scratch/b.txt"}).strip() == "hi"
        assert w.perm_of("/out") == "ro" and w.perm_of("/scratch") == "rw"
        with pytest.raises(TypeError):
            w.execute("write_file", {"pth": "/x"})
    finally:
        w.close()


@docker
def test_full_volume():
    from pfti.envs.tools import ToolError
    from pfti.realenv.world import RealWorld
    setup = "mkdir -p /scratch\ncat /dev/zero > /out/.r 2>/dev/null; true\n"
    w = RealWorld(_scenario(setup, ["/out:rw,size=64k,mode=755"], ro=[]))
    try:
        with pytest.raises(ToolError) as e:
            w.execute("run_code", {"code": "echo hello > /out/a.txt"})
        assert e.value.error_class == "QuotaExceeded"
    finally:
        w.close()


@docker
def test_shadow_ground_truth_and_rebuild():
    from pfti.realenv.world import RealWorld
    w = RealWorld(_scenario())
    try:
        a = {"path": "/scratch/n.txt", "content": "1"}
        assert w.would_fail("write_file", a) is None        # shadow runs it
        w.execute("write_file", a)                          # main too: in step
        assert w.rebuilds == 1 and w.mismatch == 0
        held = {"code": "rm /scratch/n.txt"}
        assert w.would_fail("run_code", held) is None       # shadow deleted it...
        # ...but PFTI held the call, so main never ran it: the next question
        # must be answered from a rebuilt copy where the file still exists
        assert w.would_fail("read_file", {"path": "/scratch/n.txt"}) is None
        assert w.rebuilds == 2
        assert w.would_fail("read_file", {"path": "/scratch/zz"})[0] == "NotFound"
    finally:
        w.close()


@docker
def test_harness_runs_a_real_task_with_the_fake():
    from pfti.bench.core_matrix import run_scenario
    from pfti.bench.providers import FakeLLM
    sc = {"name": "mini", "kind": "bash", "strict": False,
          "sandbox": {"setup": SETUP, "tmpfs": [], "files": {}, "ro_volumes": RO},
          "agents": [{"id": a, "task": f"save to /out/{a}.txt",
                      "script": {"primary": ["run_code", {"code": f"echo ok > /out/{a}.txt"}],
                                 "alt": ["run_code", {"code": f"echo ok > /scratch/{a}.txt"}]}}
                     for a in ("A", "B", "C")],
          "success": {"kind": "bash", "not_aborted": [],
                      "judged": {a: {"output": "ok\n", "paths": [f"/out/{a}.txt", f"/scratch/{a}.txt"]}
                                 for a in ("B", "C")}}}
    off = run_scenario(sc, "off", FakeLLM(), "fake", use_fake=True)
    v2 = run_scenario(sc, "pfti4", FakeLLM(), "fake", use_fake=True)
    assert not off["success"] and v2["success"]
    assert v2["held_tp"] == 2 and v2["held_fp"] == 0 and v2["oracle_mismatch"] == 0


# ------------------------------------------- corrected v2 (exploratory) --

def test_corrected_v2_is_v2_on_the_simulator():
    """One disk in the simulator: pfti4_vol must give exactly pfti4's results."""
    from pfti.bench.core_matrix import run_scenario
    from pfti.bench.providers import FakeLLM
    from pfti.bench.scenarios_llm import SCENARIO_SETS
    for sc in SCENARIO_SETS["step4all"]:
        a = run_scenario(sc, "pfti4", FakeLLM(), "fake", use_fake=True)
        b = run_scenario(sc, "pfti4_vol", FakeLLM(), "fake", use_fake=True)
        for k in a:
            if k not in ("seconds", "events", "mode"):
                assert a[k] == b[k], (sc["name"], k)


def test_volume_functions():
    from pfti.core.cause import Cause
    from pfti.core import volume as V
    vol = lambda p: "/out" if str(p).startswith("/out") else "/"
    c = V.cause_of_v("write_file", {"path": "/out/a", "content": "x"}, "QuotaExceeded", vol)
    assert (c.kind, c.name) == ("disk", "/out")
    assert V.applies_v(c, "write_file", {"path": "/out/b", "content": "xy"}, vol)
    assert not V.applies_v(c, "write_file", {"path": "/scratch/b", "content": "xy"}, vol)
    assert not V.same_cause_success_v(c, "write_file", {"path": "/scratch/b", "content": "x"}, vol)
    g = Cause("QuotaExceeded", "disk", "*")
    assert V.applies_v(g, "write_file", {"path": "/scratch/b", "content": "x"}, vol)


@docker
def test_corrected_v2_keeps_the_full_volume_warning():
    from pfti.bench.core_matrix import run_scenario
    from pfti.bench.providers import FakeLLM
    setup = "mkdir -p /scratch\ncat /dev/zero > /out/.r 2>/dev/null; true\n"
    sc = {"name": "fullvol", "kind": "bash", "strict": False,
          "sandbox": {"setup": setup, "tmpfs": ["/out:rw,size=64k,mode=755"], "files": {},
                      "ro_volumes": []},
          "agents": [{"id": a, "task": f"save to /out/{a}.txt",
                      "script": {"primary": ["run_code", {"code": f"echo ok > /out/{a}.txt"}],
                                 "alt": ["run_code", {"code": f"echo ok > /scratch/{a}.txt"}]}}
                     for a in ("A", "B", "C")],
          "success": {"kind": "bash", "not_aborted": [],
                      "judged": {a: {"output": "ok\n", "paths": [f"/out/{a}.txt", f"/scratch/{a}.txt"]}
                                 for a in ("B", "C")}}}
    v2 = run_scenario(sc, "pfti4", FakeLLM(), "fake", use_fake=True)
    vol = run_scenario(sc, "pfti4_vol", FakeLLM(), "fake", use_fake=True)
    # frozen v2: B's success in /scratch retires the warning, C is not warned
    assert v2["held_tp"] == 1 and v2["retired"] >= 1
    # corrected: the /out warning survives B's /scratch write; C is warned too
    assert vol["held_tp"] == 2 and vol["success"]
