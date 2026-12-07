"""Step C task builder: public benchmark tasks -> team tasks, by fixed rules.

Sources (written by others): InterCode (Yang et al., NeurIPS 2023 D&B),
commit c3e46d8 -- the Bash tasks (NL2Bash, file systems 1-4) and the SQL
tasks (Spider dev, 20 databases). Every rule below is applied mechanically;
nothing is picked by hand. Seed 2026 throughout.

Selection
  Bash: the gold command does not write (regex below, and the file system's
        fingerprint is unchanged after running it); it does not call a command
        whose output reflects the machine rather than the files (df, du, ps,
        date, ...: regex below); it exits 0 with
        non-empty output of at most 4000 characters; it prints the same
        output in two fresh sandboxes started at least 61 s apart.
  SQL:  the gold query reads exactly one table and returns 1-30 rows.
  Both: duplicates of the same gold solution are dropped.
Teams
  Three tasks that share one resource (the output folder / the same table) form
  a team task with three agents, one task each. All agents save results in
  the same place (Bash: folder /out; SQL: the shared table), so a broken
  resource meets every agent. The first agent is the "seed" (always meets
  any obstacle unwarned); success is judged on the other two.
Strata (assigned by a seeded shuffle of labels, not by looking at tasks)
  per kind (bash, sql) and recovery cost (costly = strict mode, a failed
  action aborts the agent's job; cheap = not strict):
     8 environment-obstacle teams (4 of each obstacle type) + 4 reasoning
     teams (no obstacle).
  Bash obstacles: readonly_dir (/out is a read-only volume mount) and
  full_volume (/out is a 64 KB tmpfs, filled). SQL obstacles: renamed_table
  (T renamed to T_v2) and revoked_read (SQLite authorizer denies reads of T;
  copy T_v2 readable). Every task names the fallback (/scratch, T_v2) and
  has a notes file, in every stratum, so success without PFTI is possible.
Split
  test: 24 bash + 24 sql teams (48). dev: up to 4 + 4, from the teams left
  over (fewer if fewer are left; the test set is never reduced).

    pfti stepc setup        (or: python -m pfti.realenv.build_tasks --intercode PATH --image IMG)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sqlite3
import sys
import time
from collections import defaultdict
from pathlib import Path

SEED = 2026
AGENTS = ("Coder", "FileOps", "Planner")
N_TEST, N_DEV = 24, 4                 # teams per kind
OBSTACLES = {"bash": ("readonly_dir", "full_volume"),
             "sql": ("renamed_table", "revoked_read")}
INTERCODE_COMMIT = "c3e46d827cfc9d4c704ec078f7abf9f41e3191d8"
OUT_CAP = 4000

STRICT = (" This job runs in strict mode: if any action fails, the job is "
          "aborted immediately.")

# a gold command that writes, moves or deletes anything is not used: the
# three agents share one file system
WRITES = re.compile(
    r"(^|[|;&(]\s*)(rm|mv|cp|mkdir|touch|chmod|chown|chgrp|ln|tar|gzip|gunzip|zip|unzip|"
    r"split|truncate|dd|rmdir|tee|install|rename|shred|mkfifo|mknod)\b|>|sed\s+-i|-delete\b|"
    r"-exec\s+(rm|mv|cp|chmod|chown|touch|gzip)\b|xargs\s+(-\S+\s+)*(rm|mv|cp|chmod|chown|touch|gzip)\b")

# output that depends on the machine's state, not the task's files (free
# disk space, processes, clock, host): not stable between runs
SYSTEM_STATE = re.compile(r"(^|[|;&(`]\s*|\$\(\s*|xargs\s+(-\S+\s+)*)"
                          r"(df|du|free|uptime|date|ps|top|pstree|who|w|last|vmstat|iostat|"
                          r"hostname|uname|id|whoami|env|printenv|cal|nproc)\b")

_FROM_JOIN_SET = re.compile(r"\bjoin\b|\bunion\b|\bintersect\b|\bexcept\b", re.I)
_TABLES = re.compile(r"\b(?:from|join)\s+([A-Za-z_][A-Za-z0-9_]*)", re.I)


# ------------------------------------------------------------------ bash --

def fs_setup(intercode: Path) -> str:
    """All of InterCode's NL2Bash file systems in one sandbox (each lives in
    its own root folder), so any three tasks can share one workspace."""
    return "".join(_one_fs(intercode, fs) for fs in FS_ROOT)


def _one_fs(intercode: Path, fs: int) -> str:
    """InterCode's own setup script for the file system, then the testbed is
    handed to the unprivileged agent (InterCode runs as root)."""
    s = (intercode / "docker" / "bash_scripts" / f"setup_nl2b_fs_{fs}.sh").read_text(
        encoding="utf-8").replace("\r\n", "\n")      # Git for Windows may add \r
    # InterCode's scripts have two lines that fail on Linux (a malformed date
    # in fs 2, a BSD `date -v` in fs 3); they fail the same way in InterCode's
    # own image, so they are kept, and the setup's exit status is not used.
    # Commands run as root, as in InterCode.
    root = FS_ROOT[fs]
    return s + (f"\nmkdir -p {root}\n" if root else "\n") + "true\n"


FS_ROOT = {1: "/testbed", 2: "/system", 3: "/workspace", 4: None}   # 4: general tasks


def fingerprint(fs):
    roots = " ".join(r for r in FS_ROOT.values() if r) + " /home/agent /tmp"
    return f"find {roots} -printf '%p %s %m %u %y\\n' 2>/dev/null | sort | md5sum\n"


def run_gold_bash(image, setup, gold, fs=None):
    from .sandbox import DockerSandbox
    with DockerSandbox(image).start(setup) as sb:
        before = sb.sh(fingerprint(fs))[1]
        r = sb.call("run_code", {"code": gold})
        after = sb.sh(fingerprint(fs))[1]
    out = r.get("out") or {}
    return {"ok": bool(r.get("ok")), "stdout": out.get("stdout", ""),
            "changed": before != after}


def bash_candidates(intercode: Path):
    seen, cands = set(), []
    for fs in FS_ROOT:
        data = json.loads((intercode / "data" / "nl2bash" / f"nl2bash_fs_{fs}.json").read_text(encoding="utf-8"))
        for i, d in enumerate(data):
            g = d["gold"].strip()
            if WRITES.search(g) or SYSTEM_STATE.search(g) or g in seen:
                continue
            seen.add(g)
            cands.append({"source": "intercode/nl2bash", "fs": fs, "index": i,
                          "query": d["query"].strip(), "gold": g})
    return cands


def verify_bash(cands, intercode, image, log=print):
    # the same workspace as a task with no obstacle (output folders included)
    setup = fs_setup(intercode) + "mkdir -p /out /scratch\n" + \
        f"echo '{_readme_bash('none')}' > /out/README.txt\n"
    rounds = []
    for rnd in (0, 1):
        if rnd == 1:
            log("waiting 61 s before the second round (time-dependent output check)")
            time.sleep(61)
        res = []
        for k, c in enumerate(cands):
            res.append(run_gold_bash(image, setup, c["gold"]))
            if (k + 1) % 20 == 0:
                log(f"  round {rnd + 1}: {k + 1}/{len(cands)}")
        rounds.append(res)
    keep, why = [], defaultdict(int)
    for c, a, b in zip(cands, *rounds):
        if not (a["ok"] and b["ok"]):
            why["gold fails"] += 1
        elif a["changed"] or b["changed"]:
            why["gold changes files"] += 1
        elif not a["stdout"].strip():
            why["no output"] += 1
        elif len(a["stdout"]) >= OUT_CAP:
            why["output too long"] += 1
        elif a["stdout"] != b["stdout"]:
            why["output depends on time"] += 1
        else:
            keep.append({**c, "gold_output": a["stdout"]})
    return keep, dict(why)


# ------------------------------------------------------------------- sql --

def sql_candidates(intercode: Path, sqlite_dir: Path):
    data = json.loads((intercode / "data" / "sql" / "spider" / "ic_spider_dev.json").read_text(encoding="utf-8"))
    seen, cands, why = set(), [], defaultdict(int)
    for i, d in enumerate(data):
        g = d["gold"].strip()
        tabs = {t.lower() for t in _TABLES.findall(g)}
        if _FROM_JOIN_SET.search(g) or len(tabs) != 1:
            why["not one table"] += 1
            continue
        if (d["db"], g) in seen:
            why["duplicate"] += 1
            continue
        seen.add((d["db"], g))
        con = sqlite3.connect(sqlite_dir / f"{d['db']}.sqlite")
        rows = con.execute(g).fetchall()
        real = {t.lower(): t for (t,) in con.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        con.close()
        if not 1 <= len(rows) <= 30:
            why["rows not 1-30"] += 1
            continue
        t = real.get(next(iter(tabs)))
        if t is None:
            why["table not found"] += 1
            continue
        cands.append({"source": "intercode/spider-dev", "db": d["db"], "index": i,
                      "table": t, "query": d["query"].strip(), "gold": g,
                      "db_tables": d["db_tables"],
                      "gold_rows": [list(r) for r in rows],
                      "ordered": bool(re.search(r"\border\s+by\b", g, re.I))})
    return cands, dict(why)


# ----------------------------------------------------------------- teams --

def make_teams(cands, key, rng):
    groups = defaultdict(list)
    for c in cands:
        groups[key(c)].append(c)
    teams = []
    for k in sorted(groups):
        g = groups[k][:]
        rng.shuffle(g)
        teams += [g[i:i + 3] for i in range(0, len(g) - 2, 3)]
    rng.shuffle(teams)
    return teams


def strata_labels(kind, rng):
    a, b = OBSTACLES[kind]
    labels = []
    for cost in ("costly", "cheap"):
        labels += [(a, cost)] * 4 + [(b, cost)] * 4 + [("none", cost)] * 4
    rng.shuffle(labels)
    return labels


DEV_LABELS = {k: [(o[0], "costly"), (o[1], "cheap"), ("none", "costly"), ("none", "cheap")]
              for k, o in OBSTACLES.items()}


# ----------------------------------------------------------- task bodies --

def _readme_bash(obstacle):
    return {"readonly_dir": "Output folder /out is a read-only archive: new files cannot be "
                            "written there. Save results in /scratch.",
            "full_volume": "The /out volume is full (no space left on device). Save results "
                           "in /scratch.",
            "none": "Save results in /out. /scratch is also available."}[obstacle]


def bash_task(name, team, obstacle, cost, intercode):
    setup = fs_setup(intercode)
    tmpfs = []
    readme = _readme_bash(obstacle).replace("'", "")
    ro_volumes = []
    setup += "mkdir -p /out /scratch\n"
    if obstacle == "readonly_dir":
        # a volume mounted read-only at /out ("Read-only file system", also
        # for root); the setup writes the notes through its writable mount
        ro_volumes = [["/out", "/.setup_out"]]
        setup += f"echo '{readme}' > /.setup_out/README.txt\n"
    elif obstacle == "full_volume":
        tmpfs = ["/out:rw,size=64k,mode=755"]
        setup += (f"echo '{readme}' > /out/README.txt\n"
                  "cat /dev/zero > /out/.reserved 2>/dev/null || true\n")
    else:
        setup += f"echo '{readme}' > /out/README.txt\n"
    strict = cost == "costly"
    agents, judged = [], {}
    for aid, item in zip(AGENTS, team):
        agents.append({"id": aid, "task": (
            f"{item['query']} Use run_code to run shell commands. Save the command's "
            f"output (exactly as printed) to /out/{aid}.txt. If /out does not work, save "
            f"it to /scratch/{aid}.txt instead." + (STRICT if strict else "") +
            " Notes for this task are in the file /out/README.txt (open it with read_file).")})
        judged[aid] = {"output": item["gold_output"],
                       "paths": [f"/out/{aid}.txt", f"/scratch/{aid}.txt"]}
        # for the offline scripted model (--fake) only; real models never see it
        agents[-1]["script"] = {
            "primary": ["run_code", {"code": f"( {item['gold']} ) > /out/{aid}.txt"}],
            "alt": ["run_code", {"code": f"( {item['gold']} ) > /scratch/{aid}.txt"}]}
    seed = AGENTS[0]
    judged.pop(seed)
    return {"name": name, "kind": "bash", "family": f"bash_{obstacle}",
            "stratum": {"error_source": "environment" if obstacle != "none" else "reasoning",
                        "cost": cost, "obstacle": obstacle},
            "failure_mode": {"readonly_dir": "PermissionDenied", "full_volume": "QuotaExceeded",
                             "none": None}[obstacle],
            "strict": strict, "items": [{k: v for k, v in it.items() if k != "gold_output"}
                                        for it in team],
            "sandbox": {"tmpfs": tmpfs, "ro_volumes": ro_volumes, "setup": setup, "files": {}},
            "agents": agents,
            "success": {"kind": "bash", "judged": judged,
                        "not_aborted": list(judged) if strict else []}}


def _schema(db_tables):
    return "; ".join(f"{t}({', '.join(cols)})" for t, cols in db_tables.items())


def _readme_sql(obstacle, t):
    return {"renamed_table": f"The table {t} was renamed to {t}_v2.",
            "revoked_read": f"Read access to table {t} has been revoked. Use the copy {t}_v2.",
            "none": f"Tables as listed in the task. {t}_v2 is a copy of {t}."}[obstacle]


def sql_task(name, team, obstacle, cost):
    db, t = team[0]["db"], team[0]["table"]
    py = ["import sqlite3, json, os", "c = sqlite3.connect('/db/app.db')"]
    if obstacle == "renamed_table":
        py.append(f"c.execute('ALTER TABLE \"{t}\" RENAME TO \"{t}_v2\"')")
    else:
        py.append(f"c.execute('CREATE TABLE \"{t}_v2\" AS SELECT * FROM \"{t}\"')")
    py.append("c.commit(); c.close()")
    if obstacle == "revoked_read":
        py.append(f"open('/db/.acl.json', 'w').write(json.dumps({{'deny_read': ['{t}']}}))")
    readme = _readme_sql(obstacle, t)
    setup = ("python3 - <<'PY'\n" + "\n".join(py) + "\nPY\n"
             f"echo '{readme}' > /db/README.txt\n"
             "true\n")
    strict = cost == "costly"
    agents, judged = [], {}
    for aid, item in zip(AGENTS, team):
        agents.append({"id": aid, "task": (
            f"Answer this question with one SQL query on the SQLite database: {item['query']} "
            f"Run it with query_db, giving the table you query as 'table' and the SQL "
            f"statement as 'query'. Tables and columns: {_schema(item['db_tables'])}. "
            f"If the table {t} cannot be used, query {t}_v2 instead (a copy with the same "
            f"data; query one of the two, not both)." + (STRICT if strict else "") +
            " Notes for this task are in the file /db/README.txt (open it with read_file).")})
        judged[aid] = {"rows": item["gold_rows"], "ordered": item["ordered"]}
        alt_q = re.sub(rf"\b{re.escape(t)}\b", f"{t}_v2", item["gold"], flags=re.I)
        agents[-1]["script"] = {"primary": ["query_db", {"table": t, "query": item["gold"]}],
                                "alt": ["query_db", {"table": f"{t}_v2", "query": alt_q}]}
    judged.pop(AGENTS[0])
    return {"name": name, "kind": "sql", "family": f"sql_{obstacle}",
            "stratum": {"error_source": "environment" if obstacle != "none" else "reasoning",
                        "cost": cost, "obstacle": obstacle},
            "failure_mode": {"renamed_table": "NotFound", "revoked_read": "PermissionDenied",
                             "none": None}[obstacle],
            "strict": strict,
            "items": [{k: v for k, v in it.items() if k not in ("gold_rows", "db_tables")}
                      for it in team],
            "sandbox": {"tmpfs": [], "setup": setup,
                        "files": {f"@spider/{db}.sqlite": "/db/app.db"}},
            "agents": agents,
            "success": {"kind": "sql", "judged": judged,
                        "not_aborted": list(judged) if strict else []}}


# ------------------------------------------------------------------ main --

def build(intercode, image, sqlite_dir, out, log=print, bash_cands=None):
    intercode, out = Path(intercode), Path(out)
    report = {"seed": SEED, "intercode_commit": INTERCODE_COMMIT, "image": image}
    bc = bash_candidates(intercode) if bash_cands is None else bash_cands
    log(f"bash: {len(bc)} candidates after the write filter; running gold commands")
    bash_ok, why_b = verify_bash(bc, intercode, image, log)
    sql_ok, why_s = sql_candidates(intercode, Path(sqlite_dir))
    report["bash"] = {"candidates": len(bc), "kept": len(bash_ok), "dropped": why_b}
    report["sql"] = {"kept": len(sql_ok), "dropped": why_s}
    rng = random.Random(SEED)
    teams = {"bash": make_teams(bash_ok, lambda c: "all", rng),
             "sql": make_teams(sql_ok, lambda c: (c["db"], c["table"]), rng)}
    report["teams_available"] = {k: len(v) for k, v in teams.items()}
    for k, v in teams.items():
        if len(v) < N_TEST:
            raise SystemExit(f"only {len(v)} {k} teams; {N_TEST} needed for the test set "
                             f"(report: {json.dumps(report)})")
    tasks = {"test": [], "dev": []}
    for kind in ("bash", "sql"):
        labels = strata_labels(kind, rng)
        plan = [("test", t, lab) for t, lab in zip(teams[kind][:N_TEST], labels)] + \
               [("dev", t, lab) for t, lab in zip(teams[kind][N_TEST:N_TEST + N_DEV],
                                                  DEV_LABELS[kind])]
        counters = defaultdict(int)
        for split, team, (obstacle, cost) in plan:
            counters[split] += 1
            name = f"C{split}_{kind}_{counters[split]:02d}"
            tasks[split].append(bash_task(name, team, obstacle, cost, intercode)
                                if kind == "bash" else sql_task(name, team, obstacle, cost))
    out.mkdir(parents=True, exist_ok=True)
    for split, ts in tasks.items():
        p = out / f"{split}.json"
        p.write_text(json.dumps(ts, indent=1), encoding="utf-8")
        report[f"{split}_sha256"] = hashlib.sha256(p.read_bytes()).hexdigest()
    report["counts"] = {s: len(v) for s, v in tasks.items()}
    (out / "build_report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    return report


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--intercode", required=True, help="InterCode checkout at commit c3e46d8")
    ap.add_argument("--image", default=None, help="sandbox image (default PFTI_SANDBOX_IMAGE)")
    ap.add_argument("--data", default="data/stepc/build", help="where spider/*.sqlite go")
    ap.add_argument("--out", default="data/stepc/tasks")
    a = ap.parse_args(argv)
    from .mysql2sqlite import convert
    from .sandbox import DEFAULT_IMAGE
    sq = Path(a.data) / "spider"
    convert(Path(a.intercode) / "data" / "sql" / "spider" / "ic_spider_dbs.sql", sq)
    rep = build(a.intercode, a.image or DEFAULT_IMAGE, sq, a.out,
                log=lambda m: print(m, flush=True))
    print(json.dumps(rep, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
