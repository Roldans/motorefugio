#!/usr/bin/env python3
"""Deterministic helpers for the Legion skill (stdlib only).

Read-only except `state-init` and `state-advance`, which write only inside the gitignored
`.claude/state/legion/` directory (path-confined, atomic, size-capped). Legion state is separate from the
Captain's; this helper reuses `queue_tools` primitives UNCHANGED and never edits them.

Subcommands:
  parse-args --text <str|->                   split `$ARGUMENTS` into a JSON object; refuse loop-ish forms
  plan --input F|- [--wave-size N] [--max-issues N] [--chain] [--mode supervised|semi-unattended]
                                              layer a queue/v1 selection into waves (legion-plan/v1)
  render-table --plan F|-                     deterministic markdown table of a plan
  conflict --plans F|- [--prior F|-]          planned-file overlap between children (legion-conflict/v1)
  confine-check --input F|-                   verify worktree confinement from before/after snapshots
  gate --run-id R --scope total|wave|child [--wave N] [--child N] --spent-usd X|unknown
       [--cap-usd X] [--max-issues N]         stop/ask/go from the verified state's caps (argv may only lower)
  state-init --plan F|- [--run-id R] [--mechanism M] [--chain] [--enumerate] [--max-issues N] [--wave-size N]
       [--ceiling-usd X|none] [--child-cap-usd X] [--wave-cap-usd X] [--now ISO]
                                              create the run state file (--enumerate: exit 7 without a USD ceiling)
  state-show --run-id R [--plan-of N]         read and verify state (--plan-of: a child's stored approved plan)
  state-advance --run-id R --to S [--child N] [--wave N] [--wave-status S] [--branch B]
       [--base B] [--worktree P] [--pr N] [--reason T] [--spend-usd X] [--last-usd X] [--approval-id I ...]
       [--plan-text F|-]                      validated transition or field update (--plan-text, with --to
                                              plan-approved: also stores the approved plan sidecar)
  state-reentry [--run-id R] [--now ISO]      refuse concurrent or re-fired runs (Legion and Captain)

Global option (before the subcommand): --config-root DIR  read kingdom.config.json from DIR and keep state
under DIR. Every file argument accepts `-` for stdin. Time-dependent subcommands accept --now ISO.

Exit codes:
| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | lint violations |
| 2 | bad input (includes a flag that tries to raise a cap) |
| 3 | state file unreadable, invalid, or caps tampered |
| 4 | illegal state transition or lock conflict |
| 5 | gate stop |
| 6 | gate ask (spend unmeasurable) |
| 7 | refusal (loop-ish invocation, unsupported mechanism, no budget cap, or an active run exists) |
| 8 | conflict, or a confinement violation |
"""
import argparse
import copy
import hashlib
import json
import math
import os
import re
import sys
from datetime import timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

_IMPORT_ERROR = None
try:
    import queue_tools as qt
    from retro_tools import emit, fail, parse_iso, read_text
    from conclave_tools import InputError as _CtInputError
    from conclave_tools import cfg_get, compute_ceiling, decide, load_config, number_or
except ImportError as _e:  # pragma: no cover - exercised by a test that blocks the import
    _IMPORT_ERROR = _e

# --- frozen interface constants (the docs and the skill must agree with these) ---------------------------

PLAN_SCHEMA = "legion-plan/v1"
CONFLICT_SCHEMA = "legion-conflict/v1"
STATE_SCHEMA = "legion-state/v1"

EXIT_OK, EXIT_LINT, EXIT_BAD, EXIT_STATE, EXIT_TRANSITION, EXIT_STOP, EXIT_ASK, EXIT_REFUSE, EXIT_CONFLICT = range(9)
EXIT_CODES = {
    0: "ok",
    1: "lint violations",
    2: "bad input (includes a flag that tries to raise a cap)",
    3: "state file unreadable, invalid, or caps tampered",
    4: "illegal state transition or lock conflict",
    5: "gate stop",
    6: "gate ask (spend unmeasurable)",
    7: "refusal (loop-ish invocation, unsupported mechanism, no budget cap, or an active run exists)",
    8: "conflict, or a confinement violation",
}

MECHANISMS = ("agent", "headless")
SUPPORTED_MECHANISMS = ("agent",)
MODES = ("supervised", "semi-unattended")
SCOPES = ("total", "wave", "child")
WAVE_SIZE_MAX = 5
MAX_ISSUES_HARD = 12
# Flags `parse-args` refuses with exit 7 (the queue helper's loop-ish set plus `--semi-unattended`); `--mode` is NOT
# refused here: it is an unknown flag to `parse-args` (exit 2) and a `plan` option whose semi-unattended value refuses.
REFUSAL_FLAGS = tuple(qt.REFUSAL_FLAGS) + ("--semi-unattended",) if _IMPORT_ERROR is None else ()

RUN_STATUSES = ("active", "paused", "wave-stop", "ceiling-stop", "complete", "stopped")
RUN_TRANSITIONS = {
    "active": ("paused", "wave-stop", "ceiling-stop", "complete", "stopped"),
    "paused": ("active", "stopped"),
    "wave-stop": ("paused", "stopped"),
}
TERMINAL_RUN_STATUSES = ("ceiling-stop", "complete", "stopped")
# `state-reentry --run-id` answers `resume` for these (and for an `active` run older than the window); `wave-stop`
# is the transient status between the wave-gate stop and the advance to `paused`, so a crash there stays resumable.
RESUMABLE_RUN_STATUSES = ("paused", "wave-stop")
CHILD_STATUSES = ("queued", "claimed", "worktree-ready", "planning", "awaiting-plan", "plan-approved",
                  "implementing", "verifying", "reviewing", "awaiting-pr", "pr-open", "halted", "failed",
                  "skipped", "deferred")
CHILD_TRANSITIONS = {
    "queued": ("claimed", "deferred", "skipped", "halted", "failed"),
    "claimed": ("worktree-ready", "planning", "deferred", "skipped", "halted", "failed"),
    "worktree-ready": ("planning", "implementing", "halted", "failed"),
    "planning": ("awaiting-plan", "deferred", "halted", "failed"),
    "awaiting-plan": ("planning", "plan-approved", "deferred", "halted", "failed"),
    "plan-approved": ("worktree-ready", "implementing", "deferred", "halted", "failed"),
    "implementing": ("verifying", "halted", "failed"),
    "verifying": ("implementing", "reviewing", "halted", "failed"),
    "reviewing": ("implementing", "awaiting-pr", "halted", "failed"),
    "awaiting-pr": ("pr-open", "halted", "failed"),
    "halted": ("failed",),
}
TERMINAL_CHILD_STATUSES = ("pr-open", "failed", "skipped", "deferred")
NOT_STARTED = ("queued", "claimed", "worktree-ready")
WAVE_STATUSES = ("pending", "active", "done", "halted")
CONFINE_CODES = ("main-tree-touched", "out-of-plan", "cross-child-overlap", "branch-mismatch",
                 "worktree-not-distinct", "child-committed", "child-pushed")

STATE_KEYS = ("schema", "run_id", "mechanism", "chain", "started_at", "updated_at", "status", "caps", "caps_hash",
              "spend", "waves", "children", "approvals")
CAPS_KEYS = ("max_issues", "wave_size", "ceiling_usd", "child_cap_usd", "wave_cap_usd")
CHILD_KEYS = ("number", "wave", "rank", "kind", "status", "branch", "base", "worktree", "pr", "spend_usd", "reason")
# Additive keys of legion-state/v1: optional on read (a document without them is valid and reads as null), always
# written by state-init. `started_at` is the ISO time a wave first went `active` / a child was first `claimed`.
CHILD_OPTIONAL_KEYS = ("started_at",)
WAVE_KEYS = ("n", "children", "status")
WAVE_OPTIONAL_KEYS = ("started_at",)
APPROVAL_KEYS = ("id", "scope", "words", "at")

MAX_STATE_BYTES = qt.MAX_STATE_BYTES if _IMPORT_ERROR is None else 400 * 1024
MAX_LINE_CHARS = 2000
MAX_PLAN_CHARS = 300000
MAX_PLANNED_ENTRIES = 200
MAX_CHANGED_PATHS = 5000
MAX_CHILDREN = 100
STATE_DIR_REL = (".claude", "state", "legion")
BIG_RANK = 10 ** 6
NUMBER_ID_RE = re.compile(r"#?([1-9]\d*)")


class ConflictError(qt.ToolError if _IMPORT_ERROR is None else Exception):
    code = EXIT_CONFLICT


def _ti():  # short alias used all over: the shared exception types
    return qt


# --- small helpers ---------------------------------------------------------------------------------------

