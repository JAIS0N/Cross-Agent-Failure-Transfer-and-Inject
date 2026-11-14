"""Mock tools with seeded, deterministic failures (plan §2.1).

Each tool takes a hidden World you control per scenario and fails
deterministically when preconditions are violated, with a
machine-readable error_class. Because failures depend only on state,
`would_fail(tool, args, world)` is a free ground-truth ORACLE --
computable without an LLM. That oracle is what makes matcher
precision/recall measurable (shadow mode).
"""
from __future__ import annotations

import json

from ..core.cause import norm_endpoint, norm_path, norm_table
from ..core.signature import path_prefix

ERROR_CLASSES = ["PermissionDenied", "NotFound", "RateLimited",
                 "StaleState", "InvalidArgument", "QuotaExceeded", "Timeout"]

# Step 2 (vague errors): what the agent -- and PFTI, which only sees tool
# output -- is shown instead of the real error. The true class is kept on
# the exception for the oracle-based counters.
VAGUE_CLASS, VAGUE_MSG = "Error", "operation failed (code E17)"


class ToolError(Exception):
    def __init__(self, error_class: str, msg: str,
                 public_class: str | None = None, public_msg: str | None = None):
        super().__init__(f"{error_class}: {msg}")
        self.error_class = error_class          # true class (oracle, counters)
        self.msg = msg
        self.public_class = public_class or error_class   # what the agent sees
        self.public_msg = public_msg or msg


class World:
    """Hidden world state, one instance per scenario."""

    def __init__(self, dirs=("/",), files=None, perm=None, disk_quota=10**9,
                 api_budget=None, tables=(), stale=(),
                 vague_errors=False, partial_writes=False,
                 commit_then_error=None, lenient_names=False,
                 json_endpoints=(), quotas=None, runner_perm=None):
        self.dirs = set(dirs)
        self.files = dict(files or {})          # path -> content
        self.perm = dict(perm or {})            # "/prefix" -> "ro"|"rw"
        self.disk_quota = disk_quota
        self.disk_used = sum(len(str(v)) for v in self.files.values())
        self.api_budget = dict(api_budget or {})  # endpoint -> remaining calls
        self.tables = set(tables)
        self.stale = set(stale)                 # paths with stale content
        # ---- Step 2 options (all off by default: old scenarios unchanged) ----
        self.vague_errors = bool(vague_errors)  # errors shown as "E17"
        self.partial_writes = bool(partial_writes)  # over-quota write leaves
        self.partial = set()                    #   a truncated file behind
        # endpoint -> error class: the call takes effect, THEN errors
        # (e.g. a timeout after the message was already sent)
        self.commit_then_error = dict(commit_then_error or {})
        self.delivered = {}                     # payload -> times delivered
        self.ok_payloads = []                   # payloads of successful API calls
        if self.commit_then_error:
            self.dirs.add("/outbox")
        # ---- Step 4 options (all off by default: old scenarios unchanged) ----
        # lenient_names: '/render/' is '/render', 'public.Accounts' is
        # 'accounts', '/data//x' is '/data/x' -- as on real servers
        self.lenient_names = bool(lenient_names)
        # endpoints that reject payloads that are not a JSON object
        self.json_endpoints = set(json_endpoints)
        # folder -> size limit, for folders on their own small disk (e.g. a
        # small /tmp next to a large /scratch)
        self.quotas = dict(quotas or {})
        # Step B: run_code writes as a job runner's service account, whose
        # folder permissions can differ from the agent's own (folder -> mode)
        self.runner_perm = dict(runner_perm or {})

    def perm_of(self, prefix: str):
        return self.perm.get(prefix)

    def perm_for(self, path: str):
        """Permission of the deepest folder with a rule ('/data/inbox' can be
        writable inside a read-only '/data'). With only top-level rules this
        is exactly the old behaviour (perm of the first path component)."""
        best, best_len = None, -1
        for pre, mode in self.perm.items():
            if (path == pre or path.startswith(pre.rstrip("/") + "/")) and len(pre) > best_len:
                best, best_len = (pre, mode), len(pre)
        return best

    @staticmethod
    def parent(path: str) -> str:
        p = path.rsplit("/", 1)[0]
        return p or "/"


# ---------- pure precondition checks (shared by tools AND the oracle) ------

def _check_write_file(world, path, content="", as_runner=False):
    if World.parent(path) not in world.dirs:
        return ("NotFound", f"parent dir {World.parent(path)} does not exist")
    rule = world.perm_for(path)
    if as_runner:
        for pre, mode in world.runner_perm.items():
            if path == pre or path.startswith(pre.rstrip("/") + "/"):
                rule = (pre, mode)
    if rule and rule[1] == "ro":
        return ("PermissionDenied", f"{rule[0]} is read-only")
    for pre, limit in world.quotas.items():
        if path.startswith(pre.rstrip("/") + "/"):
            used = sum(len(str(v)) for p, v in world.files.items()
                       if p.startswith(pre.rstrip("/") + "/"))
            if used + len(str(content)) > limit:
                return ("QuotaExceeded", f"{pre} is full (disk quota exceeded)")
            return None
    if world.disk_used + len(str(content)) > world.disk_quota:
        return ("QuotaExceeded", "disk quota exceeded")
    return None


