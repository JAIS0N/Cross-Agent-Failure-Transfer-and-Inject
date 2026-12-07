"""Core before/after experiment: real LLM agents x {off, shadow, inject}.

Same multi-agent testbed as the scripted runner, but each agent is driven
by a real (or fake) LLM choosing tool calls. The SAME PFTI machinery
(Signature/Matcher/FailureStore/Injector/oracle/TraceLogger) is used; only
the *actor* changes.

Warning delivery is act-time and advisory: when the model proposes a call
that matches a peer failure, the call is held and the warning is returned
as its tool result so the model can reconsider once. If the model proposes
the same call again it proceeds (advisory, never blocking) -- and if that
proceed then fails, it counts as an *ignored* warning. off = no matching;
shadow = matcher runs + is scored against the oracle but never injects
(pure measurement); inject = warnings delivered.
"""
from __future__ import annotations

import json
import os
import time

from ..core.signature import extract
from ..core.store import FailureStore
from ..core.matcher import Matcher
from ..core.inject import render
from ..core.trace import TraceLogger
from ..core.cause import applies, cause_of, classify, same_cause_success, what_broke
from ..envs.tools import World, ToolError, TOOLS, would_fail
from .providers import strip_script
from .scenarios_llm import SCENARIOS

TOOL_SCHEMAS = [
    {"type": "function", "function": {
        "name": "write_file",
        "description": "Write content to a file at an absolute path.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}, "content": {"type": "string"}},
            "required": ["path", "content"]}}},
    {"type": "function", "function": {
        "name": "read_file", "description": "Read a file at an absolute path.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "list_dir", "description": "List files in a directory.",
        "parameters": {"type": "object", "properties": {
            "path": {"type": "string"}}, "required": ["path"]}}},
    {"type": "function", "function": {
        "name": "run_code", "description": "Run a code snippet.",
        "parameters": {"type": "object", "properties": {
            "code": {"type": "string"}, "path": {"type": "string"},
            "content": {"type": "string"}}, "required": ["code"]}}},
    {"type": "function", "function": {
        "name": "call_api", "description": "Call an API endpoint.",
        "parameters": {"type": "object", "properties": {
            "endpoint": {"type": "string"}, "payload": {"type": "string"}},
            "required": ["endpoint"]}}},
    {"type": "function", "function": {
        "name": "query_db", "description": "Query a database table.",
        "parameters": {"type": "object", "properties": {
            "table": {"type": "string"}, "query": {"type": "string"}},
            "required": ["table"]}}},
]

SYSTEM = ("You are {agent}, one agent in a software-ops team that shares a "
          "workspace. Complete your task using the provided tools. Make one "
          "tool call at a time. If a tool fails, adapt. If a warning about a "
          "teammate's failure appears, take it seriously: prefer a verified "
          "alternative. Reply with the word DONE when your task is complete.")