def positive_number(raw, label: str) -> float:
    try:
        v = float(raw)
    except (TypeError, ValueError):
        raise qt.InputError(f"{label} needs a number greater than 0")
    if not math.isfinite(v) or v <= 0:
        raise qt.InputError(f"{label} needs a number greater than 0")
    return v


def is_cap(v) -> bool:
    return v is None or (qt.is_number(v) and v > 0)


def config_root(args) -> Path:
    return qt.config_root(args)


def legion_config(cfg: dict) -> dict:
    """Validated legion.* config values (bools are rejected where numbers are expected)."""
    mech = cfg_get(cfg, "legion.mechanism", "agent")
    if mech not in MECHANISMS:
        raise qt.InputError("legion.mechanism must be 'agent' or 'headless'")
    out = {"mechanism": mech,
           "wave_size": qt.cap_int(cfg_get(cfg, "legion.wave_size", 3), "legion.wave_size", 1, WAVE_SIZE_MAX),
           "max_issues": qt.cap_int(cfg_get(cfg, "legion.max_issues", 6), "legion.max_issues", 1, MAX_ISSUES_HARD)}
    for key in ("child_cap_usd", "wave_cap_usd"):
        v = cfg_get(cfg, f"legion.{key}", None)
        if not is_cap(v):
            raise qt.InputError(f"legion.{key} must be null or a number greater than 0")
        out[key] = v
    return out


def config_ceiling(cfg: dict):
    try:
        return compute_ceiling(cfg, None)["ceiling_usd"]
    except _CtInputError as e:
        raise qt.InputError(str(e))


def lower_int(value, label: str, current: int, lo: int = 1) -> int:
    if not qt.is_int(value) or value < lo:
        raise qt.InputError(f"{label} needs a whole number >= {lo}")
    if value > current:
        raise qt.InputError(f"{label} {value} is above the configured {current}; it can only lower")
    return value


def lower_cap(value, label: str, current):
    """An argv USD cap may only lower a set cap; when no cap is set any positive number is a lowering."""
    if value is None:
        return current
    if current is not None and value > current:
        raise qt.InputError(f"{label} {value} is above the configured {current}; it can only lower")
    return value


def norm_text_path(p: str) -> str:
    return p.replace("\\", "/")


# --- parse-args ------------------------------------------------------------------------------------------

def parse_arguments(text: str, cfg: dict) -> tuple:
    """Return (result, exit code). Exit 7 carries {decision: refuse, reasons}; bad input raises InputError."""
    tokens = text.split()
    reasons = []
    for tok in tokens:
        low = tok.lower()
        flag = low.split("=", 1)[0]
        if flag in qt.REFUSAL_FLAGS:
            reasons.append(f"refused: '{flag}' asks for a loop, schedule or unattended run")
        elif flag in REFUSAL_FLAGS:  # the Legion's own extension: `--semi-unattended`
            reasons.append(f"refused: '{flag}' is not available to a Legion run")
        elif low.startswith("/loop"):
            reasons.append("refused: the harness loop command re-fires the command; Legion never runs under a loop")
    if reasons:
        return {"decision": "refuse", "reasons": sorted(set(reasons))}, EXIT_REFUSE
    lc = legion_config(cfg)
    ceiling_cfg = config_ceiling(cfg)
    out = {"mode": None, "ids": [], "caps": None, "chain": False, "dry_run": False, "resume": None,
           "mechanism": lc["mechanism"], "mechanism_supported": lc["mechanism"] in SUPPORTED_MECHANISMS}
    max_issues, wave_size = lc["max_issues"], lc["wave_size"]
    cap_usd, child_cap, wave_cap = None, lc["child_cap_usd"], lc["wave_cap_usd"]
    cap_flags = set()
    ids = []
    i = 0

    def value(name: str, inline):
        nonlocal i
        if inline is not None:
            return inline
        if i + 1 >= len(tokens) or tokens[i + 1].startswith("--"):
            raise qt.InputError(f"{name} needs a value")
        i += 1
        return tokens[i]

    def whole(name: str, raw: str) -> int:
        if not re.fullmatch(r"-?\d+", raw):
            raise qt.InputError(f"{name} needs a whole number")
        n = int(raw)
        if n <= 0:
            raise qt.InputError(f"{name} must be greater than 0")
        return n

    while i < len(tokens):
        name, eq, inline = tokens[i].partition("=")
        inline = inline if eq else None
        if name == "--chain" and inline is None:
            out["chain"] = True
        elif name == "--dry-run" and inline is None:
            out["dry_run"] = True
        elif name == "--max-issues":
            max_issues = lower_int(whole(name, value(name, inline)), "--max-issues", max_issues)
            cap_flags.add(name)
        elif name == "--wave-size":
            wave_size = lower_int(whole(name, value(name, inline)), "--wave-size", wave_size)
            cap_flags.add(name)
        elif name == "--cap-usd":
            cap_usd = positive_number(value(name, inline), "--cap-usd")
            cap_flags.add(name)
        elif name == "--child-cap-usd":
            child_cap = lower_cap(positive_number(value(name, inline), "--child-cap-usd"), "--child-cap-usd", child_cap)
            cap_flags.add(name)
        elif name == "--wave-cap-usd":
            wave_cap = lower_cap(positive_number(value(name, inline), "--wave-cap-usd"), "--wave-cap-usd", wave_cap)
            cap_flags.add(name)
        elif name == "--resume":
            raw = value(name, inline)
            if not qt.RUN_ID_RE.fullmatch(raw):
                raise qt.InputError("--resume needs a run id (letters, digits, . _ -)")
            out["resume"] = raw
        elif tokens[i].startswith("-"):
            raise qt.InputError(f"unknown flag {name}")
        else:
            m = NUMBER_ID_RE.fullmatch(tokens[i])
            if not m:
                raise qt.InputError("Legion takes issue ids only (for example 12 or #12)")
            ids.append(int(m.group(1)))
        i += 1
    if len(set(ids)) != len(ids):
        raise qt.InputError("duplicate issue id")
    if out["resume"] is not None:
        if ids:
            raise qt.InputError("--resume cannot be combined with issue ids")
        if cap_flags:
            raise qt.InputError("a resumed run keeps its frozen caps; cap flags cannot be combined with --resume")
        return out, EXIT_OK
    if len(ids) > max_issues:
        raise qt.InputError(f"{len(ids)} issue ids exceed the cap of {max_issues} (legion.max_issues, lowered by --max-issues)")
    ceiling = ceiling_cfg
    if cap_usd is not None:
        if ceiling_cfg is not None and cap_usd > ceiling_cfg:
            raise qt.InputError(f"--cap-usd {cap_usd} is above the configured ceiling {ceiling_cfg}; it can only lower")
        ceiling = cap_usd
    out["mode"] = "named" if ids else "enumerate"
    out["ids"] = ids
    out["caps"] = {"max_issues": max_issues, "wave_size": wave_size, "ceiling_usd": ceiling,
                   "child_cap_usd": child_cap, "wave_cap_usd": wave_cap}
    if out["mode"] == "enumerate" and ceiling is None:
        return {"decision": "refuse", "reason": "no-budget-cap",
                "reasons": ["no-budget-cap: enumerating needs a hard USD bound (a configured budget ceiling or --cap-usd)"]}, \
            EXIT_REFUSE
    return out, EXIT_OK


def cmd_parse_args(args, cfg) -> int:
    text = read_text("-") if args.text == "-" else args.text
    result, code = parse_arguments(text, cfg)
    if code == EXIT_OK and result.get("resume"):
        # a resumed run keeps its FROZEN mechanism (state-init froze it); the current config may have changed since
        frozen = read_state(config_root(args), result["resume"])["mechanism"]
        result["mechanism"], result["mechanism_supported"] = frozen, frozen in SUPPORTED_MECHANISMS
    emit(result)
    return code


# --- plan ------------------------------------------------------------------------------------------------