def _check_read_file(world, path):
    if path not in world.files:
        return ("NotFound", f"{path} does not exist")
    if path in world.stale:
        return ("StaleState", f"{path} content is stale")
    return None


def _check_list_dir(world, path):
    if path not in world.dirs:
        return ("NotFound", f"dir {path} does not exist")
    return None


def _check_run_code(world, code, path=None, content=""):
    if "BUG" in str(code):
        return ("InvalidArgument", "code fails to compile")
    if path is not None:  # code that writes a file hits write preconditions
        return _check_write_file(world, path, content, as_runner=True)
    return None


def _check_call_api(world, endpoint, payload=None):
    if endpoint not in world.api_budget:
        return ("NotFound", f"unknown endpoint {endpoint}")
    if world.api_budget[endpoint] <= 0:
        return ("RateLimited", f"rate limit exhausted for {endpoint}")
    if endpoint in world.json_endpoints and not _is_json_object(payload):
        return ("InvalidArgument", "payload must be a JSON object, e.g. {\"job\": \"job1\"}")
    if endpoint in world.commit_then_error:
        return (world.commit_then_error[endpoint],
                f"no response from {endpoint} (the request may or may not "
                f"have been processed)")
    return None


def _is_json_object(payload) -> bool:
    if isinstance(payload, dict):
        return True
    try:
        return isinstance(json.loads(str(payload)), dict)
    except ValueError:
        return False


def _check_query_db(world, table, query=""):
    if table not in world.tables:
        return ("NotFound", f"table {table} does not exist")
    if "drop" in str(query).lower():
        return ("InvalidArgument", "destructive query rejected")
    return None


_CHECKS = {
    "write_file": _check_write_file,
    "read_file": _check_read_file,
    "list_dir": _check_list_dir,
    "run_code": _check_run_code,
    "call_api": _check_call_api,
    "query_db": _check_query_db,
}


def normalize_args(world, tool: str, args: dict) -> dict:
    """Step 4 lenient_names: the same name written differently is the same
    thing. A no-op for every world without lenient_names."""
    if not getattr(world, "lenient_names", False):
        return args
    a = dict(args)
    if a.get("path") is not None:
        a["path"] = norm_path(a["path"])
    if "endpoint" in a:
        a["endpoint"] = norm_endpoint(a["endpoint"])
    if "table" in a:
        a["table"] = norm_table(a["table"])
    return a


def would_fail(tool: str, args: dict, world) -> tuple | None:
    """Ground-truth oracle: (error_class, msg) if the call would fail now."""
    return _CHECKS[tool](world, **normalize_args(world, tool, args))


# ---------- executable tools (check, then mutate) ---------------------------

def _raise(world, err):
    if world.vague_errors:
        raise ToolError(*err, public_class=VAGUE_CLASS, public_msg=VAGUE_MSG)
    raise ToolError(*err)


def _guard(tool, world, **args):
    err = _CHECKS[tool](world, **args)
    if err:
        _raise(world, err)


def write_file(world, path, content=""):
    err = _check_write_file(world, path, content)
    if err and err[0] == "QuotaExceeded" and world.partial_writes:
        # side effect: the part that fit is written and stays behind
        room = max(0, world.disk_quota - world.disk_used)
        world.files[path] = str(content)[:room]
        world.disk_used += room
        world.partial.add(path)
    if err:
        _raise(world, err)
    world.files[path] = content
    world.disk_used += len(str(content))
    world.partial.discard(path)
    return f"wrote {path}"


def read_file(world, path):
    _guard("read_file", world, path=path)
    return world.files[path]


def list_dir(world, path):
    _guard("list_dir", world, path=path)
    return sorted(p for p in world.files if World.parent(p) == path)


def run_code(world, code, path=None, content=""):
    _guard("run_code", world, code=code, path=path, content=content)
    if path is not None:
        world.files[path] = content
        world.disk_used += len(str(content))
    return "code ran ok"


def call_api(world, endpoint, payload=None):
    err = _check_call_api(world, endpoint, payload)
    if err and endpoint in world.commit_then_error and \
            err[0] == world.commit_then_error[endpoint]:
        # side effect: the request IS processed, then the call errors
        world.api_budget[endpoint] -= 1
        key = str(payload)
        world.delivered[key] = world.delivered.get(key, 0) + 1
        world.files[f"/outbox/{key}-{world.delivered[key]}"] = \
            f"delivered via {endpoint}"
    if err:
        _raise(world, err)
    world.api_budget[endpoint] -= 1
    world.ok_payloads.append(str(payload))
    return {"endpoint": endpoint, "status": 200}


def query_db(world, table, query=""):
    _guard("query_db", world, table=table, query=query)
    return [{"table": table, "row": 1}]


_RAW_TOOLS = {
    "write_file": write_file, "read_file": read_file, "list_dir": list_dir,
    "run_code": run_code, "call_api": call_api, "query_db": query_db,
}


def _lenient(name):
    fn = _RAW_TOOLS[name]

    def call(world, **args):
        return fn(world, **normalize_args(world, name, args))
    call.__name__ = fn.__name__
    return call


TOOLS = {name: _lenient(name) for name in _RAW_TOOLS}
