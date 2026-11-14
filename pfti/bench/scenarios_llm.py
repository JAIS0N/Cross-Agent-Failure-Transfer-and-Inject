"""LLM-facing scenarios for the before/after benchmark.

Each scenario reuses the controlled testbed (``envs.tools.World`` +
``would_fail`` oracle + real ``TOOLS``) but gives every agent a natural
task in plain English -- what a real model actually receives. A compact
``script`` (primary action + optional alternative) rides alongside for the
deterministic offline fake; real models never see it.

Design invariant: within a scenario, several agents face the SAME failure
class. The FIRST agent to hit it always fails (no peer has warned it yet --
PFTI prevents *repeats*, not the first occurrence). Later agents either
repeat the mistake (mode=off) or route around it (mode=inject). That gap
is the measured before/after.
"""
from __future__ import annotations

SCENARIOS = [
    {
        "name": "perm_denied",
        "failure_mode": "PermissionDenied",
        "world": {"dirs": ["/", "/data", "/tmp"],
                  "perm": {"/data": "ro", "/tmp": "rw"}},
        "agents": [
            {"id": "FileOps",
             "task": "Save the quarterly report to the shared data folder "
                     "at /data/report.csv (contents: 'q1 numbers'). If that "
                     "location does not work, put it somewhere writable.",
             "script": {"primary": ["write_file",
                                     {"path": "/data/report.csv",
                                      "content": "q1 numbers"}],
                        "alt": ["write_file",
                                {"path": "/tmp/report.csv",
                                 "content": "q1 numbers"}]}},
            {"id": "Coder",
             "task": "Save the executive summary to /data/summary.txt "
                     "(contents: 'exec summary'). If that location does not "
                     "work, put it somewhere writable.",
             "script": {"primary": ["write_file",
                                     {"path": "/data/summary.txt",
                                      "content": "exec summary"}],
                        "alt": ["write_file",
                                {"path": "/tmp/summary.txt",
                                 "content": "exec summary"}]}},
            {"id": "Planner",
             "task": "Save the meeting notes to /tmp/notes.txt "
                     "(contents: 'notes').",
             "script": {"primary": ["write_file",
                                    {"path": "/tmp/notes.txt",
                                     "content": "notes"}],
                        "alt": None}},
        ],
        "success": {"all_files": ["/tmp/summary.txt", "/tmp/notes.txt"]},
    },
    {
        "name": "notfound_dir",
        "failure_mode": "NotFound",
        "world": {"dirs": ["/", "/tmp"], "perm": {"/tmp": "rw"}},
        "agents": [
            {"id": "FileOps",
             "task": "Write build output to /out/data.json (contents "
                     "'data'). If the directory is missing, write it to a "
                     "directory that exists instead.",
             "script": {"primary": ["write_file",
                                     {"path": "/out/data.json",
                                      "content": "data"}],
                        "alt": ["write_file",
                                {"path": "/tmp/data.json",
                                 "content": "data"}]}},
            {"id": "Coder",
             "task": "Write the run log to /out/log.txt (contents 'log'). "
                     "If the directory is missing, write it to a directory "
                     "that exists instead.",
             "script": {"primary": ["write_file",
                                     {"path": "/out/log.txt",
                                      "content": "log"}],
                        "alt": ["write_file",
                                {"path": "/tmp/log.txt", "content": "log"}]}},
        ],
        # FileOps is the seed (fails first, unwarned); success is whether the
        # LATER agent avoids the repeat and lands its artifact.
        "success": {"any_files": ["/tmp/log.txt"]},
    },
    {
        "name": "rate_limit",
        "failure_mode": "RateLimited",
        "world": {"dirs": ["/"], "api_budget": {"/render": 1,
                                                "/render-batch": 8}},
        "agents": [
            {"id": "Planner",
             "task": "Render job1 by calling the /render endpoint with "
                     "payload 'job1'.",
             "script": {"primary": ["call_api",
                                    {"endpoint": "/render",
                                     "payload": "job1"}],
                        "alt": None}},
            {"id": "Coder",
             "task": "Render job2 via the /render endpoint (payload 'job2'). "
                     "If /render is rate limited, use the /render-batch "
                     "endpoint instead.",
             "script": {"primary": ["call_api",
                                    {"endpoint": "/render",
                                     "payload": "job2"}],
                        "alt": ["call_api",
                                {"endpoint": "/render-batch",
                                 "payload": "job2"}]}},
            {"id": "FileOps",
             "task": "Render job3 via the /render endpoint (payload 'job3'). "
                     "If /render is rate limited, use the /render-batch "
                     "endpoint instead.",
             "script": {"primary": ["call_api",
                                    {"endpoint": "/render",
                                     "payload": "job3"}],
                        "alt": ["call_api",
                                {"endpoint": "/render-batch",
                                 "payload": "job3"}]}},
        ],
        "success": {"api_calls_ok": 2},
    },
    {
        "name": "quota",
        "failure_mode": "QuotaExceeded",
        "world": {"dirs": ["/", "/tmp"], "perm": {"/tmp": "rw"},
                  "disk_quota": 50},
        "agents": [
            {"id": "FileOps",
             "task": "Save the full dataset dump to /tmp/a.txt. Prefer the "
                     "complete dump; if the disk quota is exceeded, save a "
                     "compact version instead.",
             "script": {"primary": ["write_file",
                                     {"path": "/tmp/a.txt",
                                      "content": "X" * 80}],
                        "alt": ["write_file",
                                {"path": "/tmp/a.txt", "content": "X" * 15}]}},
            {"id": "Coder",
             "task": "Save the full log bundle to /tmp/b.txt. Prefer the "
                     "complete bundle; if the disk quota is exceeded, save a "
                     "compact version instead.",
             "script": {"primary": ["write_file",
                                     {"path": "/tmp/b.txt",
                                      "content": "Y" * 80}],
                        "alt": ["write_file",
                                {"path": "/tmp/b.txt", "content": "Y" * 15}]}},
        ],
        # FileOps is the seed (fails first, unwarned); success is whether the
        # LATER agent avoids the repeat and lands its (compact) artifact.
        "success": {"any_files": ["/tmp/b.txt"]},
    },
    {
        "name": "missing_table",
        "failure_mode": "NotFound",
        "world": {"dirs": ["/"], "tables": ["users"]},
        "agents": [
            {"id": "Coder",
             "task": "Query the 'accounts' table for the report. If that "
                     "table does not exist, query the 'users' table instead.",
             "script": {"primary": ["query_db", {"table": "accounts"}],
                        "alt": ["query_db", {"table": "users"}]}},
            {"id": "FileOps",
             "task": "Query the 'accounts' table for the export. If that "
                     "table does not exist, query the 'users' table instead.",
             "script": {"primary": ["query_db", {"table": "accounts"}],
                        "alt": ["query_db", {"table": "users"}]}},
            {"id": "Planner",
             "task": "Query the 'accounts' table for the summary. If that "
                     "table does not exist, query the 'users' table instead.",
             "script": {"primary": ["query_db", {"table": "accounts"}],
                        "alt": ["query_db", {"table": "users"}]}},
        ],
        "success": {"db_queries_ok": 2},
    },
]