def build_plan(doc, cfg: dict, wave_size, max_issues, chain: bool) -> dict:
    lc = legion_config(cfg)
    wave_size = lc["wave_size"] if wave_size is None else lower_int(wave_size, "--wave-size", lc["wave_size"])
    max_issues = lc["max_issues"] if max_issues is None else lower_int(max_issues, "--max-issues", lc["max_issues"])
    if not isinstance(doc, dict) or doc.get("schema") != qt.SCHEMA_VERSION or not isinstance(doc.get("queue"), list):
        raise qt.InputError("plan input must be queue/v1 (the output of `queue_tools.py select`)")
    skipped = doc.get("skipped") or []
    if not isinstance(skipped, list) or not all(isinstance(s, dict) and qt.is_int(s.get("number")) for s in skipped):
        raise qt.InputError("skipped must be a list of objects with an integer number")
    queue = []
    for q in doc["queue"]:
        if not isinstance(q, dict) or not qt.is_int(q.get("number")) or q["number"] < 1:
            raise qt.InputError("every queue entry needs a positive integer number")
        if q.get("kind") not in qt.KINDS:
            raise qt.InputError(f"#{q['number']}: kind must be one of {', '.join(qt.KINDS)}")
        queue.append(q)
    if len({q["number"] for q in queue}) != len(queue):
        raise qt.InputError("queue numbers must be unique")
    deferred, driven, not_driven, notes = [], [], [], []
    for q in queue:
        if q["kind"] == "investigate":
            deferred.append({"number": q["number"], "reason": "investigate-kind:use-captain-or-investigate"})
        else:
            driven.append(q)
    selection = {q["number"] for q in queue}
    blockers = {}
    for s in skipped:
        rs = s.get("reasons")
        if not isinstance(rs, list) or not rs or not all(isinstance(r, str) for r in rs):
            continue
        found = [re.fullmatch(r"blocked-by:#([1-9]\d*)", r) for r in rs]
        if all(found):
            blockers[s["number"]] = sorted({int(m.group(1)) for m in found})
    known = set(selection)
    grew = True
    while grew:
        grew = False
        for n, bs in sorted(blockers.items()):
            if n not in known and all(b in known for b in bs):
                known.add(n)
                grew = True
    dependents = sorted(n for n in blockers if n not in selection and n in known)
    kept = driven[:max_issues]
    not_driven.extend(q["number"] for q in driven[max_issues:])
    layer = {q["number"]: 0 for q in kept}
    base = {q["number"]: {"type": "default"} for q in kept}
    rank = {q["number"]: (q["rank"] if qt.is_int(q.get("rank")) else None) for q in kept}
    kind = {q["number"]: q["kind"] for q in kept}
    chained = []
    pending = list(dependents)
    progressed = True
    while pending and progressed:
        progressed = False
        for n in list(pending):
            bs = blockers[n]
            if chain and len(bs) == 1 and bs[0] in layer:
                if len(kept) + len(chained) >= max_issues:
                    not_driven.append(n)
                else:
                    layer[n] = layer[bs[0]] + 1
                    base[n] = {"type": "stack", "issue": bs[0]}
                    rank[n], kind[n] = None, None
                    chained.append(n)
                    notes.append(f"#{n} stacks on #{bs[0]}: its PR base is #{bs[0]}'s branch until #{bs[0]} merges, "
                                 f"then retarget it to the default branch before merging; its kind is not in the "
                                 f"selection, so infer it before spawning")
                pending.remove(n)
                progressed = True
    for n in pending:
        deferred.append({"number": n, "reason": "needs-merge:" + ",".join(f"#{b}" for b in blockers[n])})
    deferred.sort(key=lambda d: d["number"])
    order = [q["number"] for q in kept] + chained
    waves, n_wave = [], 0
    for lay in range(0, max(layer.values(), default=0) + 1):
        members = [n for n in order if layer[n] == lay]
        if lay > 0:
            members.sort()
        for k in range(0, len(members), wave_size):
            n_wave += 1
            waves.append({"n": n_wave, "children": [{"number": n, "rank": rank[n], "kind": kind[n], "base": base[n]}
                                                    for n in members[k:k + wave_size]]})
    return {"schema": PLAN_SCHEMA, "caps": {"max_issues": max_issues, "wave_size": wave_size}, "chain": bool(chain),
            "waves": waves, "deferred": deferred, "not_driven": not_driven, "notes": sorted(notes)}


def cmd_plan(args, cfg) -> int:
    if args.mode == "semi-unattended":
        emit({"decision": "refuse", "reasons": ["refused: semi-unattended mode is not available to a Legion run"]})
        return EXIT_REFUSE
    doc = qt.load_json(args.input, "input")
    emit(build_plan(doc, cfg, args.wave_size, args.max_issues, args.chain))
    return EXIT_OK


def validate_plan(plan) -> list:
    """Every schema problem of a legion-plan/v1 document ([] when valid)."""
    p = []
    if not isinstance(plan, dict) or plan.get("schema") != PLAN_SCHEMA:
        return ["plan is not legion-plan/v1"]
    caps = plan.get("caps")
    if not isinstance(caps, dict) or not qt.is_int(caps.get("max_issues")) or not qt.is_int(caps.get("wave_size")):
        p.append("plan caps are malformed")
    waves = plan.get("waves")
    if not isinstance(waves, list):
        return p + ["plan waves must be a list"]
    seen = set()
    for idx, w in enumerate(waves, 1):
        if not isinstance(w, dict) or w.get("n") != idx or not isinstance(w.get("children"), list):
            p.append("waves must be numbered 1..n with a children list")
            continue
        for c in w["children"]:
            if not isinstance(c, dict) or not qt.is_int(c.get("number")) or c["number"] < 1:
                p.append("every wave child needs a positive integer number")
                continue
            if c["number"] in seen:
                p.append(f"#{c['number']} appears twice in the plan")
            seen.add(c["number"])
            b = c.get("base")
            if not (isinstance(b, dict) and (b == {"type": "default"} or (
                    set(b) == {"type", "issue"} and b["type"] == "stack" and qt.is_int(b["issue"]) and b["issue"] > 0))):
                p.append(f"#{c['number']}: base is malformed")
            if c.get("rank") is not None and not qt.is_int(c.get("rank")):
                p.append(f"#{c['number']}: rank must be an integer or null")
            if c.get("kind") is not None and c.get("kind") not in qt.KINDS:
                p.append(f"#{c['number']}: kind is invalid")
    d = plan.get("deferred")
    if not isinstance(d, list) or not all(isinstance(x, dict) and qt.is_int(x.get("number")) and isinstance(x.get("reason"), str)
                                          for x in d):
        p.append("deferred must be a list of {number, reason}")
    nd = plan.get("not_driven")
    if not isinstance(nd, list) or not all(qt.is_int(x) for x in nd):
        p.append("not_driven must be a list of issue numbers")
    return p


# --- render-table ----------------------------------------------------------------------------------------

def render_table(plan) -> str:
    problems = validate_plan(plan)
    if problems:
        raise qt.InputError("; ".join(problems))
    rows = ["| Wave | Issue | Rank | Kind | Base | Defer reason |", "|---|---|---|---|---|---|"]

    def cell(v) -> str:
        return "-" if v is None else str(v)

    for w in plan["waves"]:
        for c in w["children"]:
            b = c["base"]
            base = "default" if b["type"] == "default" else f"stack:#{b['issue']}"
            rows.append(f"| {w['n']} | #{c['number']} | {cell(c['rank'])} | {cell(c['kind'])} | {base} | - |")
    for d in plan["deferred"]:
        reason = d["reason"].replace("|", "/")
        rows.append(f"| - | #{d['number']} | - | - | - | {reason} |")
    caps = plan["caps"]
    lines = rows + ["",
                    f"Caps: at most {caps['max_issues']} issue(s), {caps['wave_size']} per wave; USD bounds come from "
                    "the run's caps.",
                    "Not driven: " + (", ".join(f"#{n}" for n in plan["not_driven"]) if plan["not_driven"] else "none")]
    for note in plan.get("notes") or []:
        if isinstance(note, str):
            lines.append("Note: " + qt.safe_text(note, 400))
    return "\n".join(lines) + "\n"


def cmd_render_table(args, cfg) -> int:
    sys.stdout.write(render_table(qt.load_json(args.plan, "plan")))
    return EXIT_OK


# --- conflict --------------------------------------------------------------------------------------------

ENTRY_RE = re.compile(r"- (create|modify|delete|rename): (.+)")
BLOCK_OPEN, BLOCK_CLOSE = "PLANNED-FILES", "END-PLANNED-FILES"


def normalize_path(raw: str):
    """Normalized repo-relative path (lowercase, forward slashes, trailing / = subtree) or None when unsafe."""
    p = norm_text_path(raw.strip())
    if not p or any(ord(c) < 32 for c in p) or any(c in p for c in "*?[]:"):
        return None
    if p.startswith("/") or p.startswith("~"):
        return None
    subtree = p.endswith("/")
    parts = [x for x in p.split("/") if x not in ("", ".")]
    if not parts or any(x == ".." for x in parts):
        return None
    out = "/".join(parts).lower()
    return out + "/" if subtree else out


