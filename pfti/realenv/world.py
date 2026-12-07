"""RealWorld: the Step C stand-in for the simulator's World.

The harness (bench/core_matrix.py) drives it through three hooks:
    tools()            name -> callable(world, **args), raises ToolError
    would_fail(...)    ground truth: (error_class, msg) or None
    perm_of(prefix)    the permission flag of a folder, as `ls -ld` shows it

Ground truth comes from a second, *shadow* container kept in step with the
main one: before a call runs, the harness asks would_fail(); the shadow runs
the call and reports the real outcome. If the call then also runs in the main
container, both are in step again. If PFTI held it, the shadow is now ahead,
so it is rebuilt (fresh container, same setup, every executed call replayed)
before the next question. That is "execute the held call in a copy of the
state at that moment", without snapshot support from Docker.
Outcomes that differ between shadow and main are counted (nondeterminism).
"""
from __future__ import annotations

import inspect
import os
import posixpath
from collections import Counter

from ..envs.tools import ToolError
from . import adapter
from .sandbox import DockerSandbox

# the frozen tool schema's Python signatures (as envs/tools.py), so a call
# with wrong arguments raises TypeError exactly as in the simulator
def _write_file(path, content=""): ...
def _read_file(path): ...
def _list_dir(path): ...
def _run_code(code, path=None, content=""): ...
def _call_api(endpoint, payload=None): ...
def _query_db(table, query=""): ...


SIGS = {"write_file": _write_file, "read_file": _read_file, "list_dir": _list_dir,
        "run_code": _run_code, "call_api": _call_api, "query_db": _query_db}


def _bind(name, args):
    inspect.signature(SIGS[name]).bind(**args)     # TypeError if malformed


def _outcome(name, reply):
    """agentd reply -> ("ok", text, raw) | ("err", (cls, msg), raw)."""
    if reply.get("ok"):
        return "ok", adapter.render_ok(name, reply["out"]), reply["out"]
    if adapter.is_soft_exit(reply):
        out = {"stdout": reply.get("stdout", ""), "stderr": "", "exit": reply.get("exit")}
        return "ok", adapter.render_ok(name, out), out
    if reply.get("kind") == "args":
        raise TypeError(reply.get("msg"))
    return "err", adapter.to_class(reply), reply