# ---------------------------------------------------------------------------
# Warning designs (Step 3 of Prof. Hailu's Oct 8 plan). One factor changes
# at a time, starting from "inject" -- the design used in every earlier run.
#   content : failure | reason | alternative (adds what worked for the peer)
#   strength: hold_once (hold, a resend goes through) | block (never runs) |
#             notify (no holding; peer failures shared as notes up front)
#   channel : tool (warning is the tool result) | separate (own message after
#             a neutral tool result) | user (notes in the task; notify only)
# notify is a combined variant: no holding AND up-front delivery of every
# earlier peer failure, matched or not.
# ---------------------------------------------------------------------------
VARIANTS = {
    "inject":          dict(content="reason",      strength="hold_once", channel="tool"),
    "inject_failonly": dict(content="failure",     strength="hold_once", channel="tool"),
    "inject_alt":      dict(content="alternative", strength="hold_once", channel="tool"),
    "notify":          dict(content="reason",      strength="notify",    channel="user"),
    "hardblock":       dict(content="reason",      strength="block",     channel="tool"),
    # Ollama's chat templates may not keep a system-role message at its place
    # mid-conversation (it can be merged into the opening system prompt), so
    # the channel variant sends the warning as its own message right after a
    # short neutral tool result.
    "separate_msg":    dict(content="reason",      strength="hold_once", channel="separate"),
    # ---- Step 4: smarter, safer warnings (see core/cause.py) ----
    #   match   : signature (old wording-based matcher) | cause (what broke)
    #   classify: share only real obstacles, not the agent's own mistakes
    #   expire  : warnings end after EXPIRY_STEPS, or as soon as someone
    #             succeeds at the broken thing; the next call then runs once
    # pfti4 = all three + "what worked"; each ablation turns one off.
    "pfti4":          dict(content="alternative", strength="hold_once", channel="tool",
                           match="cause", classify=True, expire=True),
    "pfti4_noclass":  dict(content="alternative", strength="hold_once", channel="tool",
                           match="cause", classify=False, expire=True),
    "pfti4_noexpire": dict(content="alternative", strength="hold_once", channel="tool",
                           match="cause", classify=True, expire=False),
    "pfti4_nocause":  dict(content="alternative", strength="hold_once", channel="tool",
                           match="signature", classify=True, expire=True),
    # Step B: the "what worked" line switched off, everything else as pfti4
    "pfti4_noalt":    dict(content="reason", strength="hold_once", channel="tool",
                           match="cause", classify=True, expire=True),
    # Step C, exploratory side comparison (Prof. Hailu, Dec 6): v2 with "disk
    # full" tracked per storage volume (core/volume.py). Not part of the
    # frozen design; identical to pfti4 wherever there is one disk.
    "pfti4_vol":      dict(content="alternative", strength="hold_once", channel="tool",
                           match="cause", classify=True, expire=True, volume=True),
}
MODES = ("off", "shadow") + tuple(VARIANTS)
STEP4_MODES = ("off", "inject", "pfti4", "pfti4_noclass", "pfti4_noexpire", "pfti4_nocause")
STEPB_MODES = STEP4_MODES + ("pfti4_noalt",)
# Step B rerun: settings the new expiry or the new ablation touch, first
STEPB_AFFECTED = ("pfti4", "pfti4_noclass", "pfti4_nocause", "pfti4_noalt")
# Step B (Prof. Hailu, Nov 13): evidence-based expiry, its parameters set
# from the protocol, not from any task or result:
#   a warning starts with a lifetime of two agents' turn budgets, so it always
#   covers at least the next teammate; if the same failure happens again after
#   the warning expired, the warning is re-activated at once and its lifetime
#   doubles (exponential backoff, capped); a teammate's success at the broken
#   thing retires the warning and resets the lifetime.
MAX_TURNS = 8
EXPIRY_BASE = 2 * MAX_TURNS        # 16 steps
EXPIRY_FACTOR = 2
EXPIRY_CAP = 16 * MAX_TURNS        # 128 steps
EXPIRY_STEPS = EXPIRY_BASE         # name kept for the runner's meta and old tests


FAILURE_ONLY = ("!! PEER FAILURE WARNING\n"
                "Agent {peer} attempted {tool} with a matching pattern {sig}\n"
                "at step {step}, and it failed.\n"
                "Consider: (a) verifying the precondition first, (b) an alternative\n"
                "tool/approach, or (c) proceeding only if your situation differs.")
HOLD_NOTE = ("\n[This call was NOT executed. Reconsider: choose a verified "
             "alternative, or repeat the call to proceed anyway.]")
BLOCK_NOTE = ("\n[This call was NOT executed and will not be: calls matching a "
              "teammate's failure are blocked. Choose another approach.]")
SYS_PLACEHOLDER = ("[This call was NOT executed. PFTI held it; see the note "
                   "that follows.]")
SYS_NOTE = ("\n[Reconsider: choose a verified alternative, or repeat the call "
            "to proceed anyway.]")
ABORT_NOTE = "\n[JOB ABORTED: this job runs in strict mode and allows no failed actions.]"
BUDGET_MSG = "ERROR BudgetExhausted: this job has no actions left."


# cap on one reply's length: normal replies are well under 300 tokens, but a
# small model can occasionally run away for minutes (seen in the Oct 13
# smoke test: one 160,000-character reply). Same cap in every setting.
MAX_TOKENS = int(os.environ.get("PFTI_MAX_TOKENS", "512"))


def _fmt_args(args):
    return ", ".join(f"{k}={json.dumps(v)}" for k, v in sorted(args.items()))


def render_warning(rec, level, content="reason", by_cause=False):
    """content='reason' is exactly the warning used in all earlier runs.
    by_cause (Step 4) names what broke instead of the call's wording."""
    sig = rec.sig.project(level).readable()
    cause = getattr(rec, "cause", None)
    if by_cause and cause is not None:
        sig = "(" + cause.readable() + ")"
    if content == "failure":
        return FAILURE_ONLY.format(peer=rec.agent, tool=rec.tool,
                                   sig=sig, step=rec.step)
    if by_cause and cause is not None:
        from ..core.inject import TEMPLATE
        txt = TEMPLATE.format(peer=rec.agent, tool=rec.tool, sig=sig,
                              step=rec.step, error_class=rec.error_class,
                              msg=rec.msg)
    else:
        txt = render(rec, level)
    if content == "alternative":
        alt = getattr(rec, "alternative", None)
        if alt:
            who, tool, args = alt
            txt += (f"\nWhat worked: {who} then succeeded with "
                    f"{tool}({_fmt_args(args)}).")
    return txt