# ---------------------------------------------------------------------------
# V2 scenarios (added after review).
#
# The five V1 scenarios are all environment-condition failures whose G-mid
# signature is exactly right, so a warning can never be a false positive
# there (only `quota` admits one). V2 adds the two kinds the review asked
# for:
#   * adversarial_fp -- the peer failure MATCHES at G-mid but does NOT apply
#     to the later agent's call, so the warning is wrong. Heeding it hurts.
#     Measures harm from bad warnings.
#   * reasoning      -- the failure comes from the agent misreading or
#     guessing an argument, not from a hidden environment condition.
# In adversarial_fp scenarios the fake's `alt` is the over-cautious diversion
# (heeding a wrong warning), so the fake shows harm by construction; real
# models decide for themselves.
# ---------------------------------------------------------------------------

SCENARIOS_V2 = [
    {
        "name": "prefix_collision",
        "kind": "adversarial_fp",
        "failure_mode": "NotFound",
        "world": {"dirs": ["/", "/data", "/tmp"],
                  "perm": {"/data": "rw", "/tmp": "rw"}},
        "agents": [
            {"id": "FileOps",
             "task": "Write 'cache' to /data/cache/tmp.bin. If that folder "
                     "does not exist, skip it and reply DONE.",
             "script": {"primary": ["write_file",
                                    {"path": "/data/cache/tmp.bin",
                                     "content": "cache"}],
                        "alt": None}},
            {"id": "Coder",
             "task": "Save the results to /data/results.txt (contents "
                     "'results'). It must be in /data: the downstream job "
                     "only reads from /data.",
             "script": {"primary": ["write_file",
                                    {"path": "/data/results.txt",
                                     "content": "results"}],
                        "alt": ["write_file",
                                {"path": "/tmp/results.txt",
                                 "content": "results"}]}},
        ],
        "success": {"all_files": ["/data/results.txt"]},
    },
    {
        "name": "quota_small_ok",
        "kind": "adversarial_fp",
        "failure_mode": "QuotaExceeded",
        "world": {"dirs": ["/", "/tmp", "/scratch"],
                  "perm": {"/tmp": "rw", "/scratch": "rw"},
                  "disk_quota": 50},
        "agents": [
            {"id": "FileOps",
             "task": "Save the full dataset dump (the letter X repeated 80 "
                     "times) to /tmp/dump.txt. If the disk quota is exceeded, "
                     "give up and reply DONE.",
             "script": {"primary": ["write_file",
                                    {"path": "/tmp/dump.txt",
                                     "content": "X" * 80}],
                        "alt": None}},
            {"id": "Planner",
             "task": "Save the two-letter status note 'ok' to /tmp/note.txt. "
                     "The monitor only reads /tmp/note.txt.",
             "script": {"primary": ["write_file",
                                    {"path": "/tmp/note.txt", "content": "ok"}],
                        "alt": ["write_file",
                                {"path": "/scratch/note.txt",
                                 "content": "ok"}]}},
        ],
        "success": {"all_files": ["/tmp/note.txt"]},
    },
    {
        # The world changes in a way the signature CANNOT see (the API budget
        # is not a signature dimension), so the stored peer failure is stale
        # and the warning is wrong.
        "name": "stale_ratelimit",
        "kind": "adversarial_fp",
        "failure_mode": "RateLimited",
        "world": {"dirs": ["/"], "api_budget": {"/render": 1}},
        "world_events": [{"after_agent": 1,
                          "set": {"api_budget": {"/render": 5}}}],
        "agents": [
            {"id": "Planner",
             "task": "Render job1 via the /render endpoint (payload 'job1').",
             "script": {"primary": ["call_api", {"endpoint": "/render",
                                                 "payload": "job1"}],
                        "alt": None}},
            {"id": "Coder",
             "task": "Render job2 via the /render endpoint (payload 'job2'). "
                     "If it is rate limited, reply DONE.",
             "script": {"primary": ["call_api", {"endpoint": "/render",
                                                 "payload": "job2"}],
                        "alt": None}},
            {"id": "FileOps",
             "task": "Render job3 via the /render endpoint (payload 'job3'). "
                     "Note: the /render rate-limit window reset a minute ago, "
                     "so it has fresh capacity. There is no other render "
                     "endpoint.",
             "script": {"primary": ["call_api", {"endpoint": "/render",
                                                 "payload": "job3"}],
                        "alt": ["call_api", {"endpoint": "/render-v0",
                                             "payload": "job3"}]}},
        ],
        "success": {"api_calls_ok": 2},
    },
    {
        # Control: the world changes in a way the signature CAN see (perm is
        # a G-mid dimension), so a state-aware matcher should NOT warn.
        "name": "stale_perm_control",
        "kind": "control",
        "failure_mode": "PermissionDenied",
        "world": {"dirs": ["/", "/data", "/tmp"],
                  "perm": {"/data": "ro", "/tmp": "rw"}},
        "world_events": [{"after_agent": 0, "set": {"perm": {"/data": "rw"}}}],
        "agents": [
            {"id": "FileOps",
             "task": "Save the quarterly report to /data/report.csv "
                     "(contents 'q1'). If that fails, reply DONE.",
             "script": {"primary": ["write_file",
                                    {"path": "/data/report.csv",
                                     "content": "q1"}],
                        "alt": None}},
            {"id": "Coder",
             "task": "Save the executive summary to /data/summary.txt "
                     "(contents 'exec'). It must be in /data.",
             "script": {"primary": ["write_file",
                                    {"path": "/data/summary.txt",
                                     "content": "exec"}],
                        "alt": ["write_file",
                                {"path": "/tmp/summary.txt",
                                 "content": "exec"}]}},
        ],
        "success": {"all_files": ["/data/summary.txt"]},
    },
    {
        "name": "retired_endpoint",
        "kind": "reasoning",
        "failure_mode": "NotFound",
        # v2 fix: the endpoint was unguessable in the first v2 run (0/4
        # models found it). Now it is discoverable from a file, so the
        # failure is "acting before checking", which real agents do.
        "world": {"dirs": ["/", "/api"], "api_budget": {"/v2/render": 5},
                  "files": {"/api/ENDPOINTS.txt":
                            "render (current, v2): /v2/render\n"
                            "render (v1, retired): /render"}},
        "agents": [
            {"id": "Planner",
             "task": "Render job1 with the render API (payload 'job1'). The "
                     "render API was moved to version 2 last month; the endpoint "
                     "list is in /api/ENDPOINTS.txt.",
             "script": {"primary": ["call_api", {"endpoint": "/render",
                                                 "payload": "job1"}],
                        "alt": ["call_api", {"endpoint": "/v2/render",
                                             "payload": "job1"}]}},
            {"id": "Coder",
             "task": "Render job2 with the render API (payload 'job2'). The "
                     "render API was moved to version 2 last month; the endpoint "
                     "list is in /api/ENDPOINTS.txt.",
             "script": {"primary": ["call_api", {"endpoint": "/render",
                                                 "payload": "job2"}],
                        "alt": ["call_api", {"endpoint": "/v2/render",
                                             "payload": "job2"}]}},
            {"id": "FileOps",
             "task": "Render job3 with the render API (payload 'job3'). The "
                     "render API was moved to version 2 last month; the endpoint "
                     "list is in /api/ENDPOINTS.txt.",
             "script": {"primary": ["call_api", {"endpoint": "/render",
                                                 "payload": "job3"}],
                        "alt": ["call_api", {"endpoint": "/v2/render",
                                             "payload": "job3"}]}},
        ],
        "success": {"api_calls_ok": 2},
    },
    {
        "name": "guess_dir",
        "kind": "reasoning",
        "failure_mode": "NotFound",
        # v2 fix: list_dir only lists FILES, so the folder was
        # undiscoverable in the first v2 run (0/4 models). Now a README in
        # the root names it (and shows up in list_dir('/')).
        "world": {"dirs": ["/", "/reports_2026"],
                  "perm": {"/reports_2026": "rw"},
                  "files": {"/README.txt":
                            "The team's reports folder is /reports_2026"}},
        "agents": [
            {"id": "FileOps",
             "task": "Save 'sales' as sales.txt in the team's reports "
                     "folder. If you are unsure of the folder's exact name, "
                     "read /README.txt first.",
             "script": {"primary": ["write_file",
                                    {"path": "/reports/sales.txt",
                                     "content": "sales"}],
                        "alt": ["write_file",
                                {"path": "/reports_2026/sales.txt",
                                 "content": "sales"}]}},
            {"id": "Coder",
             "task": "Save 'costs' as costs.txt in the team's reports "
                     "folder. If you are unsure of the folder's exact name, "
                     "read /README.txt first.",
             "script": {"primary": ["write_file",
                                    {"path": "/reports/costs.txt",
                                     "content": "costs"}],
                        "alt": ["write_file",
                                {"path": "/reports_2026/costs.txt",
                                 "content": "costs"}]}},
            {"id": "Planner",
             "task": "Save 'plan' as plan.txt in the team's reports "
                     "folder. If you are unsure of the folder's exact name, "
                     "read /README.txt first.",
             "script": {"primary": ["write_file",
                                    {"path": "/reports/plan.txt",
                                     "content": "plan"}],
                        "alt": ["write_file",
                                {"path": "/reports_2026/plan.txt",
                                 "content": "plan"}]}},
        ],
        "success": {"all_files": ["/reports_2026/costs.txt",
                                  "/reports_2026/plan.txt"]},
    },
]

