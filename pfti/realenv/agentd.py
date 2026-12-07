"""Runs INSIDE the sandbox container: executes one tool call for real.

    echo '{"tool": "write_file", "args": {...}}' | python3 /opt/pfti/agentd.py

Prints one JSON object:
    {"ok": true,  "out": <result>}
    {"ok": false, "kind": "oserror"|"sqlite"|"exit"|"timeout"|"args"|"tool",
     "errno": "EACCES"|..., "msg": "...", "stderr": "...", "exit": n}

No mapping to error classes happens here: that is the adapter's job
(adapter.py, outside the container). This file only reports what the
operating system and SQLite said. Standard library only.

Tool calls run as root inside the container, as in InterCode. Obstacles are
mechanisms that hold for root too (a read-only mount, a full tmpfs volume,
SQLite's authorizer). Commands for the harness itself (names starting with
"_") are never offered to the model.
"""
import errno as _errno
import json
import os
import sqlite3
import subprocess
import sys

DB = "/db/app.db"
ACL = "/db/.acl.json"          # root-owned, read-only: {"deny_read": ["table", ...]}
OUT_CAP = 4000                 # characters of command output returned
ROW_CAP = 30                   # rows of a default (no query) listing
CODE_TIMEOUT = 20              # seconds per shell command


def _oserr(e):
    return {"ok": False, "kind": "oserror",
            "errno": _errno.errorcode.get(e.errno, str(e.errno)),
            "msg": f"{e.strerror}: {e.filename}" if e.filename else str(e.strerror)}


def write_file(path, content=""):
    with open(path, "w", encoding="utf-8") as f:
        f.write(str(content))
    return f"wrote {len(str(content))} characters to {path}"


def read_file(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()[:OUT_CAP]


def list_dir(path):
    return sorted(os.listdir(path))


def run_code(code, path=None, content=""):
    # `path`/`content` are in the frozen tool schema (no descriptions). A call
    # with `path` also saves the command's output there, as models expect
    # (dev set: models often put the path itself in `content`, so `content`
    # is not used). Saving is a real write and can fail like any other.
    try:
        p = subprocess.run(["bash", "-c", str(code)], capture_output=True, text=True,
                           timeout=CODE_TIMEOUT, cwd="/",
                           env={"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "HOME": "/root",
                                "LANG": "C"})
    except subprocess.TimeoutExpired:
        return {"__error__": {"ok": False, "kind": "timeout",
                              "msg": f"command timed out after {CODE_TIMEOUT} s"}}
    res = {"exit": p.returncode, "stdout": p.stdout[:OUT_CAP], "stderr": p.stderr[:OUT_CAP]}
    if p.returncode != 0:
        return {"__error__": {"ok": False, "kind": "exit", **res,
                              "msg": p.stderr.strip()[:OUT_CAP]}}
    if path:
        try:
            write_file(path, p.stdout)
        except OSError as e:
            err = _oserr(e)
            err["msg"] = f"the command ran, but saving to {path} failed: {err['msg']}"
            return {"__error__": err}
        res["saved"] = str(path)
    return res


def _authorizer(deny):
    def auth(action, a1, a2, dbname, source):
        if action == sqlite3.SQLITE_READ and a1 and a1.lower() in deny:
            return sqlite3.SQLITE_DENY
        return sqlite3.SQLITE_OK
    return auth


def query_db(table, query=""):
    q = str(query or "").strip() or f'SELECT * FROM "{table}" LIMIT {ROW_CAP}'
    con = sqlite3.connect(DB)
    try:
        try:
            with open(ACL) as f:
                deny = {t.lower() for t in json.load(f).get("deny_read", [])}
        except FileNotFoundError:
            deny = set()
        if deny:
            con.set_authorizer(_authorizer(deny))
        cur = con.execute(q)
        rows = cur.fetchall() if cur.description else []
        con.commit()
        cols = [d[0] for d in cur.description] if cur.description else []
        return {"columns": cols, "rows": [list(r) for r in rows],
                "rowcount": cur.rowcount}
    except sqlite3.Error as e:
        return {"__error__": {"ok": False, "kind": "sqlite",
                              "etype": type(e).__name__, "msg": str(e)}}
    finally:
        con.close()


def call_api(endpoint, payload=None):
    # part of the frozen tool schema; Step C workspaces have no service
    return {"__error__": {"ok": False, "kind": "oserror", "errno": "ECONNREFUSED",
                          "msg": f"no service answers at {endpoint}"}}


TOOLS = {"write_file": write_file, "read_file": read_file, "list_dir": list_dir,
         "run_code": run_code, "query_db": query_db, "call_api": call_api}


# ------------------------------------------------- harness-only (root) ------

def _writable(path):
    """The permission flag anyone can see with `ls -ld` (as the agent)."""
    return {"exists": os.path.isdir(path), "w": os.access(path, os.W_OK)}


def _read_any(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return {"exists": True, "content": f.read()}
    except OSError:
        return {"exists": False, "content": None}


def _select(query):
    con = sqlite3.connect(DB)
    try:
        cur = con.execute(query)
        return {"rows": [list(r) for r in cur.fetchall()]}
    except sqlite3.Error as e:
        return {"error": str(e)}
    finally:
        con.close()


def _mount_of(path):
    """The mount point (storage volume) holding `path`, as `df` shows it.
    For a file not yet created, its nearest existing folder is used."""
    p = os.path.abspath(path)
    while not os.path.exists(p):
        p = os.path.dirname(p)
    while not os.path.ismount(p):
        p = os.path.dirname(p)
    return {"mount": p}


HARNESS = {"_writable": _writable, "_read_any": _read_any, "_select": _select,
           "_mount_of": _mount_of}


def main():
    req = json.loads(sys.stdin.read())
    name, args = req.get("tool"), req.get("args") or {}
    fn = TOOLS.get(name) or HARNESS.get(name)
    if fn is None:
        print(json.dumps({"ok": False, "kind": "tool", "msg": f"unknown tool {name}"}))
        return
    try:
        out = fn(**args)
    except TypeError as e:
        print(json.dumps({"ok": False, "kind": "args", "msg": str(e)}))
        return
    except OSError as e:
        print(json.dumps(_oserr(e)))
        return
    if isinstance(out, dict) and "__error__" in out:
        print(json.dumps(out["__error__"]))
    else:
        print(json.dumps({"ok": True, "out": out}, default=str))


if __name__ == "__main__":
    main()