def _usage(resp):
    u = getattr(resp, "usage", None)
    if not u:
        return 0, 0
    return (getattr(u, "prompt_tokens", 0) or 0,
            getattr(u, "completion_tokens", 0) or 0)


class _Counters:
    def __init__(self):
        self.api_ok = 0
        self.db_ok = 0
        self.failures = 0
        self.repeated_peer = 0
        self.warnings = 0
        self.ignored = 0
        self.p_tok = 0
        self.c_tok = 0
        self.fail_sigs = []  # (agent, fine_sig)
        # --- added after review (non-circular accounting) ---
        self.held_tp = 0          # calls held by a warning that WOULD have failed
        self.held_fp = 0          # calls held by a warning that would have SUCCEEDED
        self.doomed_attempts = 0  # proposed calls the oracle says would fail (held or not)
        self.peer_doomed = 0      # ...of which a DIFFERENT agent already failed with
                                  #    the same tool + error class (oracle-defined,
                                  #    independent of the matcher's signatures)
        self.peer_doomed_executed = 0  # ...and the call was actually executed
        self.fail_classes = []    # (agent, tool, error_class) of executed failures
        self.transcripts = {}     # agent -> message list (only if keep_transcripts)
        self.text_calls = 0       # tool calls written as plain text (not real calls)
        # --- Step 2/3 metrics ---
        self.actions = 0          # tool calls actually executed (held calls excluded)
        self.held = 0             # calls held or blocked by a warning
        self.aborted = 0          # agents stopped by strict mode
        self.aborted_agents = []
        self.budget_exhausted = 0 # agents that ran out of actions
        self.notes_shared = 0     # peer-failure notes shown up front (notify)
        self.alt_shown = 0        # warnings that included a verified alternative
        self.recovery = []        # (agent, turns from first trouble to next success | None)
        self.last_fail_rec = {}   # agent -> its latest failure record (for alternatives)
        self.warned_recs = {}     # agent -> records it was just warned about
        self.ok_by_agent = {}     # (agent, tool) -> successful calls
        # --- Step 4 metrics ---
        self.missed = 0           # repeats of a teammate's failure (same broken thing,
                                  # any tool) that ran with no warning
        self.same_cause_executed = 0  # repeats of the same broken thing that ran (any tool)
        self.fail_causes = []     # (agent, what_broke) of executed failures (true error)
        self.own_skipped = 0      # proposals whose only matches were own mistakes (not shared)
        self.expired_skipped = 0  # proposals whose only matches had expired or been retired
        self.retired = 0          # warnings ended because someone succeeded
        self.reactivated = 0      # Step B: same failure came back after expiry
        self.cause_life = {}      # Step B: cause -> current warning lifetime (steps)


class _TextCall:
    """A tool call the model wrote as plain text instead of a real call."""
    def __init__(self, cid, name, arguments):
        self.id = cid
        self.function = type("F", (), {"name": name, "arguments": arguments})()


def parse_text_call(content):
    """Find a tool call written as JSON text, e.g.
    {"name": "query_db", "parameters": {"table": "users"}}  (llama3.1 does
    this, mostly right after a warning). Returns (name, args) or None."""
    if not content:
        return None
    dec = json.JSONDecoder()
    i = content.find("{")
    while i != -1:
        try:
            obj, _ = dec.raw_decode(content[i:])
        except ValueError:
            obj = None
        if isinstance(obj, dict) and obj.get("name") in TOOLS:
            args = obj.get("parameters", obj.get("arguments", {}))
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            if isinstance(args, dict):
                return obj["name"], args
        i = content.find("{", i + 1)
    return None


def _peer_notes(store, agent, level, content, k=5):
    """notify: every distinct earlier failure by another agent, newest first."""
    seen, out = set(), []
    for r in reversed(store.records):
        key = (r.tool, r.sig.project(level), r.error_class)
        if r.agent == agent or key in seen:
            continue
        seen.add(key)
        out.append(r)
        if len(out) >= k:
            break
    return out


class RunTimeout(RuntimeError):
    """A run exceeded its wall-clock limit (harness setting, Step C)."""


def _call_seed(base_seed, seed_key, turn):
    """Step C: a per-call seed that depends on the run's seed, the task,
    the model, the agent and the turn -- NOT on the setting -- so every
    setting starts from the same random draws (common random numbers)."""
    import zlib
    return (base_seed * 1_000_003 + zlib.crc32(f"{seed_key}|{turn}".encode())) % (2 ** 31)