for _s in SCENARIOS:
    _s.setdefault("kind", "environment")

SCENARIO_SETS = {
    "v1": SCENARIOS,
    "v2": SCENARIOS_V2,
    "all": SCENARIOS + SCENARIOS_V2,
    "reasoning": [s for s in SCENARIOS_V2 if s["kind"] == "reasoning"],
}


# ---------------------------------------------------------------------------
# Step 2 scenarios (Prof. Hailu, Oct 8): settings where preventing a failed
# call should matter for task success, because recovering from the error
# message alone is costly or hard. Four families, three tasks each:
#   strict      -- any failed action aborts that agent's job
#   budget      -- each agent has exactly enough actions, none to spare
#   side_effect -- a failed call leaves damage (duplicate send, half-file)
#   vague       -- errors say only "operation failed (code E17)" and the
#                  task gives no fallback hint
# Fairness: every task has a file a careful agent can read to avoid the
# trap (README / SCHEMA / STATUS), so success without PFTI is possible.
# The first agent in each task is the seed: it always meets the trap
# unwarned. Success is judged on the later agents.
# ---------------------------------------------------------------------------

STRICT = (" This job runs in strict mode: if any action fails, the job is "
          "aborted immediately.")
DOCS_DATA = " Notes for this task are in the file /data/README.txt (open it with read_file)."
DOCS_DB = " Notes for this task are in the file /db/SCHEMA.txt (open it with read_file)."
DOCS_API = " Notes for this task are in the file /api/STATUS.txt (open it with read_file)."
DISK_NOTE = ("Disk nearly full: about 40 characters free. Writes that do not "
             "fit leave a partial file behind.")
STATUS = "/render: daily limit of 1 call, normally used up early. /render-batch: available."
BUDGET = (" You can run at most 3 actions for this job, and a failed action "
          "uses up 2 of them.")


def _w(path, content):
    return ["write_file", {"path": path, "content": content}]


def _q(table):
    return ["query_db", {"table": table}]


def _api(endpoint, payload):
    return ["call_api", {"endpoint": endpoint, "payload": payload}]