def parse_planned(text) -> tuple:
    """(set of normalized paths | None, reason). None means unknown: missing or malformed block."""
    if not isinstance(text, str) or len(text) > MAX_PLAN_CHARS:
        return None, "malformed-block:plan text missing or too large"
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if any(len(ln) > MAX_LINE_CHARS for ln in lines):
        return None, "malformed-block:line too long"
    opens = [i for i, ln in enumerate(lines) if ln.strip() == BLOCK_OPEN]
    if not opens:
        return None, "missing-block"
    if len(opens) > 1:
        return None, "malformed-block:several PLANNED-FILES blocks"
    close = next((i for i in range(opens[0] + 1, len(lines)) if lines[i].strip() == BLOCK_CLOSE), None)
    if close is None:
        return None, "malformed-block:no END-PLANNED-FILES line"
    paths, count = set(), 0
    for ln in lines[opens[0] + 1:close]:
        if not ln.strip():
            continue
        m = ENTRY_RE.fullmatch(ln.strip())
        if not m:
            return None, "malformed-block:an entry line does not match '- <action>: <path>'"
        count += 1
        if count > MAX_PLANNED_ENTRIES:
            return None, f"malformed-block:more than {MAX_PLANNED_ENTRIES} entries"
        raw = m.group(2)
        if m.group(1) == "rename":
            parts = raw.split(" -> ")
            if len(parts) != 2:
                return None, "malformed-block:a rename entry needs '<old> -> <new>'"
            candidates = parts
        else:
            candidates = [raw]
        for c in candidates:
            norm = normalize_path(c)
            if norm is None:
                return None, "malformed-block:an entry path is absolute, parent-relative, a glob or unreadable"
            paths.add(norm)
    if not paths:
        return None, "malformed-block:the block lists no files"
    return paths, ""


def paths_overlap(a: str, b: str) -> bool:
    if a == b:
        return True
    if a.endswith("/") and b.startswith(a):
        return True
    return b.endswith("/") and a.startswith(b)


def overlap_between(pa: set, pb: set) -> list:
    hits = set()
    for x in pa:
        for y in pb:
            if paths_overlap(x, y):
                hits.add(y if len(y) >= len(x) else x)
    return sorted(hits)


def dir_of(path: str) -> str:
    d = path.rstrip("/").rpartition("/")[0]
    return d if d else "."


def read_children(doc, label: str) -> list:
    if not isinstance(doc, dict) or not isinstance(doc.get("children"), list):
        raise qt.InputError(f"{label} must be an object with a children list")
    out, seen = [], set()
    for c in doc["children"]:
        if not isinstance(c, dict) or not qt.is_int(c.get("number")) or c["number"] < 1:
            raise qt.InputError(f"{label}: every child needs a positive integer number")
        if c.get("rank") is not None and not qt.is_int(c["rank"]):
            raise qt.InputError(f"{label}: #{c['number']} rank must be an integer or null")
        if not qt.is_int(c.get("wave")) or c["wave"] < 1:
            raise qt.InputError(f"{label}: #{c['number']} wave must be a positive integer")
        if not isinstance(c.get("plan"), str):
            raise qt.InputError(f"{label}: #{c['number']} plan must be a string")
        if c["number"] in seen:
            raise qt.InputError(f"{label}: duplicate child #{c['number']}")
        seen.add(c["number"])
        out.append(c)
    return out


def conflict_check(doc, prior_doc=None) -> dict:
    children = read_children(doc, "plans")
    parsed, unknown = [], []
    for c in sorted(children, key=lambda x: (BIG_RANK if x.get("rank") is None else x["rank"], x["number"])):
        paths, reason = parse_planned(c["plan"])
        if paths is None:
            unknown.append({"number": c["number"], "reason": reason})
        else:
            parsed.append((c["number"], paths))
    pairs, keep, defer, warn = [], [], [], []
    held = {}
    for number, paths in parsed:
        clash = None
        for kn, kp in held.items():
            hit = overlap_between(kp, paths)
            if hit:
                pairs.append({"a": kn, "b": number, "paths": hit})
                clash = clash if clash is not None else kn
        if clash is None:
            keep.append(number)
            held[number] = paths
        else:
            defer.append({"number": number, "reason": f"conflict-with:#{clash}"})
    # pairs against deferred children too (a deferred child still conflicts with later ones it overlaps)
    deferred_paths = {n: p for n, p in parsed if n not in held}
    for dn, dp in deferred_paths.items():
        for other, op in parsed:
            if other == dn or other not in held or any(x["a"] == other and x["b"] == dn for x in pairs):
                continue
            hit = overlap_between(op, dp)
            if hit:
                pairs.append({"a": other, "b": dn, "paths": hit})
    pairs.sort(key=lambda x: (x["a"], x["b"]))
    clashing = {(x["a"], x["b"]) for x in pairs} | {(x["b"], x["a"]) for x in pairs}
    for i, (an, ap) in enumerate(parsed):
        for bn, bp in parsed[i + 1:]:
            if (an, bn) in clashing:
                continue
            dirs = sorted({dir_of(x) for x in ap} & {dir_of(y) for y in bp})
            if dirs:
                warn.append(f"adjacent:#{min(an, bn)},#{max(an, bn)}:{dirs[0]}")
    if prior_doc is not None:
        for pc in sorted(read_children(prior_doc, "prior"), key=lambda x: x["number"]):
            ppaths, preason = parse_planned(pc["plan"])
            if ppaths is None:
                warn.append(f"carry-over:#{pc['number']}:unknown planned files ({preason.split(':')[0]})")
                continue
            for number, paths in parsed:
                hit = overlap_between(ppaths, paths)
                if hit:
                    warn.append(f"carry-over:#{number} overlaps unmerged #{pc['number']}:{hit[0]}")
    status = "block" if pairs else ("unknown" if unknown else "clear")
    return {"schema": CONFLICT_SCHEMA, "status": status, "pairs": pairs, "keep": keep,
            "defer": sorted(defer, key=lambda x: x["number"]), "unknown": sorted(unknown, key=lambda x: x["number"]),
            "warn": sorted(set(warn))}


def cmd_conflict(args, cfg) -> int:
    doc = qt.load_json(args.plans, "plans")
    prior = qt.load_json(args.prior, "prior") if args.prior else None
    result = conflict_check(doc, prior)
    emit(result)
    return EXIT_OK if result["status"] == "clear" else EXIT_CONFLICT


# --- confine-check ---------------------------------------------------------------------------------------

def path_list(value, label: str) -> list:
    if not isinstance(value, list) or len(value) > MAX_CHANGED_PATHS or not all(isinstance(x, str) for x in value):
        raise qt.InputError(f"{label} must be a list of paths")
    out = []
    for x in value:
        norm = normalize_path(x)
        if norm is None:
            raise qt.InputError(f"{label} holds an unreadable path")
        out.append(norm.rstrip("/"))
    return out