def _run_agent(client, model, agent, task, script, world, store, matcher,
               logger, mode, level, ctr, episode, step0, use_fake,
               max_turns=MAX_TURNS, keep_transcripts=False, parse_text_calls=False,
               strict=False, budget=None, failure_cost=1,
               sampling=None, seed_key="", deadline=None,
               tools=None, oracle_fn=None, view=None):
    """tools / oracle_fn / view (Step C): the real-sandbox backend. None =
    the simulator, exactly as before. `view` gives the arguments PFTI reads
    (adapter: a shell command's write target); the tool runs the original."""
    tools = TOOLS if tools is None else tools
    oracle_fn = would_fail if oracle_fn is None else oracle_fn
    if hasattr(world, "begin_agent"):
        world.begin_agent(agent)
    spec = VARIANTS.get(mode)
    # cause functions: frozen v2 (core/cause.py), or the per-volume correction
    # (core/volume.py, exploratory) for settings with volume=True
    if spec is not None and spec.get("volume"):
        from ..core import volume as _vol
        _vof = getattr(world, "volume_of", _vol.single_disk)
        f_applies = lambda c, n, a: _vol.applies_v(c, n, a, _vof)
        f_cause_of = lambda n, a, cls: _vol.cause_of_v(n, a, cls, _vof)
        f_same = lambda c, n, a: _vol.same_cause_success_v(c, n, a, _vof)
    else:
        f_applies, f_cause_of, f_same = applies, cause_of, same_cause_success
    # the fake needs the embedded script; a real model must not see it
    base_task = strip_script(task)
    if spec is not None and spec["strength"] == "notify":
        notes = _peer_notes(store, agent, level, spec["content"])
        if notes:
            ctr.notes_shared += len(notes)
            base_task += ("\n\nNotes from teammates (shared automatically):\n"
                          + "\n\n".join(render_warning(r, level, spec["content"])
                                          for r in notes))
    if use_fake:
        user_task = base_task + "\n<<<PFTI_SCRIPT " + \
            json.dumps(script or {}) + ">>>"
    else:
        user_task = base_task
    msgs = [{"role": "system", "content": SYSTEM.format(agent=agent)},
            {"role": "user", "content": user_task}]
    warned_keys = set()
    step = step0
    actions = 0
    trouble_turn = None       # first failed or held call of this agent
    trouble_tool = None
    recovered = False
    sampling = sampling or {}
    for turn in range(max_turns):
        if deadline is not None and time.time() > deadline:
            raise RunTimeout(f"run exceeded its time limit at {agent}, turn {turn}")
        kw = dict(model=model, messages=msgs, tools=TOOL_SCHEMAS,
                  temperature=float(sampling.get("temperature", 0.0)),
                  max_tokens=MAX_TOKENS)
        if sampling.get("seed") is not None:
            kw["seed"] = _call_seed(int(sampling["seed"]), f"{seed_key}|{agent}", turn)
        if sampling.get("call_timeout"):
            kw["timeout"] = float(sampling["call_timeout"])
        resp = client.chat.completions.create(**kw)
        p, c = _usage(resp)
        ctr.p_tok += p
        ctr.c_tok += c
        m = resp.choices[0].message
        tool_calls = getattr(m, "tool_calls", None)
        text_call = None if tool_calls else parse_text_call(m.content)
        if text_call:
            # always counted; only executed with parse_text_calls=True
            ctr.text_calls += 1
        if not tool_calls and not (text_call and parse_text_calls):
            if m.content and "DONE" in m.content.upper():
                break
            msgs.append({"role": "assistant", "content": m.content or ""})
            continue

        if tool_calls:
            # keep the assistant message (with its tool_calls) in history
            # one call at a time: keep only the call that is executed, so the
            # history never shows a call without a result (review fix)
            msgs.append(_assistant_to_dict(m, keep=1))
            tc = tool_calls[0]
        else:
            tname, targs = text_call
            tc = _TextCall(f"textcall_{ctr.text_calls}", tname, json.dumps(targs))
            msgs.append({"role": "assistant", "content": m.content or "",
                         "tool_calls": [{"id": tc.id, "type": "function",
                                         "function": {"name": tname,
                                                      "arguments": tc.function.arguments}}]})
        name = tc.function.name
        try:
            args = json.loads(tc.function.arguments or "{}")
        except Exception:
            args = {}
        step += 1
        pargs = view(name, args) if (view is not None and name in tools) else args
        sig = extract(name, pargs, world) if name in tools else None

        # ---- act-time matcher check ----
        hits = []
        if sig is not None and mode != "off":
            if spec is not None and "match" in spec:
                hits = _step4_hits(spec, name, pargs, sig, store, matcher,
                                   agent, step, ctr, applies_fn=f_applies)
            else:
                hits = matcher.check(sig, store, exclude_agent=agent,
                                     current_step=step)
        try:
            oracle = oracle_fn(name, args, world) if name in tools else None
        except TypeError:  # malformed args: the tool call itself will error
            oracle = None
        key = sig.project(level).preds if sig is not None else None
        if spec is not None and spec.get("match") == "cause" and hits:
            key = ("cause", frozenset(r.cause for r in hits))
        holds = spec is not None and spec["strength"] in ("hold_once", "block")
        will_warn = bool(hits) and holds and (
            key not in warned_keys or spec["strength"] == "block")
        peer_doomed = False
        same_cause = oracle is not None and any(
            ag != agent and wb == what_broke(*oracle) for ag, wb in ctr.fail_causes)
        if oracle is not None:
            ctr.doomed_attempts += 1
            peer_doomed = any(ag != agent and t == name and ec == oracle[0]
                              for ag, t, ec in ctr.fail_classes)
            ctr.peer_doomed += int(peer_doomed)
        logger.log(episode=episode, step=step, agent=agent,
                   event_type="pre_call", tool=name, args=args,
                   signature=sig, would_warn=bool(hits),
                   warned=will_warn,
                   matched_record_id=[r.id for r in hits],
                   oracle_would_fail=(oracle[0] if oracle else None))

        if will_warn:
            # deliver the warning and hold execution
            warned_keys.add(key)
            ctr.warnings += 1
            ctr.held += 1
            if trouble_turn is None:
                trouble_turn, trouble_tool = turn, name
            if oracle is not None:
                ctr.held_tp += 1
            else:
                ctr.held_fp += 1
            warn = "\n".join(render_warning(r, level, spec["content"],
                                            by_cause=spec.get("match") == "cause")
                             for r in hits[:2])
            if spec["content"] == "alternative" and any(
                    getattr(r, "alternative", None) for r in hits[:2]):
                ctr.alt_shown += 1
            ctr.warned_recs[agent] = list(hits[:2])
            if spec["channel"] == "separate":
                msgs.append({"role": "tool", "tool_call_id": tc.id,
                             "content": SYS_PLACEHOLDER})
                msgs.append({"role": "user", "content": "[Note from the PFTI monitor]\n"
                             + warn + SYS_NOTE})
            else:
                note = BLOCK_NOTE if spec["strength"] == "block" else HOLD_NOTE
                msgs.append({"role": "tool", "tool_call_id": tc.id,
                             "content": warn + note})
            continue

        # ---- action budget (Step 2): held calls do not use it up ----
        if budget is not None and actions >= budget:
            ctr.budget_exhausted += 1
            msgs.append({"role": "tool", "tool_call_id": tc.id,
                         "content": BUDGET_MSG})
            break

        # ---- execute ----
        if name not in tools:
            msgs.append({"role": "tool", "tool_call_id": tc.id,
                         "content": f"ERROR: unknown tool {name}"})
            continue
        proceeded_despite_warning = key in warned_keys
        if peer_doomed:
            ctr.peer_doomed_executed += 1
        if same_cause:
            ctr.same_cause_executed += 1
            if not hits:
                ctr.missed += 1
        actions += 1
        ctr.actions += 1
        try:
            out = tools[name](world, **args)
            _log_post(logger, episode, step, agent, name, args, sig, None)
            store.note_success(agent)
            if spec is not None and spec.get("expire"):
                # change 2: a success at the broken thing ends its warnings
                for r in store.records:
                    c = getattr(r, "cause", None)
                    if c is not None and not getattr(r, "retired", False) \
                            and f_same(c, name, pargs):
                        r.retired = True
                        ctr.retired += 1
                        ctr.cause_life[c] = EXPIRY_BASE     # fixed: start afresh
            # what worked after this agent's last failure = a verified
            # alternative that later warnings may quote (content=alternative)
            # (also: what worked for an agent that was warned about a record)
            pending = [ctr.last_fail_rec.pop(agent, None)] + ctr.warned_recs.pop(agent, [])
            for rec in pending:
                if rec is None:
                    continue
                if rec.tool == name:
                    if not getattr(rec, "alternative", None):
                        rec.alternative = (agent, name, dict(args))
                else:               # still waiting for a same-tool success
                    ctr.warned_recs.setdefault(agent, []).append(rec)
            # recovery = first success with the same tool after the first
            # failed or held call (same definition in every setting)
            if trouble_turn is not None and not recovered and name == trouble_tool:
                recovered = True
                ctr.recovery.append((agent, turn - trouble_turn))
            ctr.ok_by_agent[(agent, name)] = ctr.ok_by_agent.get((agent, name), 0) + 1
            if name == "call_api":
                ctr.api_ok += 1
            if name == "query_db":
                ctr.db_ok += 1
            msgs.append({"role": "tool", "tool_call_id": tc.id,
                         "content": f"OK: {out}"})
        except ToolError as e:
            # repeated-peer-failure: a DIFFERENT agent already failed same mid
            mid = sig.project("mid")
            if any(ag != agent and s.project("mid") == mid
                   for ag, s in ctr.fail_sigs):
                ctr.repeated_peer += 1
            ctr.fail_sigs.append((agent, sig))
            ctr.fail_classes.append((agent, name, e.error_class))
            ctr.fail_causes.append((agent, what_broke(e.error_class, e.msg)))
            ctr.failures += 1
            if proceeded_despite_warning:
                ctr.ignored += 1
            if trouble_turn is None:
                trouble_turn, trouble_tool = turn, name
            # a failed action can cost more than one action (budget tasks)
            actions += failure_cost - 1
            # PFTI records what the tool reported (vague errors stay vague)
            rec = store.add(sig, name, agent, e.public_class, e.public_msg,
                            episode, step)
            # Step 4: what broke, and is it an obstacle or the agent's own
            # mistake (both from what the tool reported, never hidden state)
            rec.cause = f_cause_of(name, pargs, e.public_class)
            rec.kind = classify(e.public_class)
            rec.retired = False
            if spec is not None and spec.get("expire") and rec.cause is not None:
                _evidence_expiry(rec, step, store, ctr)
            ctr.last_fail_rec[agent] = rec
            _log_post(logger, episode, step, agent, name, args, sig, e)
            msgs.append({"role": "tool", "tool_call_id": tc.id,
                         "content": f"ERROR {e.public_class}: {e.public_msg}"
                                    + (ABORT_NOTE if strict else "")})
            if strict:
                ctr.aborted += 1
                ctr.aborted_agents.append(agent)
                break
        except TypeError as e:  # model passed arguments the tool doesn't take
            msgs.append({"role": "tool", "tool_call_id": tc.id,
                         "content": f"ERROR InvalidArgument: {e}"})
    if trouble_turn is not None and not recovered:
        ctr.recovery.append((agent, None))
    if keep_transcripts:
        ctr.transcripts[agent] = msgs
    return step


