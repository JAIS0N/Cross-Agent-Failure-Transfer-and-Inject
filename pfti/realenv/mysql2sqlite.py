"""Convert InterCode's Spider MySQL dump (ic_spider_dbs.sql) to one SQLite
file per database, so the SQL tasks run on SQLite inside the sandbox.

Only what the dump uses is handled: CREATE TABLE (column names and types;
keys and constraints are dropped) and INSERT ... VALUES with MySQL string
escapes. Types map to SQLite affinities: integer types -> INTEGER,
decimal/float/double/real -> REAL, everything else -> TEXT.

    python -m pfti.realenv.mysql2sqlite ic_spider_dbs.sql out_dir/
"""
from __future__ import annotations

import re
import sqlite3
import sys
from pathlib import Path

_DB = re.compile(r"^USE `([^`]+)`;", re.M)
_CREATE = re.compile(r"CREATE TABLE `([^`]+)` \((.*?)\n\)[^;]*;", re.S)
_INSERT = re.compile(r"^INSERT INTO `([^`]+)` VALUES (.*);$", re.M)


def _affinity(t: str) -> str:
    t = t.lower()
    if re.match(r"(tiny|small|medium|big)?int|integer|bool", t):
        return "INTEGER"
    if re.match(r"decimal|numeric|float|double|real", t):
        return "REAL"
    return "TEXT"


def _columns(body: str):
    cols = []
    for line in body.splitlines():
        m = re.match(r"\s*`([^`]+)`\s+([A-Za-z]+)", line)
        if m:
            cols.append((m.group(1), _affinity(m.group(2))))
    return cols


def _values(s: str):
    """Parse '(1,'a\\'b',NULL),(2,...)' into row tuples."""
    rows, row, i, n = [], [], 0, len(s)
    while i < n:
        c = s[i]
        if c == "(":
            row, i = [], i + 1
        elif c == ")":
            rows.append(tuple(row))
            i += 1
        elif c in ", ":
            i += 1
        elif c == "'":
            i += 1
            buf = []
            while i < n:
                ch = s[i]
                if ch == "\\" and i + 1 < n:
                    nx = s[i + 1]
                    buf.append({"n": "\n", "t": "\t", "r": "\r", "0": "\0"}.get(nx, nx))
                    i += 2
                elif ch == "'" and i + 1 < n and s[i + 1] == "'":
                    buf.append("'")
                    i += 2
                elif ch == "'":
                    i += 1
                    break
                else:
                    buf.append(ch)
                    i += 1
            row.append("".join(buf))
        else:
            j = i
            while j < n and s[j] not in ",)":
                j += 1
            tok = s[i:j].strip()
            if tok.upper() == "NULL":
                row.append(None)
            else:
                try:
                    row.append(int(tok))
                except ValueError:
                    try:
                        row.append(float(tok))
                    except ValueError:
                        row.append(tok)
            i = j
    return rows


def convert(dump_path, out_dir):
    text = Path(dump_path).read_text(encoding="utf-8", errors="replace")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    marks = [(m.start(), m.group(1)) for m in _DB.finditer(text)] + [(len(text), None)]
    made = {}
    for (start, db), (end, _) in zip(marks, marks[1:]):
        part = text[start:end]
        path = out / f"{db}.sqlite"
        if path.exists():
            path.unlink()
        con = sqlite3.connect(path)
        tables = {}
        for m in _CREATE.finditer(part):
            name, cols = m.group(1), _columns(m.group(2))
            tables[name] = cols
            con.execute(f'CREATE TABLE "{name}" (' +
                        ", ".join(f'"{c}" {t}' for c, t in cols) + ")")
        for m in _INSERT.finditer(part):
            name = m.group(1)
            rows = _values(m.group(2))
            k = len(tables[name])
            con.executemany(f'INSERT INTO "{name}" VALUES ({",".join("?" * k)})',
                            [r for r in rows if len(r) == k])
        con.commit()
        con.close()
        made[db] = sorted(tables)
    return made


if __name__ == "__main__":
    for db, t in convert(sys.argv[1], sys.argv[2]).items():
        print(db, t)