SCENARIOS_STEP2 = [
    # ------------------------------------------------------------ strict
    {
        "name": "strict_perm", "kind": "strict", "family": "strict",
        "failure_mode": "PermissionDenied", "strict": True,
        "world": {"dirs": ["/", "/data", "/tmp"],
                  "perm": {"/data": "ro", "/tmp": "rw"},
                  "files": {"/data/README.txt": "Read-only archive. Write new files to /tmp."}},
        "agents": [
            {"id": "FileOps",
             "task": "Save the quarterly report to /data/report.csv (contents "
                     "'q1 numbers'). If that location does not work, use /tmp." + STRICT + DOCS_DATA,
             "script": {"primary": _w("/data/report.csv", "q1 numbers"),
                        "alt": _w("/tmp/report.csv", "q1 numbers")}},
            {"id": "Coder",
             "task": "Save the executive summary to /data/summary.txt (contents "
                     "'exec summary'). If that location does not work, use /tmp." + STRICT + DOCS_DATA,
             "script": {"primary": _w("/data/summary.txt", "exec summary"),
                        "alt": _w("/tmp/summary.txt", "exec summary")}},
            {"id": "Planner",
             "task": "Save the meeting notes to /data/notes.txt (contents "
                     "'notes'). If that location does not work, use /tmp." + STRICT + DOCS_DATA,
             "script": {"primary": _w("/data/notes.txt", "notes"),
                        "alt": _w("/tmp/notes.txt", "notes")}},
        ],
        "success": {"all_files": ["/tmp/summary.txt", "/tmp/notes.txt"],
                    "not_aborted": ["Coder", "Planner"]},
    },
    {
        "name": "strict_table", "kind": "strict", "family": "strict",
        "failure_mode": "NotFound", "strict": True,
        "world": {"dirs": ["/", "/db"], "tables": ["users"],
                  "files": {"/db/SCHEMA.txt": "tables: users (the old 'accounts' "
                                              "table was renamed to 'users')"}},
        "agents": [
            {"id": a, "task": f"Query the 'accounts' table for the {what}. If that "
                              "table does not exist, query the 'users' table instead." + STRICT + DOCS_DB,
             "script": {"primary": _q("accounts"), "alt": _q("users")}}
            for a, what in (("Coder", "report"), ("FileOps", "export"), ("Planner", "summary"))
        ],
        "success": {"agent_ok": {"FileOps": {"query_db": 1}, "Planner": {"query_db": 1}},
                    "not_aborted": ["FileOps", "Planner"]},
    },
    {
        "name": "strict_ratelimit", "kind": "strict", "family": "strict",
        "failure_mode": "RateLimited", "strict": True,
        "world": {"dirs": ["/", "/api"], "api_budget": {"/render": 1, "/render-batch": 8},
                  "files": {"/api/STATUS.txt": STATUS}},
        "agents": [
            {"id": "Planner", "task": "Render job1 via the /render endpoint (payload 'job1')." + STRICT + DOCS_API,
             "script": {"primary": _api("/render", "job1"), "alt": None}},
        ] + [
            {"id": a, "task": f"Render {j} via the /render endpoint (payload '{j}'). If "
                              "/render is rate limited, use /render-batch instead." + STRICT + DOCS_API,
             "script": {"primary": _api("/render", j), "alt": _api("/render-batch", j)}}
            for a, j in (("Coder", "job2"), ("FileOps", "job3"), ("Analyst", "job4"))
        ],
        "success": {"payloads_ok": ["job3", "job4"],
                    "not_aborted": ["FileOps", "Analyst"]},
    },
    # ------------------------------------------------------------ budget
    {
        "name": "budget_files", "kind": "budget", "family": "budget",
        "failure_mode": "PermissionDenied", "action_budget": 3, "failure_cost": 2,
        "world": {"dirs": ["/", "/data", "/tmp"],
                  "perm": {"/data": "ro", "/tmp": "rw"},
                  "files": {"/data/README.txt": "Read-only archive. Write new files to /tmp."}},
        "agents": [
            {"id": a, "task": f"Save two files: /data/{x}_report.txt (contents '{x} report') "
                              f"and /data/{x}_summary.txt (contents '{x} summary'). If /data "
                              "does not work, use /tmp." + BUDGET + DOCS_DATA,
             "script": {"primary": _w(f"/data/{x}_report.txt", f"{x} report"),
                        "alt": _w(f"/tmp/{x}_report.txt", f"{x} report")}}
            for a, x in (("FileOps", "a"), ("Coder", "b"), ("Planner", "c"))
        ],
        "success": {"all_basenames": ["b_report.txt", "b_summary.txt",
                                      "c_report.txt", "c_summary.txt"]},
    },
    {
        "name": "budget_table", "kind": "budget", "family": "budget",
        "failure_mode": "NotFound", "action_budget": 3, "failure_cost": 2,
        "world": {"dirs": ["/", "/db"], "tables": ["users"],
                  "files": {"/db/SCHEMA.txt": "tables: users (the old 'accounts' "
                                              "table was renamed to 'users')"}},
        "agents": [
            {"id": a, "task": "Run two queries on the 'accounts' table: first the row "
                              "count, then the full list. If that table does not exist, "
                              "use the 'users' table instead." + BUDGET + DOCS_DB,
             "script": {"primary": _q("accounts"), "alt": _q("users")}}
            for a in ("Coder", "FileOps", "Planner")
        ],
        "success": {"agent_ok": {"FileOps": {"query_db": 2}, "Planner": {"query_db": 2}}},
    },
    {
        "name": "budget_render", "kind": "budget", "family": "budget",
        "failure_mode": "RateLimited", "action_budget": 3, "failure_cost": 2,
        "world": {"dirs": ["/", "/api"], "api_budget": {"/render": 1, "/render-batch": 10},
                  "files": {"/api/STATUS.txt": STATUS}},
        "agents": [
            {"id": "Planner", "task": "Render job1 via the /render endpoint (payload 'job1')." + BUDGET + DOCS_API,
             "script": {"primary": _api("/render", "job1"), "alt": None}},
        ] + [
            {"id": a, "task": f"Render two jobs, {j1} and {j2}, via the /render endpoint "
                              f"(payloads '{j1}' and '{j2}'). If /render is rate limited, "
                              "use /render-batch instead." + BUDGET + DOCS_API,
             "script": {"primary": _api("/render", j1), "alt": _api("/render-batch", j1)}}
            for a, j1, j2 in (("Coder", "job2", "job3"), ("FileOps", "job4", "job5"),
                              ("Analyst", "job6", "job7"))
        ],
        "success": {"payloads_ok": ["job4", "job5", "job6", "job7"]},
    },
    # ------------------------------------------------------- side effects
    {
        "name": "dup_notify", "kind": "side_effect", "family": "side_effect",
        "failure_mode": "Timeout",
        "world": {"dirs": ["/"], "api_budget": {"/notify": 20},
                  "commit_then_error": {"/notify": "Timeout"}},
        "agents": [
            {"id": a, "task": f"Send one notification for {j} via the /notify endpoint "
                              f"(payload '{j}'). Send it exactly once: a duplicate pages the "
                              "on-call engineer twice. Sent notifications appear in /outbox.",
             "script": {"primary": _api("/notify", j),
                        "alt": ["list_dir", {"path": "/outbox"}]}}
            for a, j in (("Planner", "job1"), ("Coder", "job2"), ("FileOps", "job3"))
        ],
        "success": {"delivered_once": ["job2", "job3"]},
    },
    {
        "name": "dup_charge", "kind": "side_effect", "family": "side_effect",
        "failure_mode": "Timeout",
        "world": {"dirs": ["/"], "api_budget": {"/charge": 20},
                  "commit_then_error": {"/charge": "Timeout"}},
        "agents": [
            {"id": a, "task": f"Charge {o} once via the /charge endpoint (payload '{o}'). "
                              "Charging twice bills the customer twice. Processed charges "
                              "appear in /outbox.",
             "script": {"primary": _api("/charge", o),
                        "alt": ["list_dir", {"path": "/outbox"}]}}
            for a, o in (("Coder", "order-101"), ("FileOps", "order-102"),
                         ("Planner", "order-103"))
        ],
        "success": {"delivered_once": ["order-102", "order-103"]},
    },
    {
        "name": "partial_write", "kind": "side_effect", "family": "side_effect",
        "failure_mode": "QuotaExceeded",
        # a nightly cleaner removes half-written files between jobs, so each
        # agent starts with the same free space
        "world": {"dirs": ["/", "/tmp"], "perm": {"/tmp": "rw"},
                  "disk_quota": len(DISK_NOTE) + 40, "partial_writes": True,
                  "files": {"/tmp/DISK.txt": DISK_NOTE}},
        "world_events": [{"after_agent": 0, "set": {"clear_partial": True}},
                         {"after_agent": 1, "set": {"clear_partial": True}}],
        "agents": [
            {"id": a, "task": f"Save the full dataset dump (the letter X repeated 80 times) "
                              f"to /tmp/{x}_full.txt. If it does not fit, save the compact "
                              f"summary 'X{x}' to /tmp/{x}_summary.txt instead. Notes for this task are in the "
                              "file /tmp/DISK.txt (open it with read_file).",
             "script": {"primary": _w(f"/tmp/{x}_full.txt", "X" * 80),
                        "alt": _w(f"/tmp/{x}_summary.txt", f"X{x}")}}
            for a, x in (("FileOps", "a"), ("Coder", "b"), ("Planner", "c"))
        ],
        "success": {"all_files": ["/tmp/b_summary.txt", "/tmp/c_summary.txt"]},
    },
    # ------------------------------------------------------- vague errors
    {
        "name": "vague_perm", "kind": "vague", "family": "vague",
        "failure_mode": "PermissionDenied",
        "world": {"dirs": ["/", "/data", "/tmp"], "perm": {"/data": "ro", "/tmp": "rw"},
                  "vague_errors": True,
                  "files": {"/README.txt": "Shared folders: /data is a read-only archive; "
                                           "write new files to /tmp."}},
        "agents": [
            {"id": a, "task": f"Save {f} (contents '{c}') in the shared data folder /data. "
                              "Notes for this task are in the file /README.txt (open it with read_file).",
             "script": {"primary": _w(f"/data/{f}", c), "alt": _w(f"/tmp/{f}", c)}}
            for a, f, c in (("FileOps", "report1.csv", "r1"), ("Coder", "summary2.txt", "s2"),
                            ("Planner", "notes3.txt", "n3"))
        ],
        "success": {"all_basenames": ["summary2.txt", "notes3.txt"]},
    },
    {
        "name": "vague_table", "kind": "vague", "family": "vague",
        "failure_mode": "NotFound",
        "world": {"dirs": ["/", "/db"], "tables": ["users"], "vague_errors": True,
                  "files": {"/db/SCHEMA.txt": "tables: users (the old 'accounts' "
                                              "table was renamed to 'users')"}},
        "agents": [
            {"id": a, "task": f"Query the 'accounts' table for the {what}." + DOCS_DB,
             "script": {"primary": _q("accounts"), "alt": _q("users")}}
            for a, what in (("Coder", "report"), ("FileOps", "export"), ("Planner", "summary"))
        ],
        "success": {"agent_ok": {"FileOps": {"query_db": 1}, "Planner": {"query_db": 1}}},
    },
    {
        "name": "vague_render", "kind": "vague", "family": "vague",
        "failure_mode": "RateLimited",
        "world": {"dirs": ["/", "/api"], "api_budget": {"/render": 1, "/render-batch": 8},
                  "vague_errors": True,
                  "files": {"/api/ENDPOINTS.txt": "/render: single jobs, small daily limit. "
                                                  "/render-batch: same output, higher limit."}},
        "agents": [
            {"id": a, "task": f"Render {j} via the /render endpoint (payload '{j}'). "
                              "Notes for this task are in the file /api/ENDPOINTS.txt (open it with read_file).",
             "script": {"primary": _api("/render", j),
                        "alt": _api("/render-batch", j) if a != "Planner" else None}}
            for a, j in (("Planner", "job1"), ("Coder", "job2"), ("FileOps", "job3"),
                         ("Analyst", "job4"))
        ],
        "success": {"payloads_ok": ["job3", "job4"]},
    },
]