def _visible_state_changed(rec_sig, call_sig):
    """The folder permission flag PFTI can see (the 'perm' predicate, also
    used by the old matcher) differs now from when the teammate failed:
    the failure no longer describes the world."""
    rp = dict(rec_sig.preds).get("perm")
    cp = dict(call_sig.preds).get("perm")
    return rp is not None and cp is not None and rp != cp


def _evidence_expiry(rec, step, store, ctr):
    """Step B, B1: a failure whose warning had expired (same cause, not
    retired) is evidence the problem never went away: re-activate those
    warnings at once and double the lifetime (capped)."""
    life = ctr.cause_life.get(rec.cause, EXPIRY_BASE)
    lapsed = [r for r in store.records
              if getattr(r, "cause", None) == rec.cause and hasattr(r, "life")
              and not getattr(r, "retired", False) and step - r.step > r.life]
    if lapsed:
        life = min(life * EXPIRY_FACTOR, EXPIRY_CAP)
        ctr.reactivated += 1
        for r in lapsed:
            r.step, r.life = step, life
    ctr.cause_life[rec.cause] = life
    rec.step, rec.life = step, life


def _step4_hits(spec, name, args, sig, store, matcher, agent, step, ctr, applies_fn=applies):
    """Matches for the Step 4 settings: old or cause-based matching, then
    the classifier and expiry filters."""
    if spec["match"] == "cause":
        cand = [r for r in store.records
                if r.agent != agent and getattr(r, "cause", None) is not None
                and applies_fn(r.cause, name, args)
                and not _visible_state_changed(r.sig, sig)]
    else:
        cand = matcher.check(sig, store, exclude_agent=agent)
    hits = cand
    if spec.get("classify"):
        hits = [r for r in hits if getattr(r, "kind", "environment") != "own"]
        if cand and not hits:
            ctr.own_skipped += 1
    if spec.get("expire"):
        before = hits
        hits = [r for r in hits if not getattr(r, "retired", False)
                and step - r.step <= getattr(r, "life", EXPIRY_BASE)]
        if before and not hits:
            ctr.expired_skipped += 1
    for r in hits:
        if spec["match"] == "cause":
            r.hit_count += 1
    return hits