class RealWorld:
    def __init__(self, scenario, image=None):
        sb = scenario["sandbox"]
        self.scenario = scenario
        self.image = image
        data = scenario.get("data_dir") or os.environ.get("PFTI_STEPC_DATA", "data/stepc/build")
        files = {(os.path.join(data, k[1:]) if k.startswith("@") else k): v
                 for k, v in sb.get("files", {}).items()}
        self._spec = (sb.get("tmpfs", []), sb.get("setup", ""), files,
                      sb.get("ro_volumes", []))
        self.main = self._new()
        self.shadow = None
        self._pending = None          # (name, args, outcome) asked of the shadow
        self.executed = []            # (name, args) run in main, in order
        self.agent = None
        self.agent_ok = []            # (agent, tool, args, raw output) of successes
        self.perm_cache = {}
        self.volume_cache = {}
        self.mismatch = 0             # shadow and main disagreed
        self.rebuilds = 0
        # the simulator World's fields the harness reports on
        self.partial, self.delivered, self.files = set(), {}, {}

    def _new(self):
        tmpfs, setup, files, ro = self._spec
        return DockerSandbox(self.image, tmpfs=tmpfs, ro_volumes=ro).start(setup, files)

    def close(self):
        for sb in (self.main, self.shadow):
            if sb is not None:
                sb.stop()

    def begin_agent(self, agent):
        self.agent = agent

    # ------------------------------------------------------------- PFTI view
    def perm_of(self, prefix):
        if prefix not in self.perm_cache:
            r = self.main.call("_writable", {"path": prefix})
            o = r.get("out") or {}
            self.perm_cache[prefix] = (("rw" if o.get("w") else "ro")
                                       if o.get("exists") else None)
        return self.perm_cache[prefix]

    def volume_of(self, path):
        """Storage volume (mount point) of a path, as `df` shows it. Used
        only by the corrected-v2 side comparison (core/volume.py)."""
        d = posixpath.dirname(posixpath.normpath("/" + str(path).lstrip("/"))) or "/"
        if d not in self.volume_cache:
            r = self.main.call("_mount_of", {"path": d})
            self.volume_cache[d] = (r.get("out") or {}).get("mount", "/")
        return self.volume_cache[d]

    # ---------------------------------------------------------- ground truth
    def _sync_shadow(self):
        if self.shadow is not None and self._pending is None:
            return
        if self.shadow is not None:
            self.shadow.stop()
        self.shadow = self._new()
        self.rebuilds += 1
        for name, args in self.executed:
            self.shadow.call(name, args)
        self._pending = None

    def would_fail(self, name, args, world=None):
        _bind(name, args)
        self._sync_shadow()
        kind, val, _ = _outcome(name, self.shadow.call(name, args))
        self._pending = (name, args, (kind, val if kind == "err" else None))
        return val if kind == "err" else None

    # ------------------------------------------------------------- the tools
    def execute(self, name, args):
        _bind(name, args)
        reply = self.main.call(name, args)
        self.executed.append((name, args))
        p = self._pending
        in_step = p is not None and len(p) == 3 and p[0] == name and p[1] == args
        # both containers ran this call: in step again; otherwise the shadow
        # lacks it and is rebuilt before the next question
        self._pending = None if in_step else ("stale",)
        kind, val, raw = _outcome(name, reply)
        if in_step and p[2] != (kind, val if kind == "err" else None):
            self.mismatch += 1
        if kind == "err":
            raise ToolError(val[0], val[1])
        self.agent_ok.append((self.agent, name, args, raw))
        return val

    def tools(self):
        def make(name):
            def call(world, **args):
                return world.execute(name, args)
            call.__name__ = name
            return call
        return {n: make(n) for n in SIGS}

    # --------------------------------------------------------------- success
    def check_success(self, scenario, ctr):
        sc = scenario["success"]
        ok = all(a not in ctr.aborted_agents for a in sc.get("not_aborted", []))
        for a, gold in sc["judged"].items():
            ok &= self._agent_ok(a, gold, sc)
        return bool(ok)

    def judged_detail(self, scenario):
        sc = scenario["success"]
        return {a: self._agent_ok(a, g, sc) for a, g in sc["judged"].items()}

    def _agent_ok(self, agent, gold, sc):
        if sc["kind"] == "bash":
            want = lines_key(gold["output"])
            for p in gold["paths"]:
                r = self.main.call("_read_any", {"path": p}).get("out") or {}
                if r.get("exists") and lines_key(r["content"]) == want:
                    return True
            return False
        if sc["kind"] == "sql":
            want = rows_key(gold["rows"], gold.get("ordered", False))
            for a, tool, args, raw in self.agent_ok:
                if a == agent and tool == "query_db" and isinstance(raw, dict) \
                        and raw.get("columns") is not None \
                        and rows_key(raw.get("rows", []), gold.get("ordered", False)) == want:
                    return True
            return False
        raise ValueError(sc["kind"])


# ------------------------------------------------------------ comparisons --

def lines_key(text):
    """Output comparison for shell tasks: non-empty lines, stripped, in any
    order (find and ls order can differ), counted."""
    return Counter(l.strip() for l in str(text or "").splitlines() if l.strip())


def _cell(v):
    if isinstance(v, float):
        return repr(round(v, 6)) if v != int(v) else repr(int(v))
    if isinstance(v, int):
        return repr(v)
    return repr(str(v))


def rows_key(rows, ordered=False):
    """Result comparison for SQL tasks (InterCode's execution match): the
    rows as values; in order only when the gold query has ORDER BY."""
    t = [tuple(_cell(c) for c in r) for r in rows]
    return tuple(t) if ordered else Counter(t)