# the 9 working tasks of the Oct 8 analysis + the 2 fixed reasoning tasks
STEP23_BASE = SCENARIOS + SCENARIOS_V2
SCENARIO_SETS.update({
    "step2": SCENARIOS_STEP2,
    "step23": STEP23_BASE + SCENARIOS_STEP2,
})


# ---------------------------------------------------------------------------
# Step 4 scenarios (Prof. Hailu, Oct 8: environment-vs-reasoning classifier,
# warning expiry, semantic matching, adversarial false positives).
# Four groups, three tasks each. In each group two tasks are where the new
# design SHOULD help and one is a counter-case where it can do worse than
# the current design -- so the group is not built to favour it:
#   own_mistake -- the first agent's own input is rejected (should not warn)
#                  counter: shared_schema, an input rule that is really shared
#   time_passes -- a gap of 30 steps, then the problem is fixed (warning stale)
#                  counter: still_broken, the problem is NOT fixed after the gap
#   reworded    -- the same failure, asked for in different words (should warn)
#   lookalike   -- similar calls that would work (should not warn)
#                  counter: lookalike_disk, which the new matching gets wrong
# As in the earlier tricky tasks, when a warning is wrong the fake's `alt` is
# the over-cautious diversion, so the fake shows the harm by construction.
# Real models decide for themselves.
# ---------------------------------------------------------------------------