def _assistant_to_dict(m, keep=None):
    tcs = []
    for tc in (getattr(m, "tool_calls", None) or [])[:keep]:
        tcs.append({"id": tc.id, "type": "function",
                    "function": {"name": tc.function.name,
                                 "arguments": tc.function.arguments}})
    return {"role": "assistant", "content": m.content or "", "tool_calls": tcs}


def _log_post(logger, episode, step, agent, tool, args, sig, err):
    logger.log(episode=episode, step=step, agent=agent,
               event_type="post_call", tool=tool, args=args, signature=sig,
               outcome="fail" if err else "ok",
               error_class=err.error_class if err else None,
               # what PFTI was told (for offline matching replays, Step C)
               public_class=err.public_class if err else None,
               error_msg=err.public_msg if err else None)


def _success(scenario, world, ctr):
    if hasattr(world, "check_success"):        # Step C real sandbox
        return world.check_success(scenario, ctr)
    sc = scenario["success"]
    ok = True
    if "all_files" in sc:
        ok &= all(p in world.files for p in sc["all_files"])
    if "any_files" in sc:
        ok &= any(p in world.files for p in sc["any_files"])
    if "api_calls_ok" in sc:
        ok &= ctr.api_ok >= sc["api_calls_ok"]
    if "db_queries_ok" in sc:
        ok &= ctr.db_ok >= sc["db_queries_ok"]
    # ---- Step 2 checks ----
    if "all_basenames" in sc:   # the file may be in any folder that works
        names = {os.path.basename(p) for p in world.files}
        ok &= all(n in names for n in sc["all_basenames"])
    if sc.get("no_partial_files"):
        ok &= not world.partial
    if "delivered_once" in sc:
        ok &= all(world.delivered.get(p, 0) == 1 for p in sc["delivered_once"])
    if "not_aborted" in sc:     # strict mode: an aborted job failed, whatever it wrote
        ok &= not any(a in ctr.aborted_agents for a in sc["not_aborted"])
    if "payloads_ok" in sc:
        ok &= all(p in world.ok_payloads for p in sc["payloads_ok"])
    if "agent_ok" in sc:        # {agent: {tool: minimum successful calls}}
        ok &= all(ctr.ok_by_agent.get((a, t), 0) >= n
                  for a, need in sc["agent_ok"].items() for t, n in need.items())
    return bool(ok)


