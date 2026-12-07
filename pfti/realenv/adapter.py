"""Step C adapter: real tool outcomes -> what PFTI v2 sees.

Built on the development set only, then frozen (tag `pfti-stepC-prespec`)
before any test run. It does two things, and nothing else:

1. Error classes. agentd.py reports what the operating system or SQLite
   said (errno, SQLite message, shell stderr). `to_class` turns that into
   one of v2's error classes, from the message text alone -- the same text
   the agent is shown. v2's own classifier then decides which classes are
   shared (InvalidArgument = the agent's own input; "Error" = cause unknown).

2. Which resource a call touches. v2 reads resources from the call's
   arguments (core/cause.py). A shell command that writes a file names the
   file inside the command text, so `pfti_view` adds the file it writes as
   the `path` argument PFTI sees (the tool itself still runs the original
   call). Nothing else is changed.

The rules are written as data tables below so they can be read and
reviewed at a glance.
"""
from __future__ import annotations

import posixpath
import re

# ---------------------------------------------------------------- classes --

ERRNO_CLASS = {
    "EACCES": "PermissionDenied", "EPERM": "PermissionDenied", "EROFS": "PermissionDenied",
    "ENOENT": "NotFound", "ENOTDIR": "NotFound", "ECONNREFUSED": "NotFound",
    "ENOSPC": "QuotaExceeded", "EDQUOT": "QuotaExceeded", "EFBIG": "QuotaExceeded",
    "EISDIR": "InvalidArgument", "EINVAL": "InvalidArgument",
    "ENAMETOOLONG": "InvalidArgument", "EEXIST": "InvalidArgument",
}

# SQLite messages, checked in order (lower-case substrings)
SQLITE_CLASS = [
    ("no such table", "NotFound"),
    ("is prohibited", "PermissionDenied"),          # authorizer denied a read
    ("not authorized", "PermissionDenied"),
    ("readonly database", "PermissionDenied"),
    ("database or disk is full", "QuotaExceeded"),
    ("database is locked", "Timeout"),
]
SQLITE_DEFAULT = "InvalidArgument"                  # syntax, no such column, ...

# Shell stderr, checked in order (substrings). The agent's own mistakes come
# before "No such file", because a mistyped option often also prints a path.
SHELL_CLASS = [
    ("Permission denied", "PermissionDenied"),
    ("Read-only file system", "PermissionDenied"),
    ("Operation not permitted", "PermissionDenied"),
    ("No space left on device", "QuotaExceeded"),
    ("Disk quota exceeded", "QuotaExceeded"),
    ("File too large", "QuotaExceeded"),
    ("command not found", "InvalidArgument"),
    ("syntax error", "InvalidArgument"),
    ("unexpected EOF", "InvalidArgument"),
    ("invalid option", "InvalidArgument"),
    ("unrecognized option", "InvalidArgument"),
    ("unknown predicate", "InvalidArgument"),
    ("missing operand", "InvalidArgument"),
    ("missing argument", "InvalidArgument"),
    ("invalid argument", "InvalidArgument"),
    ("Usage:", "InvalidArgument"),
    ("usage:", "InvalidArgument"),
    ("No such file or directory", "NotFound"),
    ("Not a directory", "NotFound"),
]
# a command that exited non-zero and printed something else on stderr: the
# command itself failed (its own input), not the shared workspace
SHELL_DEFAULT = "InvalidArgument"

_NOISE = re.compile(r"^bash: warning: setlocale.*$\n?", re.M)
MSG_CAP = 300
ROWS_SHOWN = 30


def clean(stderr: str) -> str:
    return _NOISE.sub("", stderr or "").strip()


def to_class(reply: dict):
    """agentd error reply -> (error_class, message shown to the agent)."""
    kind = reply.get("kind")
    msg = clean(reply.get("msg", ""))[:MSG_CAP]
    if kind == "oserror":
        return ERRNO_CLASS.get(reply.get("errno"), "Error"), msg
    if kind == "sqlite":
        low = msg.lower()
        for pat, cls in SQLITE_CLASS:
            if pat in low:
                return cls, msg
        return SQLITE_DEFAULT, msg
    if kind == "timeout":
        return "Timeout", msg
    if kind == "exit":
        err = clean(reply.get("stderr", ""))
        for pat, cls in SHELL_CLASS:
            if pat in err:
                return cls, err[:MSG_CAP]
        return SHELL_DEFAULT, (err or f"exit status {reply.get('exit')}")[:MSG_CAP]
    return "Error", msg or "tool failed"


def is_soft_exit(reply: dict) -> bool:
    """Non-zero exit with nothing on stderr (grep found nothing, diff found
    differences): the command worked; reported as output, not as an error."""
    return reply.get("kind") == "exit" and not clean(reply.get("stderr", ""))


def render_ok(tool: str, out) -> str:
    """What the agent sees after a successful call (after the 'OK: ')."""
    if tool == "run_code":
        text = out.get("stdout", "")
        err = clean(out.get("stderr", ""))
        if err:
            text += ("\n" if text else "") + "[stderr] " + err
        if out.get("exit"):
            text += f"\n(exit status {out['exit']})"
        return text if text.strip() else "(no output)"
    if tool == "query_db":
        rows = out.get("rows", [])
        if out.get("columns"):
            more = f" (first {ROWS_SHOWN} shown)" if len(rows) > ROWS_SHOWN else ""
            return f"columns {out['columns']}; {len(rows)} row(s){more}: {rows[:ROWS_SHOWN]}"
        return f"statement ran; {out.get('rowcount', 0)} row(s) changed"
    if tool == "list_dir":
        return str(out)
    return str(out)


# ----------------------------------------------------- what a call touches --

CWD = "/"
# `> f`, `>> f`, `&> f`, `1> f` (not `2>`, not `>&2`)
_REDIR = re.compile(r"(?:^|[^0-9&>])(?:1|&)?>>?\s*([^\s;|&<>()]+)")
_TEE = re.compile(r"\btee\s+(?:-a\s+)?([^\s;|&<>()-][^\s;|&<>()]*)")
_CPMV = re.compile(r"\b(?:cp|mv)\s+(?:-\w+\s+)*\S+\s+([^\s;|&<>()]+)\s*(?:$|[;|&])")


def _abs(p: str) -> str:
    p = p.strip("'\"")
    if not p.startswith("/"):
        p = posixpath.join(CWD, p)
    return posixpath.normpath(p)


def write_target(code: str):
    """The last file a shell command writes, if it names one."""
    code = str(code or "")
    found = []
    for rx in (_REDIR, _TEE, _CPMV):
        for m in rx.finditer(code):
            t = m.group(1)
            if t.startswith("&") or t.startswith("/dev/"):
                continue
            found.append((m.start(1), _abs(t)))
    return max(found)[1] if found else None


def pfti_view(tool: str, args: dict) -> dict:
    """The arguments PFTI reads (signature, cause, matching). The tool runs
    the original arguments."""
    if tool == "run_code" and isinstance(args, dict) and args.get("path") is None:
        t = write_target(args.get("code"))
        if t:
            return {**args, "path": t}
    return args