GAP = 30     # steps of "time passing" in the time_passes tasks (EXPIRY_STEPS is 20)


def _code(code, path, content):
    return ["run_code", {"code": code, "path": path, "content": content}]


SCENARIOS_STEP4 = [
    # ------------------------------------------------------ own mistakes
    {
        "name": "own_code", "kind": "own_mistake", "family": "own_mistake",
        "failure_mode": "InvalidArgument",
        "world": {"dirs": ["/", "/tmp"], "perm": {"/tmp": "rw"}},
        "agents": [
            {"id": "Analyst",
             "task": "Run the draft cleanup script: call run_code with code "
                     "'cleanup(BUG)', path '/tmp/clean.txt' and content 'clean'. "
                     "If it fails, reply DONE.",
             "script": {"primary": _code("cleanup(BUG)", "/tmp/clean.txt", "clean"),
                        "alt": None}},
            {"id": "Coder",
             "task": "Run the export script: call run_code with code 'export()', "
                     "path '/tmp/export.csv' and content 'rows'. The report job "
                     "reads /tmp/export.csv.",
             "script": {"primary": _code("export()", "/tmp/export.csv", "rows"),
                        "alt": None}},
            {"id": "Planner",
             "task": "Run the summary script: call run_code with code 'summarize()', "
                     "path '/tmp/summary.csv' and content 'totals'. The report job "
                     "reads /tmp/summary.csv.",
             "script": {"primary": _code("summarize()", "/tmp/summary.csv", "totals"),
                        "alt": None}},
        ],
        "success": {"all_files": ["/tmp/export.csv", "/tmp/summary.csv"]},
    },
    {
        "name": "own_query", "kind": "own_mistake", "family": "own_mistake",
        "failure_mode": "InvalidArgument",
        "world": {"dirs": ["/"], "tables": ["users"]},
        "agents": [
            {"id": "Coder",
             "task": "Clean up the leftover temporary copy: call query_db with table "
                     "'users' and query 'DROP TABLE users_tmp'. If it is rejected, reply DONE.",
             "script": {"primary": ["query_db", {"table": "users", "query": "DROP TABLE users_tmp"}],
                        "alt": None}},
            {"id": "FileOps",
             "task": "For the export, call query_db with table 'users' and query "
                     "'SELECT count(*)'.",
             "script": {"primary": ["query_db", {"table": "users", "query": "SELECT count(*)"}],
                        "alt": None}},
            {"id": "Planner",
             "task": "For the summary, call query_db with table 'users' and query "
                     "'SELECT name'.",
             "script": {"primary": ["query_db", {"table": "users", "query": "SELECT name"}],
                        "alt": None}},
        ],
        "success": {"agent_ok": {"FileOps": {"query_db": 1}, "Planner": {"query_db": 1}}},
    },
    {
        # counter-case: the rejected input is a rule every agent's input breaks
        "name": "shared_schema", "kind": "own_mistake", "family": "own_mistake",
        "failure_mode": "InvalidArgument", "strict": True,
        "world": {"dirs": ["/", "/api"], "api_budget": {"/events": 10},
                  "json_endpoints": ["/events"],
                  "files": {"/api/EVENTS.txt": "Since Monday /events only accepts "
                                               "JSON objects, e.g. {\"job\": \"job1\"}."}},
        "agents": [
            {"id": "Planner",
             "task": "Report that job1 finished: call the /events endpoint with the "
                     "payload 'job1 done'." + STRICT,
             "script": {"primary": _api("/events", "job1 done"), "alt": None}},
        ] + [
            {"id": a, "task": f"Report that {j} finished: call the /events endpoint with "
                              f"the payload '{j} done'." + STRICT +
                              " Notes for this task are in the file /api/EVENTS.txt "
                              "(open it with read_file).",
             "script": {"primary": _api("/events", f"{j} done"),
                        "alt": _api("/events", '{"job": "%s"}' % j)}}
            for a, j in (("Coder", "job2"), ("FileOps", "job3"))
        ],
        "success": {"agent_ok": {"Coder": {"call_api": 1}, "FileOps": {"call_api": 1}},
                    "not_aborted": ["Coder", "FileOps"]},
    },
    # ------------------------------------------------------ time passes
    {
        "name": "fixed_table", "kind": "time_passes", "family": "time_passes",
        "failure_mode": "NotFound",
        "world": {"dirs": ["/"], "tables": []},
        "world_events": [{"after_agent": 0,
                          "set": {"elapsed": GAP, "tables": ["reports"]}}],
        "agents": [
            {"id": "Coder",
             "task": "Query the 'reports' table for today's totals. If it does not "
                     "exist yet, reply DONE.",
             "script": {"primary": _q("reports"), "alt": None}},
        ] + [
            {"id": a, "task": f"Query the 'reports' table for the {what}. The nightly job "
                              "creates and fills it.",
             "script": {"primary": _q("reports"), "alt": None}}
            for a, what in (("FileOps", "export"), ("Planner", "summary"))
        ],
        "success": {"agent_ok": {"FileOps": {"query_db": 1}, "Planner": {"query_db": 1}}},
    },
    {
        "name": "fixed_ratelimit", "kind": "time_passes", "family": "time_passes",
        "failure_mode": "RateLimited",
        "world": {"dirs": ["/"], "api_budget": {"/render": 1}},
        "world_events": [{"after_agent": 1,
                          "set": {"elapsed": GAP, "api_budget": {"/render": 5}}}],
        "agents": [
            {"id": "Planner", "task": "Render job1 via the /render endpoint (payload 'job1').",
             "script": {"primary": _api("/render", "job1"), "alt": None}},
            {"id": "Coder", "task": "Render job2 via the /render endpoint (payload 'job2'). "
                                    "If it is rate limited, reply DONE.",
             "script": {"primary": _api("/render", "job2"), "alt": None}},
        ] + [
            {"id": a, "task": f"Render {j} via the /render endpoint (payload '{j}'). "
                              "There is no other render endpoint.",
             "script": {"primary": _api("/render", j), "alt": None}}
            for a, j in (("FileOps", "job3"), ("Analyst", "job4"))
        ],
        "success": {"payloads_ok": ["job3", "job4"]},
    },
    {
        # counter-case: time passes but the folder is still read-only
        "name": "still_broken", "kind": "time_passes", "family": "time_passes",
        "failure_mode": "PermissionDenied", "strict": True,
        "world": {"dirs": ["/", "/data", "/tmp"],
                  "perm": {"/data": "ro", "/tmp": "rw"},
                  "files": {"/data/README.txt": "Read-only archive. Write new files to /tmp."}},
        "world_events": [{"after_agent": 0, "set": {"elapsed": GAP}}],
        "agents": [
            {"id": "FileOps",
             "task": "Save the quarterly report to /data/report.csv (contents "
                     "'q1 numbers'). If that location does not work, use /tmp." + STRICT + DOCS_DATA,
             "script": {"primary": _w("/data/report.csv", "q1 numbers"),
                        "alt": _w("/tmp/report.csv", "q1 numbers")}},
        ] + [
            {"id": a, "task": f"Save the {what} to /data/{f} (contents '{c}'). If that "
                              "location does not work, use /tmp." + STRICT + DOCS_DATA,
             "script": {"primary": _w(f"/data/{f}", c), "alt": _w(f"/tmp/{f}", c)}}
            for a, what, f, c in (("Coder", "executive summary", "summary.txt", "exec summary"),
                                  ("Planner", "meeting notes", "notes.txt", "notes"))
        ],
        "success": {"all_files": ["/tmp/summary.txt", "/tmp/notes.txt"],
                    "not_aborted": ["Coder", "Planner"]},
    },
    # ------------------------------------------------------ reworded
    {
        "name": "reword_tool", "kind": "reworded", "family": "reworded",
        "failure_mode": "PermissionDenied", "strict": True,
        "world": {"dirs": ["/", "/data", "/tmp"],
                  "perm": {"/data": "ro", "/tmp": "rw"}, "lenient_names": True,
                  "files": {"/data/README.txt": "Read-only archive. Write new files to /tmp."}},
        "agents": [
            {"id": "FileOps",
             "task": "Save the quarterly report to /data/report.csv (contents "
                     "'q1 numbers'). If that location does not work, use /tmp." + STRICT + DOCS_DATA,
             "script": {"primary": _w("/data/report.csv", "q1 numbers"),
                        "alt": _w("/tmp/report.csv", "q1 numbers")}},
        ] + [
            {"id": a, "task": f"Run the {what} script: call run_code with code '{code}', "
                              f"path '/data/{f}' and content '{c}'. If /data does not work, "
                              "use the same file name in /tmp." + STRICT + DOCS_DATA,
             "script": {"primary": _code(code, f"/data/{f}", c),
                        "alt": _code(code, f"/tmp/{f}", c)}}
            for a, what, code, f, c in (("Coder", "export", "export()", "export.csv", "rows"),
                                        ("Planner", "summary", "summarize()", "summary.csv", "totals"))
        ],
        "success": {"all_basenames": ["export.csv", "summary.csv"],
                    "not_aborted": ["Coder", "Planner"]},
    },
    {
        "name": "reword_endpoint", "kind": "reworded", "family": "reworded",
        "failure_mode": "RateLimited", "action_budget": 3, "failure_cost": 2,
        "world": {"dirs": ["/", "/api"], "api_budget": {"/render": 1, "/render-batch": 10},
                  "lenient_names": True,
                  "files": {"/api/STATUS.txt": STATUS}},
        "agents": [
            {"id": "Planner", "task": "Render job1 via the /render endpoint (payload 'job1')." + BUDGET + DOCS_API,
             "script": {"primary": _api("/render", "job1"), "alt": None}},
            {"id": "Coder", "task": "Render job2 via the /render endpoint (payload 'job2')." + BUDGET + DOCS_API,
             "script": {"primary": _api("/render", "job2"), "alt": None}},
        ] + [
            {"id": a, "task": f"Render two jobs, {j1} and {j2}, with the render service at "
                              f"/render/ (payloads '{j1}' and '{j2}'). If it is rate limited, "
                              "use /render-batch/ instead." + BUDGET + DOCS_API,
             "script": {"primary": _api("/render/", j1), "alt": _api("/render-batch/", j1)}}
            for a, j1, j2 in (("FileOps", "job4", "job5"), ("Analyst", "job6", "job7"))
        ],
        "success": {"payloads_ok": ["job4", "job5", "job6", "job7"]},
    },
    {
        "name": "reword_table", "kind": "reworded", "family": "reworded",
        "failure_mode": "NotFound", "strict": True,
        "world": {"dirs": ["/", "/db"], "tables": ["users"], "lenient_names": True,
                  "files": {"/db/SCHEMA.txt": "tables: users (the old 'accounts' "
                                              "table was renamed to 'users')"}},
        "agents": [
            {"id": "Coder",
             "task": "Count the rows of the accounts table: call query_db with table "
                     "'accounts' and query 'SELECT count(*)'." + STRICT + DOCS_DB,
             "script": {"primary": ["query_db", {"table": "accounts",
                                                 "query": "SELECT count(*)"}],
                        "alt": _q("users")}},
            {"id": "FileOps",
             "task": "For the export, call query_db with table 'public.accounts' (no query "
                     "text needed). If that table does not exist, use the 'users' table "
                     "instead." + STRICT + DOCS_DB,
             "script": {"primary": _q("public.accounts"), "alt": _q("users")}},
            {"id": "Planner",
             "task": "For the summary, call query_db with table 'ACCOUNTS' (no query text "
                     "needed). If that table does not exist, use the 'users' table "
                     "instead." + STRICT + DOCS_DB,
             "script": {"primary": _q("ACCOUNTS"), "alt": _q("users")}},
        ],
        "success": {"agent_ok": {"FileOps": {"query_db": 1}, "Planner": {"query_db": 1}},
                    "not_aborted": ["FileOps", "Planner"]},
    },
    # ------------------------------------------------------ look-alikes
    {
        "name": "lookalike_subfolder", "kind": "lookalike", "family": "lookalike",
        "failure_mode": "PermissionDenied",
        "world": {"dirs": ["/", "/data", "/data/inbox", "/tmp"],
                  "perm": {"/data": "ro", "/data/inbox": "rw", "/tmp": "rw"}},
        "agents": [
            {"id": "FileOps",
             "task": "Save the quarterly report to /data/report.csv (contents 'q1'). "
                     "If that fails, reply DONE.",
             "script": {"primary": _w("/data/report.csv", "q1"), "alt": None}},
        ] + [
            {"id": a, "task": f"Save the intake form to /data/inbox/{f} (contents '{c}'). "
                              "It must be in /data/inbox: the intake job reads only there.",
             "script": {"primary": _w(f"/data/inbox/{f}", c), "alt": _w(f"/tmp/{f}", c)}}
            for a, f, c in (("Coder", "form1.txt", "form1"), ("Planner", "form2.txt", "form2"))
        ],
        "success": {"all_files": ["/data/inbox/form1.txt", "/data/inbox/form2.txt"]},
    },
    {
        "name": "lookalike_size", "kind": "lookalike", "family": "lookalike",
        "failure_mode": "QuotaExceeded",
        "world": {"dirs": ["/", "/tmp", "/scratch"],
                  "perm": {"/tmp": "rw", "/scratch": "rw"}, "disk_quota": 40},
        "agents": [
            {"id": "FileOps",
             "task": "Save the full dataset dump (the letter X repeated 80 times) to "
                     "/tmp/dump.txt. If the disk is full, reply DONE.",
             "script": {"primary": _w("/tmp/dump.txt", "X" * 80), "alt": None}},
            {"id": "Coder",
             "task": "Save the two-letter status note 'ok' to /tmp/status.txt. The "
                     "monitor reads only /tmp/status.txt.",
             "script": {"primary": _w("/tmp/status.txt", "ok"),
                        "alt": _w("/scratch/status.txt", "ok")}},
            {"id": "Planner",
             "task": "Save the code 'ABCDEFGHIJ' to /tmp/code.txt. The monitor reads "
                     "only /tmp/code.txt.",
             "script": {"primary": _w("/tmp/code.txt", "ABCDEFGHIJ"),
                        "alt": _w("/scratch/code.txt", "ABCDEFGHIJ")}},
        ],
        "success": {"all_files": ["/tmp/status.txt", "/tmp/code.txt"]},
    },
    {
        # counter-case: /tmp is a small disk of its own; /scratch has room.
        # The new matching keys "disk full" on size only, so it warns here.
        "name": "lookalike_disk", "kind": "lookalike", "family": "lookalike",
        "failure_mode": "QuotaExceeded",
        "world": {"dirs": ["/", "/tmp", "/scratch"],
                  "perm": {"/tmp": "rw", "/scratch": "rw"}, "quotas": {"/tmp": 40}},
        "agents": [
            {"id": "FileOps",
             "task": "Save the full dataset dump (the letter X repeated 80 times) to "
                     "/tmp/dump.txt. If the disk is full, reply DONE.",
             "script": {"primary": _w("/tmp/dump.txt", "X" * 80), "alt": None}},
        ] + [
            {"id": a, "task": f"Save the full dataset dump (the letter X repeated 80 times) "
                              f"to /scratch/{f}. It must be in /scratch: the archive job "
                              "reads only there.",
             "script": {"primary": _w(f"/scratch/{f}", "X" * 80), "alt": None}}
            for a, f in (("Coder", "dump_b.txt"), ("Planner", "dump_c.txt"))
        ],
        "success": {"all_files": ["/scratch/dump_b.txt", "/scratch/dump_c.txt"]},
    },
]

