"""Step 4 (Prof. Hailu, Oct 8 plan): cause-based matching, a simple
environment-vs-own-mistake classifier, and warning expiry.

Plain-language idea
-------------------
The current matcher (signature.py, level "mid") compares the *wording* of
two calls: tool name, argument names and a few state flags. Step 4 instead
asks *what broke*: the folder that is read-only, the service that is rate
limited, the table that is missing. Two calls match when they would touch
that same thing in a way the error applies to.

Everything here uses only what PFTI can see -- the call, its arguments and
the error class the tool reported. It never reads hidden world state; the
oracle (envs.tools.would_fail) is used only for scoring.

    resources(tool, args)          what a call touches
    classify(error_class)          "environment" | "own" | "unknown"
    cause_of(tool, args, cls)      what a failure says is broken
    applies(cause, tool, args)     would that broken thing affect this call?
"""
from __future__ import annotations

import posixpath
from dataclasses import dataclass

WRITE_TOOLS = ("write_file",)          # run_code counts as a write when it has a path

# Errors that describe the agent's own input, not the shared environment.
# A teammate with different input will not hit them, so they are not shared.
OWN_CLASSES = {"InvalidArgument"}
# Vague errors ("operation failed (code E17)") say nothing about the cause.
UNKNOWN_CLASSES = {"Error"}


# ----------------------------------------------------------- normalizing --

def norm_path(p) -> str:
    """'/data//x/', 'data/x', '/data/./x' -> '/data/x' (case is kept: paths
    are case-sensitive)."""
    s = str(p).strip()
    if not s.startswith("/"):
        s = "/" + s
    s = posixpath.normpath(s)
    return "/" if s in ("", ".") else s.replace("//", "/")


def norm_endpoint(e) -> str:
    """'/render/', 'render', ' /Render ' -> '/render'."""
    s = str(e).strip().lower()
    if not s.startswith("/"):
        s = "/" + s
    s = s.rstrip("/")
    return s or "/"


def norm_table(t) -> str:
    """'public.Accounts', '"accounts"', ' ACCOUNTS ' -> 'accounts'
    (SQL names are case-insensitive; 'public' is the default schema)."""
    s = str(t).strip().strip('"').strip("`").strip().lower()
    if s.startswith("public."):
        s = s[len("public."):]
    return s.strip('"').strip("`")


def parent_dir(path: str) -> str:
    return posixpath.dirname(norm_path(path)) or "/"


# --------------------------------------------------------- what a call does --

def is_write(tool, args) -> bool:
    return tool in WRITE_TOOLS or (tool == "run_code" and args.get("path") is not None)


def resources(tool: str, args: dict) -> set:
    """The shared things a call touches, as (kind, name) pairs."""
    out = set()
    try:
        if is_write(tool, args):
            out.add(("dir", parent_dir(args["path"])))
            out.add(("disk", "*"))
        elif tool == "list_dir" and "path" in args:
            out.add(("dir", norm_path(args["path"])))
        elif tool == "read_file" and "path" in args:
            out.add(("file", norm_path(args["path"])))
        elif tool == "call_api" and "endpoint" in args:
            out.add(("endpoint", norm_endpoint(args["endpoint"])))
        elif tool == "query_db" and "table" in args:
            out.add(("table", norm_table(args["table"])))
        elif tool == "run_code":
            out.add(("runtime", "code"))
    except Exception:          # malformed arguments: touches nothing we know
        pass
    return out


def write_size(args) -> int:
    return len(str(args.get("content", "")))


# ------------------------------------------------------------ classifier --

def classify(error_class: str) -> str:
    """Change 1. 'own' = the agent's own input was rejected (a teammate with
    different input will not hit it); 'unknown' = the error gives no cause;
    everything else is an obstacle in the shared environment."""
    if error_class in OWN_CLASSES:
        return "own"
    if error_class in UNKNOWN_CLASSES:
        return "unknown"
    return "environment"


# ----------------------------------------------------------------- causes --

@dataclass(frozen=True)
class Cause:
    error_class: str
    kind: str          # dir | file | endpoint | table | disk | runtime | call
    name: str
    min_size: int = 0  # disk: only writes at least this large are affected
    tool: str = ""     # for kind == "call" (fallback when nothing better is known)

    def readable(self) -> str:
        if self.kind == "disk":
            return f"writes of {self.min_size}+ characters (disk full)"
        if self.kind == "call":
            return f"{self.tool} on {self.name}"
        return f"{self.kind} {self.name}"


def cause_of(tool: str, args: dict, error_class: str) -> Cause | None:
    """What a failure says is broken. Uses the error class the tool
    reported (vague errors give 'Error', so the cause stays generic)."""
    res = resources(tool, args)
    if not res:
        return None
    if error_class == "QuotaExceeded" and is_write(tool, args):
        return Cause(error_class, "disk", "*", min_size=write_size(args))
    if error_class in ("PermissionDenied", "NotFound") and is_write(tool, args):
        return Cause(error_class, "dir", parent_dir(args["path"]))
    for kind in ("endpoint", "table", "file", "dir"):
        for k, name in res:
            if k == kind:
                return Cause(error_class, kind, name)
    if ("runtime", "code") in res:
        return Cause(error_class, "runtime", "code")
    return None


def applies(cause: Cause, tool: str, args: dict) -> bool:
    """Would the broken thing named by `cause` make this call fail too?"""
    res = resources(tool, args)
    if cause.kind == "disk":
        return is_write(tool, args) and write_size(args) >= cause.min_size
    if cause.kind == "dir":
        if (cause.kind, cause.name) not in res:
            return False
        # a read-only folder can still be listed; only writes are blocked
        if cause.error_class == "PermissionDenied":
            return is_write(tool, args)
        return True
    return (cause.kind, cause.name) in res


def what_broke(error_class: str, msg: str):
    """Scoring only (uses the TRUE error, never shown to PFTI): the
    environment's own message names what broke ('/data is read-only',
    'table accounts does not exist'), so two failures are the same failure
    when class and message match. 'parent dir X does not exist' and
    'dir X does not exist' are the same."""
    return error_class, str(msg).replace("parent dir ", "dir ")


def same_cause_success(cause: Cause, tool: str, args: dict) -> bool:
    """A call that just SUCCEEDED and touches the broken thing in the way
    the error applies to: evidence the problem is gone (change 2)."""
    if classify(cause.error_class) != "environment":
        # unknown cause: we can't tell; own mistake: another agent's
        # different input working says nothing about this input
        return False
    return applies(cause, tool, args)