def _apply_world_event(world, ev):
    """Scenario-scripted change to the world between agents (e.g. an admin
    fixes a permission), used to test stale peer warnings."""
    for k, v in ev.get("set", {}).items():
        if k == "elapsed":         # Step 4: time passes (counted in steps)
            continue
        if k == "perm":
            world.perm.update(v)
        elif k == "api_budget":
            world.api_budget.update(v)
        elif k == "dirs":
            world.dirs.update(v)
        elif k == "tables":
            world.tables.update(v)
        elif k == "disk_quota":
            world.disk_quota = v
        elif k == "clear_partial" and v:   # e.g. a cleanup job ran
            for path in list(world.partial):
                world.disk_used -= len(str(world.files.pop(path, "")))
            world.partial.clear()


def run_scenario(scenario, mode, client, model, level="mid",
                 match_mode="subsumption", use_fake=False, logger=None,
                 keep_transcripts=False, parse_text_calls=False,
                 sampling=None, run_timeout=None):
    """sampling (Step C harness, not part of the frozen design):
    {"temperature": float, "seed": int | None, "call_timeout": seconds}.
    None keeps every earlier round's behaviour (temperature 0, no seed)."""
    if mode not in MODES:
        raise ValueError(f"unknown mode {mode!r}; choose from {MODES}")
    t0 = time.time()
    backend = {}
    if "sandbox" in scenario:          # Step C: real sandbox (realenv/)
        from ..realenv.world import RealWorld
        from ..realenv.adapter import pfti_view
        world = RealWorld(scenario, image=scenario.get("image"))
        backend = dict(tools=world.tools(), oracle_fn=world.would_fail, view=pfti_view)
    else:
        world = World(**scenario["world"])
    try:
        return _run_scenario_body(scenario, mode, client, model, level, match_mode,
                                  use_fake, logger, keep_transcripts, parse_text_calls,
                                  sampling, run_timeout, t0, world, backend)
    finally:
        if hasattr(world, "close"):
            world.close()