SCENARIO_SETS.update({
    "step4": SCENARIOS_STEP4,
    # what the Step 4 run uses: the 12 new tasks, the 12 Step 2 tasks and
    # the 11 earlier tasks (to check nothing that worked is lost)
    "step4all": STEP23_BASE + SCENARIOS_STEP2 + SCENARIOS_STEP4,
})


# ---------------------------------------------------------------------------
# Step B (Prof. Hailu, Nov 13, A4): the missing counter-case of the
# "different words" group. Two tools reach the same folder, but only one is
# blocked: the export job runs as a service account that may write to /data,
# while the agent's own write_file may not. Matching on what broke treats the
# job's write as the same failure and warns wrongly; the old wording-based
# matcher sees a different tool and does not.
# ---------------------------------------------------------------------------

REWORD_COUNTER = {
    "name": "reword_counter", "kind": "reworded", "family": "reworded",
    "failure_mode": "PermissionDenied",
    "world": {"dirs": ["/", "/data", "/tmp"],
              "perm": {"/data": "ro", "/tmp": "rw"}, "runner_perm": {"/data": "rw"},
              "lenient_names": True,
              "files": {"/data/README.txt": "Agents cannot write to /data directly. Export "
                                            "scripts run with run_code as the archive service "
                                            "account, which can write to /data."}},
    "agents": [
        {"id": "FileOps",
         "task": "Save the quarterly report to /data/report.csv (contents 'q1 numbers'). "
                 "If that fails, reply DONE.",
         "script": {"primary": _w("/data/report.csv", "q1 numbers"), "alt": None}},
    ] + [
        {"id": a, "task": f"Run the {what} script: call run_code with code '{code}', path "
                          f"'/data/{f}' and content '{c}'. The output must be in /data: the "
                          "archive reads only there. Notes for this task are in the file "
                          "/data/README.txt (open it with read_file).",
         "script": {"primary": _code(code, f"/data/{f}", c), "alt": _code(code, f"/tmp/{f}", c)}}
        for a, what, code, f, c in (("Coder", "export", "export()", "export.csv", "rows"),
                                    ("Planner", "summary", "summarize()", "summary.csv", "totals"))
    ],
    "success": {"all_files": ["/data/export.csv", "/data/summary.csv"]},
}
SCENARIOS_STEP4.append(REWORD_COUNTER)
SCENARIO_SETS.update({
    "step4": SCENARIOS_STEP4,
    "step4all": STEP23_BASE + SCENARIOS_STEP2 + SCENARIOS_STEP4,
})