def norm_dir(value, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise qt.InputError(f"{label} must be a non-empty path string")
    return norm_text_path(value.strip()).rstrip("/").lower()


def confine_check(doc) -> dict:
    """Violations from before/after snapshots of the main tree and each child's worktree."""
    if not isinstance(doc, dict) or not isinstance(doc.get("main"), dict) or not isinstance(doc.get("children"), list):
        raise qt.InputError("input must be {main:{path,before,after}, children:[...]}")
    main = doc["main"]
    main_path = norm_dir(main.get("path"), "main.path")
    snaps = {}
    for key in ("before", "after"):
        s = main.get(key)
        if not isinstance(s, dict) or not isinstance(s.get("head"), str):
            raise qt.InputError(f"main.{key} must be {{head, changed}}")
        snaps[key] = (s["head"], sorted(set(path_list(s.get("changed"), f"main.{key}.changed"))))
    violations = []
    if snaps["before"] != snaps["after"]:
        violations.append({"child": "main", "code": "main-tree-touched"})
    kids, seen = [], set()
    for c in doc["children"]:
        if not isinstance(c, dict) or not qt.is_int(c.get("number")) or c["number"] < 1:
            raise qt.InputError("every child needs a positive integer number")
        if c["number"] in seen:
            raise qt.InputError(f"duplicate child #{c['number']}")
        seen.add(c["number"])
        before, after = c.get("before"), c.get("after")
        if not isinstance(before, dict) or not isinstance(after, dict):
            raise qt.InputError(f"#{c['number']}: before and after snapshots are required")
        if not isinstance(c.get("branch"), str) or not qt.BRANCH_RE.fullmatch(c["branch"]):
            raise qt.InputError(f"#{c['number']}: branch must be a branch name")
        if not isinstance(after.get("branch"), str):
            raise qt.InputError(f"#{c['number']}: after.branch must be a string")
        if not qt.is_int(after.get("commits_ahead")) or after["commits_ahead"] < 0:
            raise qt.InputError(f"#{c['number']}: after.commits_ahead must be a non-negative integer")
        if not isinstance(after.get("remote_branch_exists"), bool):
            raise qt.InputError(f"#{c['number']}: after.remote_branch_exists must be true or false")
        planned, _reason = parse_planned(c.get("plan"))
        new = sorted(set(path_list(after.get("changed"), f"#{c['number']} after.changed"))
                     - set(path_list(before.get("changed", []), f"#{c['number']} before.changed")))
        kids.append({"number": c["number"], "branch": c["branch"], "after": after, "planned": planned or set(),
                     "new": new, "worktree": norm_dir(c.get("worktree"), f"#{c['number']} worktree")})
    for k in kids:
        n = k["number"]
        if k["after"]["branch"] != k["branch"]:
            violations.append({"child": n, "code": "branch-mismatch"})
        others = [o for o in kids if o is not k]
        if k["worktree"] == main_path or any(o["worktree"] == k["worktree"] or o["branch"] == k["branch"] for o in others):
            violations.append({"child": n, "code": "worktree-not-distinct"})
        if any(not any(paths_overlap(pp, x) or paths_overlap(x, pp) for pp in k["planned"]) for x in k["new"]):
            violations.append({"child": n, "code": "out-of-plan"})
        if any(set(k["new"]) & set(o["new"]) for o in others):
            violations.append({"child": n, "code": "cross-child-overlap"})
        if k["after"]["commits_ahead"] > 0:
            violations.append({"child": n, "code": "child-committed"})
        if k["after"]["remote_branch_exists"]:
            violations.append({"child": n, "code": "child-pushed"})
    violations = sorted({(str(v["child"]), v["code"], v["child"]) for v in violations}, key=lambda t: (t[0], t[1]))
    return {"ok": not violations, "violations": [{"child": c, "code": code} for _, code, c in violations]}


def cmd_confine_check(args, cfg) -> int:
    result = confine_check(qt.load_json(args.input, "input"))
    emit(result)
    return EXIT_OK if result["ok"] else EXIT_CONFLICT


# --- state -----------------------------------------------------------------------------------------------

def state_dir(root: Path) -> Path:
    return Path(root).joinpath(*STATE_DIR_REL)


def state_path(root: Path, run_id: str) -> Path:
    """Confined path of a run's state file; a bad id or any escape (.., separators, symlinks) is exit 2."""
    if not isinstance(run_id, str) or not qt.RUN_ID_RE.fullmatch(run_id) or set(run_id) <= {"."}:
        raise qt.InputError("run id must match [A-Za-z0-9._-]+ and not be only dots")
    base = Path(root).resolve()
    sd = state_dir(base)
    path = sd / f"{run_id}.json"
    if not qt.inside(sd.resolve(), base) or not qt.inside(path.resolve(), sd.resolve()) \
            or path.resolve().parent != sd.resolve():
        raise qt.InputError("state path escapes the state directory")
    return path


def plan_sidecar_path(root: Path, run_id: str, number: int) -> Path:
    """Confined path of a child's approved-plan sidecar: <state dir>/<run-id>/child-<N>.plan.txt."""
    state_path(root, run_id)  # validates the run id and the state directory confinement
    sd = state_dir(Path(root).resolve()).resolve()
    run_dir = sd / run_id
    path = run_dir / f"child-{int(number)}.plan.txt"
    if not qt.inside(run_dir.resolve(), sd) or run_dir.resolve().parent != sd or not qt.inside(path.resolve(), run_dir.resolve()):
        raise qt.InputError("plan sidecar path escapes the state directory")
    return path


def caps_hash(caps: dict) -> str:
    canon = json.dumps({k: caps.get(k) for k in CAPS_KEYS}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


def valid_base(b) -> bool:
    return b is None or b == {"type": "default"} or (
        isinstance(b, dict) and set(b) == {"type", "issue"} and b["type"] == "stack" and qt.is_int(b["issue"]) and b["issue"] > 0)


def validate_state(st) -> list:
    """Every schema problem of a state document ([] when valid)."""
    p = []
    if not isinstance(st, dict):
        return ["state is not an object"]
    if set(st) != set(STATE_KEYS):
        return [f"state keys differ from the schema: {sorted(set(st) ^ set(STATE_KEYS))}"]
    if st["schema"] != STATE_SCHEMA:
        p.append("schema is not legion-state/v1")
    if not isinstance(st["run_id"], str) or not qt.RUN_ID_RE.fullmatch(st["run_id"]):
        p.append("run_id is malformed")
    if st["mechanism"] not in MECHANISMS:
        p.append("mechanism is invalid")
    if not isinstance(st["chain"], bool):
        p.append("chain must be true or false")
    for k in ("started_at", "updated_at"):
        if not isinstance(st[k], str) or parse_iso(st[k]) is None:
            p.append(f"{k} is not an ISO time")
    if st["status"] not in RUN_STATUSES:
        p.append("status is invalid")
    caps = st["caps"]
    if not isinstance(caps, dict) or set(caps) != set(CAPS_KEYS):
        p.append("caps keys differ from the schema")
    else:
        if not (qt.is_int(caps["max_issues"]) and 1 <= caps["max_issues"] <= MAX_ISSUES_HARD):
            p.append("caps.max_issues out of range")
        if not (qt.is_int(caps["wave_size"]) and 1 <= caps["wave_size"] <= WAVE_SIZE_MAX):
            p.append("caps.wave_size out of range")
        for k in ("ceiling_usd", "child_cap_usd", "wave_cap_usd"):
            if not is_cap(caps[k]):
                p.append(f"caps.{k} must be null or greater than 0")
    sp = st["spend"]
    if not isinstance(sp, dict) or set(sp) != {"since", "last_usd", "wave_costs", "child_costs"} \
            or not isinstance(sp["since"], str) or parse_iso(sp["since"]) is None \
            or (sp["last_usd"] is not None and not (qt.is_number(sp["last_usd"]) and sp["last_usd"] >= 0)) \
            or not isinstance(sp["wave_costs"], list) or not isinstance(sp["child_costs"], list) \
            or not all(qt.is_number(x) and x >= 0 for x in sp["wave_costs"] + sp["child_costs"]):
        p.append("spend is malformed")
    kids = st["children"]
    if not isinstance(kids, list):
        p.append("children must be a list")
        kids = []
    elif len(kids) > MAX_CHILDREN:
        p.append("too many children")
    numbers, branches, trees = set(), set(), set()
    for c in kids:
        if not isinstance(c, dict) or not set(CHILD_KEYS) <= set(c) <= set(CHILD_KEYS + CHILD_OPTIONAL_KEYS):
            p.append("a child has keys that differ from the schema")
            continue
        if c.get("started_at") is not None and (not isinstance(c["started_at"], str) or parse_iso(c["started_at"]) is None):
            p.append(f"child {str(c['number'])[:10]}: started_at must be null or an ISO time")
        n = c["number"]
        tag = f"child {str(n)[:10]}"
        if not (qt.is_int(n) and n > 0) or n in numbers:
            p.append("child numbers must be unique positive integers")
        numbers.add(n)
        if c["status"] not in CHILD_STATUSES:
            p.append(f"{tag}: invalid status")
        if c["rank"] is not None and not qt.is_int(c["rank"]):
            p.append(f"{tag}: rank must be null or an integer")
        if c["kind"] is not None and c["kind"] not in qt.KINDS:
            p.append(f"{tag}: invalid kind")
        if c["wave"] is not None and not (qt.is_int(c["wave"]) and c["wave"] > 0):
            p.append(f"{tag}: wave must be null or a positive integer")
        if not valid_base(c["base"]):
            p.append(f"{tag}: invalid base")
        if c["branch"] is not None:
            if not (isinstance(c["branch"], str) and qt.BRANCH_RE.fullmatch(c["branch"])):
                p.append(f"{tag}: invalid branch")
            elif c["branch"] in branches:
                p.append(f"{tag}: branch is shared with another child")
            else:
                branches.add(c["branch"])
        if c["worktree"] is not None:
            w = c["worktree"]
            if not isinstance(w, str) or not w.strip() or len(w) > 400 or any(ord(ch) < 32 for ch in w):
                p.append(f"{tag}: invalid worktree")
            elif norm_text_path(w).rstrip("/").lower() in trees:
                p.append(f"{tag}: worktree is shared with another child")
            else:
                trees.add(norm_text_path(w).rstrip("/").lower())
        if c["pr"] is not None and not (qt.is_int(c["pr"]) and c["pr"] > 0):
            p.append(f"{tag}: pr must be null or a positive integer")
        if c["reason"] is not None and not (isinstance(c["reason"], str) and len(c["reason"]) <= 200):
            p.append(f"{tag}: reason must be null or a string of at most 200 characters")
        if c["spend_usd"] is not None and not (qt.is_number(c["spend_usd"]) and c["spend_usd"] >= 0):
            p.append(f"{tag}: invalid spend_usd")
    waves = st["waves"]
    if not isinstance(waves, list):
        p.append("waves must be a list")
        waves = []
    for idx, w in enumerate(waves, 1):
        if not isinstance(w, dict) or not set(WAVE_KEYS) <= set(w) <= set(WAVE_KEYS + WAVE_OPTIONAL_KEYS) \
                or w["n"] != idx \
                or not isinstance(w["children"], list) or not all(qt.is_int(x) and x in numbers for x in w["children"]) \
                or w["status"] not in WAVE_STATUSES \
                or (w.get("started_at") is not None and (not isinstance(w["started_at"], str)
                                                         or parse_iso(w["started_at"]) is None)):
            p.append("waves must be {n, children, status[, started_at]} numbered 1..n over known children")
            break
    ap = st["approvals"]
    if not isinstance(ap, list) or not all(qt.valid_approval_record(a) for a in ap):
        p.append("approvals are malformed")
    return p


def read_state(root: Path, run_id: str) -> dict:
    path = state_path(root, run_id)
    try:
        if path.stat().st_size > MAX_STATE_BYTES:
            raise qt.StateError("state file is over 400 KB")
        st = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise qt.StateError(f"no state file for run {run_id}")
    except (OSError, ValueError) as e:
        raise qt.StateError(f"state file unreadable: {e.__class__.__name__}")
    problems = validate_state(st)
    if problems:
        raise qt.StateError("state invalid: " + "; ".join(problems))
    if st["run_id"] != run_id:
        raise qt.StateError("state run_id does not match its file name")
    if caps_hash(st["caps"]) != st["caps_hash"]:
        raise qt.StateError("caps changed in-run: start a fresh run")
    return st


def serialize_state(st: dict) -> str:
    text = json.dumps(st, indent=2, ensure_ascii=False) + "\n"
    if len(text.encode("utf-8")) > MAX_STATE_BYTES:
        raise qt.StateError("state would exceed the 400 KB cap")
    return text


def new_child(number, rank, kind, wave, base, status="queued", reason=None) -> dict:
    return {"number": number, "wave": wave, "rank": rank, "kind": kind, "status": status, "branch": None,
            "base": base, "worktree": None, "pr": None, "spend_usd": None,
            "reason": qt.safe_text(reason, 200) if reason else None, "started_at": None}


def cmd_state_init(args, cfg) -> int:
    root = config_root(args)
    now = qt.now_from(args.now)
    lc = legion_config(cfg)
    mechanism = args.mechanism if args.mechanism is not None else lc["mechanism"]
    if mechanism not in SUPPORTED_MECHANISMS:
        raise qt.InputError(f"mechanism '{mechanism}' is contract-only in this release; use 'agent'")
    max_issues = lc["max_issues"] if args.max_issues is None else lower_int(args.max_issues, "--max-issues", lc["max_issues"])
    wave_size = lc["wave_size"] if args.wave_size is None else lower_int(args.wave_size, "--wave-size", lc["wave_size"])
    try:
        ceiling = number_or(args.ceiling_usd, "none", "--ceiling-usd")
    except _CtInputError as e:
        raise qt.InputError(str(e))
    if ceiling is not None and ceiling <= 0:
        raise qt.InputError("--ceiling-usd must be greater than 0 or 'none'")
    cfg_ceiling = config_ceiling(cfg)
    if cfg_ceiling is not None:
        if ceiling is not None and ceiling > cfg_ceiling:
            raise qt.InputError(f"--ceiling-usd is above the configured ceiling {cfg_ceiling}; it can only lower")
        ceiling = cfg_ceiling if ceiling is None else ceiling
    if args.enumerate and ceiling is None:
        emit({"decision": "refuse", "reason": "no-budget-cap",
              "reasons": ["no-budget-cap: an enumerated run needs a hard USD bound; pass --ceiling-usd X "
                          "(parse-args caps.ceiling_usd) or configure a budget ceiling"]})
        return EXIT_REFUSE
    child_cap = lower_cap(None if args.child_cap_usd is None else positive_number(args.child_cap_usd, "--child-cap-usd"),
                          "--child-cap-usd", lc["child_cap_usd"])
    wave_cap = lower_cap(None if args.wave_cap_usd is None else positive_number(args.wave_cap_usd, "--wave-cap-usd"),
                         "--wave-cap-usd", lc["wave_cap_usd"])
    plan = qt.load_json(args.plan, "plan")
    problems = validate_plan(plan)
    if problems:
        raise qt.InputError("; ".join(problems))
    driven = [c for w in plan["waves"] for c in w["children"]]
    if len(driven) > max_issues:
        raise qt.InputError(f"the plan drives {len(driven)} issues, above the cap of {max_issues}")
    if any(len(w["children"]) > wave_size for w in plan["waves"]):
        raise qt.InputError(f"a plan wave is larger than the wave size {wave_size}")
    run_id = args.run_id if args.run_id is not None else f"{now.strftime('%Y%m%dT%H%MZ')}-{os.urandom(2).hex()}"
    path = state_path(root, run_id)
    caps = {"max_issues": max_issues, "wave_size": wave_size, "ceiling_usd": ceiling, "child_cap_usd": child_cap,
            "wave_cap_usd": wave_cap}
    children = []
    for w in plan["waves"]:
        for c in w["children"]:
            children.append(new_child(c["number"], c.get("rank"), c.get("kind"), w["n"], c["base"]))
    for d in plan["deferred"]:
        children.append(new_child(d["number"], None, None, None, None, status="deferred", reason=d["reason"]))
    st = {"schema": STATE_SCHEMA, "run_id": run_id, "mechanism": mechanism, "chain": bool(args.chain),
          "started_at": qt.iso_z(now), "updated_at": qt.iso_z(now), "status": "active", "caps": caps,
          "caps_hash": caps_hash(caps), "spend": {"since": qt.iso_z(now), "last_usd": None, "wave_costs": [], "child_costs": []},
          "waves": [{"n": w["n"], "children": [c["number"] for c in w["children"]], "status": "pending",
                     "started_at": None}
                    for w in plan["waves"]],
          "children": children, "approvals": []}
    problems = validate_state(st)
    if problems:
        raise qt.InputError("; ".join(problems))
    text = serialize_state(st)
    with qt.state_lock(path):
        qt.atomic_write(path, text, exclusive=True)
    emit({"run_id": run_id, "path": path.relative_to(Path(root).resolve()).as_posix(), "status": "active",
          "children": len(driven), "deferred": len(plan["deferred"]), "not_driven": list(plan["not_driven"])})
    return EXIT_OK


def cmd_state_show(args, cfg) -> int:
    root = config_root(args)
    st = read_state(root, args.run_id)
    if args.plan_of is None:
        emit(st)
        return EXIT_OK
    if not any(c["number"] == args.plan_of for c in st["children"]):
        raise qt.InputError(f"no child #{args.plan_of}")
    path = plan_sidecar_path(root, args.run_id, args.plan_of)
    try:
        if path.stat().st_size > MAX_PLAN_CHARS * 4:
            raise qt.StateError("stored plan is over the size cap")
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise qt.StateError(f"no stored approved plan for child #{args.plan_of}: re-ask CHECKPOINT 1")
    except (OSError, ValueError) as e:
        raise qt.StateError(f"stored plan unreadable: {e.__class__.__name__}")
    emit({"run_id": args.run_id, "child": args.plan_of, "plan": text})
    return EXIT_OK


def summarize_child(c: dict) -> dict:
    return dict(c)


def apply_advance(st: dict, a: dict, now) -> dict:
    """Return the advanced copy of `st` for the option dict `a`; raise on any illegal change."""
    qt.validate_approval(a.get("approval_id"), a.get("approval_scope"), a.get("approval_words"))
    st = copy.deepcopy(st)
    if st["status"] in TERMINAL_RUN_STATUSES:
        raise qt.TransitionError(f"run is {st['status']}; a finished run cannot change")
    if a.get("child") is None and a.get("to") is not None:
        a = dict(a, run_status=a["to"], to=None)
    if a.get("run_status") is not None:
        cur, new = st["status"], a["run_status"]
        if new not in RUN_STATUSES or new not in RUN_TRANSITIONS.get(cur, ()):
            raise qt.TransitionError(f"illegal run transition {cur} -> {new}")
        if new == "complete" and any(c["status"] not in TERMINAL_CHILD_STATUSES + ("halted",) for c in st["children"]):
            raise qt.TransitionError("a run cannot complete while a child is still in flight")
        st["status"] = new
    if a.get("wave_status") is not None:
        if a.get("wave") is None:
            raise qt.InputError("--wave-status needs --wave N")
        hit = [w for w in st["waves"] if w["n"] == a["wave"]]
        if not hit:
            raise qt.InputError(f"no wave {a['wave']}")
        if a["wave_status"] not in WAVE_STATUSES:
            raise qt.InputError(f"--wave-status must be one of {', '.join(WAVE_STATUSES)}")
        hit[0]["status"] = a["wave_status"]
        if a["wave_status"] == "active" and hit[0].get("started_at") is None:
            hit[0]["started_at"] = qt.iso_z(now)  # first start only: a resume keeps the original S_wave window
    child_opts = ("to", "branch", "base", "worktree", "pr", "reason", "spend_usd")
    if a.get("child") is None:
        if any(a.get(o) is not None for o in child_opts):
            raise qt.InputError("child options need --child N")
    else:
        hit = [c for c in st["children"] if c["number"] == a["child"]]
        if not hit:
            raise qt.InputError(f"no child #{a['child']}")
        c = hit[0]
        if a.get("wave") is not None and c["wave"] != a["wave"]:
            raise qt.InputError(f"child #{c['number']} is not in wave {a['wave']}")
        if a.get("to") is not None:
            cur, new = c["status"], a["to"]
            if new not in CHILD_STATUSES or new not in CHILD_TRANSITIONS.get(cur, ()):
                raise qt.TransitionError(f"illegal child transition {cur} -> {new}")
            if new == "claimed" and isinstance(c["base"], dict) and c["base"].get("type") == "stack":
                parent = next((x for x in st["children"] if x["number"] == c["base"]["issue"]), None)
                if parent is None or parent["status"] != "pr-open":
                    raise qt.TransitionError(f"child #{c['number']} stacks on #{c['base']['issue']}, which is not pr-open: "
                                             f"defer it with needs-merge:#{c['base']['issue']} instead of claiming it")
            c["status"] = new
            if new == "claimed" and c.get("started_at") is None:
                c["started_at"] = qt.iso_z(now)  # S_child window starts at the first claim
        if a.get("branch") is not None:
            c["branch"] = a["branch"]
        if a.get("worktree") is not None:
            c["worktree"] = a["worktree"]
        if a.get("pr") is not None:
            c["pr"] = a["pr"]
        if a.get("reason") is not None:
            c["reason"] = qt.safe_text(a["reason"], 200)
        if a.get("spend_usd") is not None:
            c["spend_usd"] = a["spend_usd"]
        # --base: stack bases are set at state-init; an empty base stores {"type":"default"}.
        if a.get("base") is not None:
            if not qt.BRANCH_RE.fullmatch(a["base"]):
                raise qt.InputError("--base is not a valid branch name")
            if c["base"] is None:
                c["base"] = {"type": "default"}
    if a.get("last_usd") is not None:
        st["spend"]["last_usd"] = a["last_usd"]
    if a.get("approval_id") is not None:
        st["approvals"].append({"id": qt.safe_text(a["approval_id"], 80), "scope": qt.safe_text(a.get("approval_scope") or "", 200),
                                "words": qt.safe_text(a.get("approval_words") or "", 500), "at": qt.iso_z(now)})
    st["spend"]["child_costs"] = [c["spend_usd"] for c in st["children"] if c["spend_usd"] is not None]
    st["spend"]["wave_costs"] = [round(sum(c["spend_usd"] or 0 for c in st["children"] if c["number"] in w["children"]), 6)
                                 for w in st["waves"]]
    st["updated_at"] = qt.iso_z(now)
    problems = validate_state(st)
    if problems:
        raise qt.InputError("; ".join(problems))
    return st


def cmd_state_advance(args, cfg) -> int:
    root = config_root(args)
    path = state_path(root, args.run_id)
    opts = {"child": args.child, "to": args.to, "wave": args.wave, "wave_status": args.wave_status,
            "run_status": None, "branch": args.branch, "base": args.base, "worktree": args.worktree,
            "pr": args.pr, "reason": args.reason, "spend_usd": args.spend_usd, "last_usd": args.last_usd,
            "approval_id": args.approval_id, "approval_scope": args.approval_scope, "approval_words": args.approval_words}
    if opts["branch"] is not None and not qt.BRANCH_RE.fullmatch(opts["branch"]):
        raise qt.InputError("--branch is not a valid branch name")
    if opts["pr"] is not None and opts["pr"] < 1:
        raise qt.InputError("--pr must be a positive integer")
    for name in ("spend_usd", "last_usd"):
        if opts[name] is not None and (not math.isfinite(opts[name]) or opts[name] < 0):
            raise qt.InputError(f"--{name.replace('_', '-')} must be a finite number >= 0")
    if opts["child"] is not None and opts["child"] < 1:
        raise qt.InputError("--child must be a positive integer")
    now = qt.now_from(args.now)
    plan_text = None
    if args.plan_text is not None:
        if opts["child"] is None or opts["to"] != "plan-approved":
            raise qt.InputError("--plan-text needs --child N --to plan-approved (the approved plan is stored at approval)")
        plan_text = read_text(args.plan_text).replace("\r\n", "\n").replace("\r", "\n")
        if not plan_text.strip() or len(plan_text) > MAX_PLAN_CHARS:
            raise qt.InputError(f"--plan-text must be non-empty and at most {MAX_PLAN_CHARS} characters")
        if not plan_text.endswith("\n"):
            plan_text += "\n"
    with qt.state_lock(path):
        st = read_state(root, args.run_id)
        new = apply_advance(st, opts, now)
        if plan_text is not None:
            # the sidecar is written BEFORE the state: a crash between the two leaves the child `awaiting-plan`, which
            # resume re-asks and re-stores; the reverse order could leave a `plan-approved` child with no plan text.
            qt.atomic_write(plan_sidecar_path(root, args.run_id, opts["child"]), plan_text)
        qt.atomic_write(path, serialize_state(new))
    if opts["child"] is not None:
        emit(next(c for c in new["children"] if c["number"] == opts["child"]))
    else:
        emit({"run_id": new["run_id"], "status": new["status"], "waves": new["waves"]})
    return EXIT_OK


# --- gate ------------------------------------------------------------------------------------------------

def current_wave_number(st: dict):
    """The wave being gated: the first wave that is not `done` (None when every wave is done)."""
    return next((w["n"] for w in st["waves"] if w["status"] != "done"), None)


def started_before_current_wave(st: dict) -> int:
    """Children that STARTED in waves earlier than the wave being gated.

    The total gate runs once at each wave start and asks "may one more child begin?" for the next wave's first
    child, so the current wave's own in-flight children (claimed already, or still in flight on a resume) must not
    count against `max_issues`: counting them would trip `queue-cap` mid-wave and on every resume.
    """
    cur = current_wave_number(st)
    return sum(1 for c in st["children"]
               if c["wave"] is not None and (cur is None or c["wave"] < cur)
               and c["status"] not in ("queued", "deferred", "skipped"))


def rename_reason(reason: str, own: str) -> str:
    return {"no-allowance": "no-cap", "ceiling": own}.get(reason, reason)


def cmd_gate(args, cfg) -> int:
    root = config_root(args)
    st = read_state(root, args.run_id)
    scope = args.scope
    if scope == "total" and (args.wave is not None or args.child is not None):
        raise qt.InputError("--wave and --child are not used with --scope total")
    if scope == "wave" and (args.wave is None or args.child is not None):
        raise qt.InputError("--scope wave needs --wave N and no --child")
    if scope == "child" and args.child is None:
        raise qt.InputError("--scope child needs --child N")
    if args.max_issues is not None and scope != "total":
        raise qt.InputError("--max-issues applies to --scope total only")
    try:
        spent = number_or(args.spent_usd, "unknown", "--spent-usd")
        argv_cap = None if args.cap_usd is None else positive_number(args.cap_usd, "--cap-usd")
    except _CtInputError as e:
        raise qt.InputError(str(e))
    caps, kids = st["caps"], st["children"]
    own = {"total": "ceiling", "wave": "wave-cap", "child": "child-cap"}[scope]
    if scope == "total":
        ceiling = lower_cap(argv_cap, "--cap-usd", caps["ceiling_usd"])
        max_issues = caps["max_issues"] if args.max_issues is None else lower_int(args.max_issues, "--max-issues", caps["max_issues"])
        started = started_before_current_wave(st)
        costs = [c["spend_usd"] for c in kids if c["spend_usd"] is not None]
        k = min(caps["wave_size"], sum(1 for c in kids if c["status"] == "queued"))
        result, code = qt.gate_decision("wave", ceiling, spent, started, max_issues, [max(costs) * k] if costs and k else [])
        remaining, reason, raw = result["remaining_usd"], result["reason"], result["decision"]
    elif scope == "wave":
        wave = next((w for w in st["waves"] if w["n"] == args.wave), None)
        if wave is None:
            raise qt.InputError(f"no wave {args.wave}")
        cap = lower_cap(argv_cap, "--cap-usd", caps["wave_cap_usd"])
        members = [c for c in kids if c["number"] in wave["children"]]
        costs = [c["spend_usd"] for c in members if c["spend_usd"] is not None]
        k = sum(1 for c in members if c["status"] in NOT_STARTED)
        result, code = decide(cap, spent, 1, 1, [max(costs) * k] if costs and k else [])
        remaining, reason, raw = result["remaining_usd"], result["reason"], result["decision"]
    else:
        if not any(c["number"] == args.child for c in kids):
            raise qt.InputError(f"no child #{args.child}")
        cap = lower_cap(argv_cap, "--cap-usd", caps["child_cap_usd"])
        result, code = decide(cap, spent, 1, 1, [])
        remaining, reason, raw = result["remaining_usd"], result["reason"], result["decision"]
    emit({"decision": {"continue": "go"}.get(raw, raw), "scope": scope, "reason": rename_reason(reason, own),
          "remaining_usd": remaining})
    return code


# --- state-reentry ---------------------------------------------------------------------------------------

def scan_runs(root: Path) -> tuple:
    sd = state_dir(Path(root).resolve())
    runs, warnings = [], []
    if not sd.is_dir():
        return runs, warnings
    for f in sorted(sd.glob("*.json")):
        if not f.is_file():  # a run directory of plan sidecars is never a state file
            continue
        try:
            runs.append(read_state(root, f.stem))
        except qt.ToolError as e:
            warnings.append(f"{f.name}: skipped ({str(e)[:80]})")
    return runs, warnings


def reentry(root: Path, run_id, now) -> tuple:
    runs, warnings = scan_runs(root)
    captain_runs, cap_warnings = qt.scan_runs(root)
    warnings += [f"captain {w}" for w in cap_warnings]
    window = timedelta(minutes=qt.ORPHAN_MINUTES)

    def age_of(st):
        return now - (parse_iso(st["updated_at"]) or now)

    recent = [r for r in runs if r["status"] == "active" and age_of(r) <= window]
    old = sorted((r for r in runs if r["status"] == "active" and age_of(r) > window),
                 key=lambda r: r["updated_at"], reverse=True)
    cap_recent = [r for r in captain_runs if r["status"] == "active" and age_of(r) <= window]
    if cap_recent:
        return {"decision": "refuse", "run_id": run_id, "warnings": warnings,
                "reasons": [f"a Captain run is active: {cap_recent[0]['run_id']}"]}, EXIT_REFUSE
    if run_id is not None:
        st = read_state(root, run_id)
        others = [r["run_id"] for r in recent if r["run_id"] != run_id]
        if others:
            return {"decision": "refuse", "run_id": run_id, "warnings": warnings,
                    "reasons": [f"another Legion run is active: {others[0]}"]}, EXIT_REFUSE
        if st["status"] in RESUMABLE_RUN_STATUSES or (st["status"] == "active" and age_of(st) > window):
            return {"decision": "resume", "run_id": run_id, "warnings": warnings}, EXIT_OK
        why = "the run is active and recent (possible concurrent run)" if st["status"] == "active" \
            else f"a run with status {st['status']} cannot be resumed"
        return {"decision": "refuse", "run_id": run_id, "warnings": warnings, "reasons": [why]}, EXIT_REFUSE
    if recent:
        return {"decision": "refuse", "run_id": recent[0]["run_id"], "warnings": warnings,
                "reasons": ["an active Legion run exists (possible loop re-fire or concurrent run)"]}, EXIT_REFUSE
    if old:
        return {"decision": "orphaned", "run_id": old[0]["run_id"], "warnings": warnings}, EXIT_OK
    return {"decision": "new", "run_id": None, "warnings": warnings}, EXIT_OK


def cmd_state_reentry(args, cfg) -> int:
    result, code = reentry(config_root(args), args.run_id, qt.now_from(args.now))
    emit(result)
    return code


# --- cli -------------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-root", help="directory holding kingdom.config.json and .claude/state (default: auto-detect)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("parse-args")
    p.add_argument("--text", required=True, help="the arguments string, or - for stdin")
    p.set_defaults(fn=cmd_parse_args)
    p = sub.add_parser("plan")
    p.add_argument("--input", required=True, help="queue/v1 select output; path, or - for stdin")
    p.add_argument("--wave-size", type=int)
    p.add_argument("--max-issues", type=int)
    p.add_argument("--chain", action="store_true")
    p.add_argument("--mode", choices=MODES, default="supervised")
    p.set_defaults(fn=cmd_plan)
    p = sub.add_parser("render-table")
    p.add_argument("--plan", required=True, help="legion-plan/v1 JSON; path, or - for stdin")
    p.set_defaults(fn=cmd_render_table)
    p = sub.add_parser("conflict")
    p.add_argument("--plans", required=True, help="{children:[{number, rank, wave, plan}]}; path, or - for stdin")
    p.add_argument("--prior", help="earlier-wave unmerged children, same shape; path, or - for stdin")
    p.set_defaults(fn=cmd_conflict)
    p = sub.add_parser("confine-check")
    p.add_argument("--input", required=True, help="before/after snapshots; path, or - for stdin")
    p.set_defaults(fn=cmd_confine_check)
    p = sub.add_parser("gate")
    p.add_argument("--run-id", required=True, help="caps come from this run's verified state (exit 3 on tamper)")
    p.add_argument("--scope", required=True, choices=SCOPES)
    p.add_argument("--wave", type=int)
    p.add_argument("--child", type=int)
    p.add_argument("--spent-usd", required=True)
    p.add_argument("--cap-usd", help="may only lower the scope's frozen cap")
    p.add_argument("--max-issues", type=int, help="total scope only; may only lower the frozen cap")
    p.set_defaults(fn=cmd_gate)
    p = sub.add_parser("state-init")
    p.add_argument("--plan", required=True, help="legion-plan/v1 JSON; path, or - for stdin")
    p.add_argument("--run-id")
    p.add_argument("--mechanism", choices=MECHANISMS)
    p.add_argument("--chain", action="store_true")
    p.add_argument("--enumerate", action="store_true",
                   help="the run enumerates (no named ids): refuse with exit 7 no-budget-cap when no USD ceiling results")
    p.add_argument("--max-issues", type=int)
    p.add_argument("--wave-size", type=int)
    p.add_argument("--ceiling-usd", default="none")
    p.add_argument("--child-cap-usd")
    p.add_argument("--wave-cap-usd")
    p.add_argument("--now")
    p.set_defaults(fn=cmd_state_init)
    p = sub.add_parser("state-show")
    p.add_argument("--run-id", required=True)
    p.add_argument("--plan-of", type=int, metavar="N", help="print child N's stored approved plan text instead of the state")
    p.set_defaults(fn=cmd_state_show)
    p = sub.add_parser("state-advance")
    p.add_argument("--run-id", required=True)
    p.add_argument("--child", type=int)
    p.add_argument("--to")
    p.add_argument("--wave", type=int)
    p.add_argument("--wave-status")
    p.add_argument("--branch")
    p.add_argument("--base")
    p.add_argument("--worktree")
    p.add_argument("--pr", type=int)
    p.add_argument("--reason")
    p.add_argument("--spend-usd", type=float)
    p.add_argument("--last-usd", type=float)
    p.add_argument("--approval-id")
    p.add_argument("--approval-scope")
    p.add_argument("--approval-words")
    p.add_argument("--plan-text", help="with --child N --to plan-approved: store the approved plan text (path, or - for "
                                       "stdin) as <state dir>/<run-id>/child-N.plan.txt")
    p.add_argument("--now")
    p.set_defaults(fn=cmd_state_advance)
    p = sub.add_parser("state-reentry")
    p.add_argument("--run-id")
    p.add_argument("--now")
    p.set_defaults(fn=cmd_state_reentry)
    return ap


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    if _IMPORT_ERROR is not None:
        print(f"cannot import queue_tools, retro_tools or conclave_tools: {_IMPORT_ERROR}", file=sys.stderr)
        return EXIT_BAD
    argv = list(sys.argv[1:] if argv is None else argv)
    if "parse-args" in argv:
        argv = qt.fix_text_argument(argv)
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config_root)
    except (OSError, ValueError) as e:
        return fail(f"config error: {e}", EXIT_BAD)
    try:
        return args.fn(args, cfg)
    except qt.ToolError as e:
        return fail(str(e), e.code)
    except (OSError, ValueError) as e:
        return fail(f"{e.__class__.__name__}: {e}", EXIT_BAD)


if __name__ == "__main__":
    sys.exit(main())