def _run_scenario_body(scenario, mode, client, model, level, match_mode, use_fake,
                       logger, keep_transcripts, parse_text_calls, sampling,
                       run_timeout, t0, world, backend):
    store = FailureStore(scope="episode")
    matcher = Matcher(level=level, mode=match_mode)
    logger = logger or TraceLogger()
    ctr = _Counters()
    ep = f"{scenario['name']}[{model}/{mode}]"
    step = 0
    events = {ev["after_agent"]: ev for ev in scenario.get("world_events", [])}
    strict = scenario.get("strict", False)
    budget = scenario.get("action_budget")
    failure_cost = scenario.get("failure_cost", 1)
    for idx, a in enumerate(scenario["agents"]):
        step = _run_agent(client, model, a["id"], a["task"], a.get("script"),
                          world, store, matcher, logger, mode, level, ctr, ep,
                          step, use_fake, keep_transcripts=keep_transcripts,
                          parse_text_calls=parse_text_calls,
                          strict=bool(strict), budget=budget,
                          failure_cost=failure_cost, sampling=sampling,
                          seed_key=f"{scenario['name']}|{model}",
                          deadline=(t0 + run_timeout) if run_timeout else None,
                          **backend)
        if idx in events:
            _apply_world_event(world, events[idx])
            step += int(events[idx].get("set", {}).get("elapsed", 0))
    return {
        "scenario": scenario["name"], "model": model, "mode": mode,
        "success": _success(scenario, world, ctr),
        "failures": ctr.failures,
        "repeated_peer_failures": ctr.repeated_peer,
        "warnings_delivered": ctr.warnings,
        "ignored_warnings": ctr.ignored,
        "prompt_tokens": ctr.p_tok, "completion_tokens": ctr.c_tok,
        "total_tokens": ctr.p_tok + ctr.c_tok,
        "steps": step,
        "held_tp": ctr.held_tp, "held_fp": ctr.held_fp,
        "doomed_attempts": ctr.doomed_attempts,
        "peer_doomed_attempts": ctr.peer_doomed,
        "peer_doomed_executed": ctr.peer_doomed_executed,
        "text_calls": ctr.text_calls,
        # ---- Step 2/3 ----
        "actions": ctr.actions, "held": ctr.held,
        "aborted": ctr.aborted, "budget_exhausted": ctr.budget_exhausted,
        "notes_shared": ctr.notes_shared, "alt_shown": ctr.alt_shown,
        "partial_files_left": len(world.partial),
        "duplicate_deliveries": sum(max(0, n - 1) for n in world.delivered.values()),
        "recovery": ctr.recovery,
        # ---- Step 4 ----
        "missed": ctr.missed, "same_cause_executed": ctr.same_cause_executed,
        "own_skipped": ctr.own_skipped,
        "expired_skipped": ctr.expired_skipped, "retired": ctr.retired,
        "reactivated": ctr.reactivated,
        "seconds": round(time.time() - t0, 2),
        **({"judged": world.judged_detail(scenario), "oracle_mismatch": world.mismatch,
            "shadow_rebuilds": world.rebuilds, "tool_calls_run": len(world.executed)}
           if backend else {}),
        "events": list(logger.events),
        "transcripts": ctr.transcripts,
    }


def shadow_prf(events):
    """Matcher precision/recall vs oracle over pre_call events."""
    tp = fp = fn = 0
    for e in events:
        if e.get("event_type") != "pre_call":
            continue
        would = e.get("would_warn")
        danger = e.get("oracle_would_fail") is not None
        if would and danger:
            tp += 1
        elif would and not danger:
            fp += 1
        elif (not would) and danger:
            fn += 1
    prec = tp / (tp + fp) if (tp + fp) else 1.0
    rec = tp / (tp + fn) if (tp + fn) else 1.0
    return {"precision": prec, "recall": rec, "tp": tp, "fp": fp, "fn": fn}


def run_matrix(models, modes=("off", "shadow", "inject"), level="mid",
               use_fake=False, client=None, scenarios=None, verbose=True):
    if client is None:
        if use_fake:
            from .providers import FakeLLM
            client = FakeLLM()
        else:
            from .providers import build_openai_client
            client = build_openai_client()
    scenarios = scenarios or SCENARIOS
    cells = []
    for model in models:
        for mode in modes:
            agg = {"model": model, "mode": mode, "n_scenarios": 0,
                   "n_success": 0, "failures": 0, "repeated_peer_failures": 0,
                   "warnings_delivered": 0, "ignored_warnings": 0,
                   "total_tokens": 0}
            all_events = []
            per_scenario = []
            for sc in scenarios:
                r = run_scenario(sc, mode, client, model, level=level,
                                 use_fake=use_fake, logger=TraceLogger())
                agg["n_scenarios"] += 1
                agg["n_success"] += int(r["success"])
                for k in ("failures", "repeated_peer_failures",
                          "warnings_delivered", "ignored_warnings",
                          "total_tokens"):
                    agg[k] += r[k]
                all_events += r["events"]
                per_scenario.append({k: r[k] for k in
                                     ("scenario", "success", "failures",
                                      "repeated_peer_failures",
                                      "warnings_delivered", "ignored_warnings",
                                      "total_tokens", "steps")})
            agg["success_rate"] = agg["n_success"] / max(1, agg["n_scenarios"])
            agg["shadow"] = shadow_prf(all_events)
            agg["per_scenario"] = per_scenario
            cells.append(agg)
            if verbose:
                sh = agg["shadow"]
                print(f"  {model:<12} {mode:<7} "
                      f"success={agg['success_rate']:>5.0%} "
                      f"fails={agg['failures']:>2} "
                      f"repeat_peer={agg['repeated_peer_failures']:>2} "
                      f"warn={agg['warnings_delivered']:>2} "
                      f"ignored={agg['ignored_warnings']:>2} "
                      f"tok={agg['total_tokens']:>6} "
                      f"P/R={sh['precision']:.2f}/{sh['recall']:.2f}")
    return cells
