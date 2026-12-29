#!/usr/bin/env python3
"""Deterministic helpers for the Captain skill (stdlib only).

Read-only except `state-init` and `state-advance`, which write only inside the gitignored
`.claude/state/captain/` directory (path-confined, atomic, size-capped). `wait` only sleeps.

Subcommands:
  parse-args --text <str|->                   split `$ARGUMENTS` into a JSON object; refuse loop-ish forms
  select --input F|- [--me L] [--approver L ...] [--now ISO] [--max-issues N]
                                              enumerate, filter and prioritize issues into queue/v1
  claim-check --comments F|- --run-id R --by captain|legion [--approver L ...] [--now ISO]
                                              claim status of one issue
  infer-kind --title T [--labels a,b] [--body-file F|-]
                                              agent-type inference
  drive-gate --phase pre|issue|repoll|wave --ceiling-usd X|none --spent-usd X|unknown --started N
             --max-issues M [--issue-costs a,b]
             or, with --run-id R, caps come from the verified state file and --ceiling-usd/--max-issues
             may only lower them (raising is exit 2; a tampered state is exit 3)
                                              pure stop/ask/continue decision
  chain --plan F|- [--issue-states F|-]       execution order and branch bases for a Conclave plan
  render --class C --field k=v ... [--body-file F|-]
                                              deterministic text for a standing-consent class
  render-check --class C --text F|- [--allow-mention LOGIN]
                                              grammar check before a standing-consent post
  parse-reply --comments F|- --run-id R --cp <issue>:<k> --approver L ... [--me L]
                                              read the King's async answer
  state-init ...                              create the run state file
  state-show --run-id R [--summary]           read and verify state
  state-advance --run-id R ...                validated transition or field update
  state-reentry [--resume R] [--now ISO]      refuse concurrent or re-fired runs (Captain and Legion)
  wait --seconds N                            bounded sleep (cap 600)

Global option (before the subcommand): --config-root DIR  read kingdom.config.json from DIR and keep state
under DIR. Every file argument accepts `-` for stdin. Time-dependent subcommands accept --now ISO.

Exit codes:
| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | render-check violations |
| 2 | bad input (includes a flag that tries to raise a cap) |
| 3 | state file unreadable, invalid, or caps tampered |
| 4 | illegal state transition or lock conflict |
| 5 | gate stop, or the repoll bound reached |
| 6 | gate ask (spend unmeasurable) |
| 7 | refusal (loop-ish invocation, or an active Captain or Legion run exists) |
"""
import argparse
import copy
import hashlib
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

_IMPORT_ERROR = None
try:
    from retro_tools import emit, fail, parse_iso, read_text, redact
    from conclave_tools import InputError as _CtInputError
    from conclave_tools import cfg_get, compute_ceiling, decide, load_config, number_or
except ImportError as _e:  # pragma: no cover - exercised by a test that blocks the import
    _IMPORT_ERROR = _e

import config_resolver  # noqa: E402

# --- frozen interface constants (the docs and the skill must agree with these) ---------------------------

SCHEMA_VERSION = "queue/v1"
CHAIN_SCHEMA = "chain/v1"
STATE_SCHEMA = "captain-state/v1"

EXIT_OK, EXIT_LINT, EXIT_BAD, EXIT_STATE, EXIT_TRANSITION, EXIT_STOP, EXIT_ASK, EXIT_REFUSE = range(8)
EXIT_CODES = {
    0: "ok",
    1: "render-check violations",
    2: "bad input (includes a flag that tries to raise a cap)",
    3: "state file unreadable, invalid, or caps tampered",
    4: "illegal state transition or lock conflict",
    5: "gate stop, or the repoll bound reached",
    6: "gate ask (spend unmeasurable)",
    7: "refusal (loop-ish invocation, or an active Captain or Legion run exists)",
}

CONSENT_CLASSES = ("claim", "release", "park", "milestone", "checkpoint")
KINDS = ("implement", "investigate", "docs")
REFUSAL_FLAGS = ("--loop", "--cron", "--schedule", "--background", "--unattended", "--every", "--daemon")
GATE_PHASES = ("pre", "issue", "repoll", "wave")
MODES = ("supervised", "semi-unattended")
STATE_KINDS = ("queue", "plan")

RUN_STATUSES = ("active", "paused", "stopped", "done", "ceiling-stop", "refused")
RUN_TRANSITIONS = {
    "active": ("paused", "stopped", "done", "ceiling-stop"),
    "paused": ("active", "stopped"),
}
ITEM_STATUSES = ("queued", "claimed", "planning", "awaiting-plan", "implementing", "reviewing", "awaiting-pr",
                 "pr-open", "parked", "done", "skipped", "failed")
ITEM_TRANSITIONS = {
    "queued": ("claimed", "skipped", "parked"),
    "claimed": ("planning", "parked", "failed"),
    "planning": ("awaiting-plan", "done", "parked", "failed"),
    "awaiting-plan": ("planning", "implementing", "done", "parked", "failed"),
    "implementing": ("reviewing", "failed"),
    "reviewing": ("implementing", "awaiting-pr", "failed"),
    "awaiting-pr": ("pr-open", "failed"),
    "parked": ("planning", "awaiting-plan", "skipped", "failed"),
}
TERMINAL_ITEM_STATUSES = ("pr-open", "done", "skipped", "failed")
RETRO_STATES = ("due", "deferred", "done", "skipped")
PRIORITIES = ("P0", "P1", "P2", "P3")

STATE_KEYS = ("schema", "run_id", "mode", "kind", "plan_issue", "started_at", "updated_at", "status", "caps",
              "caps_hash", "waits", "spend", "items", "approvals")
CAPS_KEYS = ("max_issues", "ceiling_usd", "repoll_minutes", "max_repolls")
ITEM_KEYS = ("key", "number", "task", "title", "prio", "kind", "status", "branch", "base", "pr", "park_reason",
             "resume_at", "checkpoint", "spend_usd", "retro")
CHECKPOINT_KEYS = ("id", "url", "at")
APPROVAL_KEYS = ("id", "scope", "words", "at")

MAX_STATE_BYTES = 400 * 1024
MAX_LINE_CHARS = 2000
MAX_CHECKPOINT_CHARS = 30000
ORPHAN_MINUTES = 120
WAIT_CAP_SECONDS = 600
LOCK_STALE_SECONDS = 300
MAX_ISSUES_HARD = 25
STATE_DIR_REL = (".claude", "state", "captain")
LEGION_STATE_DIR_REL = (".claude", "state", "legion")

RUN_ID_RE = re.compile(r"[A-Za-z0-9._-]{1,80}")
TS_RE = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ")
RUN = r"[A-Za-z0-9._-]+"
TS = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
TEXT = r"[A-Za-z0-9 .,:;#()/_-]"
BRANCH_RE = re.compile(r"[A-Za-z0-9._/-]{1,100}")
HANDLE_RE = re.compile(r"[A-Za-z0-9-]{1,39}")

CLAIM_MARKER_RE = re.compile(rf"<!-- kingdom-claim v1 run=({RUN}) by=(captain|legion) at=({TS}) -->")
RELEASE_MARKER_RE = re.compile(rf"<!-- kingdom-claim-release v1 run=({RUN}) at=({TS}) -->")
PARK_MARKER_RE = re.compile(rf"<!-- kingdom-captain v1 kind=park run=({RUN}) at=({TS}) -->")
MILESTONE_MARKER_RE = re.compile(rf"<!-- kingdom-captain v1 kind=milestone run=({RUN}) at=({TS}) -->")
CHECKPOINT_MARKER_RE = re.compile(
    rf"<!-- kingdom-captain v1 kind=checkpoint run=({RUN}) cp=([1-9]\d*):([A-Za-z0-9._-]+) hash=([0-9a-f]{{12}}) "
    rf"at=({TS}) -->")
CHECKPOINT_PREFIX = "<!-- kingdom-captain v1 kind=checkpoint "
CHECKPOINT_LAST_LINE = "Reply on a new comment: approve | amend <text> | reject <reason>."
CLAIM_BODY_RES = (re.compile(r"Grabbing this\."), re.compile(r"Grabbing this; branch [A-Za-z0-9._/-]{1,100}\."))
RELEASE_BODY_RE = re.compile(rf"Released: {TEXT}{{1,120}}")
PARK_BODY_RE = re.compile(rf"Parked: {TEXT}{{1,120}}")
PARK_RESUME_RE = re.compile(r"Resume with /captain --resume [A-Za-z0-9._-]+")
MILESTONE_HEAD_RE = re.compile(rf"Dev log: {TEXT}{{1,80}}")
MILESTONE_LINE_RE = re.compile(rf"(?:Branch|Base|Sha|PR|Status): {TEXT}{{1,160}}")
MENTION_RE = re.compile(r"(?<![\w@])@([A-Za-z0-9][A-Za-z0-9-]*)")

BLOCKED_LINE_RE = re.compile(r"Blocked by #(\d+)\s*", re.I)
BRANCH_ISSUE_RE = re.compile(r"^[^/]+/(\d+)-")
KIND_LINE_RE = re.compile(r"Kind:\s*(investigate|implement|docs)\s*", re.I)
TITLE_INVESTIGATE_RE = re.compile(r"(?:investigate|diagnose|why\b|root cause|spike)", re.I)
INSTRUCTION_MENTIONS = (".claude/", "claude.md", "kingdom.config")

REPLY_WORDS = (
    (re.compile(r"(?:approved?|yes)\b", re.I), "approve"),
    (re.compile(r"(?:reject(?:ed)?|no|stop)\b", re.I), "reject"),
    (re.compile(r"(?:amend|change[sd]?)\b", re.I), "amend"),
)


# --- errors and small helpers ----------------------------------------------------------------------------

class ToolError(Exception):
    code = EXIT_BAD


class InputError(ToolError, ValueError):
    code = EXIT_BAD


class StateError(ToolError):
    code = EXIT_STATE


class TransitionError(ToolError):
    code = EXIT_TRANSITION


class StopError(ToolError):
    code = EXIT_STOP


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def now_from(text) -> datetime:
    if text is None:
        return datetime.now(timezone.utc)
    dt = parse_iso(text) if isinstance(text, str) else None
    if dt is None:
        raise InputError("--now must be ISO-8601")
    return dt.astimezone(timezone.utc)


def safe_text(value, limit: int) -> str:
    """One redacted line of at most `limit` chars; the raw line is capped before redact scans it."""
    if not isinstance(value, str):
        return ""
    line = " ".join(value[:MAX_LINE_CHARS].split())
    return redact(line)[:limit]


def has_visible_text(s) -> bool:
    return isinstance(s, str) and any(c.isprintable() and not c.isspace() for c in s)


APPROVAL_LIMITS = (("id", 80), ("scope", 200), ("words", 500))


def valid_approval_record(a) -> bool:
    return (isinstance(a, dict) and set(a) == set(APPROVAL_KEYS)
            and all(isinstance(a[k], str) and has_visible_text(a[k]) and len(a[k]) <= n for k, n in APPROVAL_LIMITS))


def validate_approval(approval_id, approval_scope, approval_words) -> None:
    if approval_id is None and approval_scope is None and approval_words is None:
        return
    for flag, value, limit in (("id", approval_id, 80), ("scope", approval_scope, 200), ("words", approval_words, 500)):
        if not has_visible_text(safe_text(value, limit)):
            raise InputError(f"--approval-{flag} must be non-empty when recording an approval")


def load_json(spec: str, label: str):
    try:
        return json.loads(read_text(spec))
    except (OSError, ValueError) as e:
        raise InputError(f"cannot read {label}: {e.__class__.__name__}: {e}")


def names_of(items, key: str) -> list:
    """Names from a list of strings or {key: str} objects."""
    out = []
    for it in items or []:
        v = it.get(key) if isinstance(it, dict) else it
        if isinstance(v, str) and v:
            out.append(v)
    return out


def author_of(comment: dict):
    a = comment.get("author")
    v = a.get("login") if isinstance(a, dict) else a
    return v.lower() if isinstance(v, str) and v else None


def comment_time(comment: dict):
    t = comment.get("createdAt")
    return parse_iso(t) if isinstance(t, str) else None


def ordered_comments(comments) -> list:
    """Comments in time order (stable; an unparseable time sorts last)."""
    if not isinstance(comments, list) or not all(isinstance(c, dict) for c in comments):
        raise InputError("comments must be a list of objects")
    far = datetime.max.replace(tzinfo=timezone.utc)
    keyed = [((comment_time(c) or far), i, c) for i, c in enumerate(comments)]
    return [c for _, _, c in sorted(keyed, key=lambda x: (x[0], x[1]))]


def body_of(comment: dict) -> str:
    b = comment.get("body")
    return b if isinstance(b, str) else ""


def cap_int(value, label: str, lo: int, hi: int) -> int:
    if not is_int(value) or not lo <= value <= hi:
        raise InputError(f"{label} must be an integer between {lo} and {hi}")
    return value


def config_max_issues(cfg: dict) -> int:
    return cap_int(cfg_get(cfg, "captain.max_issues", 5), "captain.max_issues", 1, MAX_ISSUES_HARD)


# --- parse-args ------------------------------------------------------------------------------------------

def parse_arguments(text: str, cfg: dict) -> tuple:
    """Return (result, exit code). Exit 7 carries {decision: refuse, reasons}; bad input raises InputError."""
    tokens = text.split()
    reasons = []
    for tok in tokens:
        low = tok.lower()
        flag = low.split("=", 1)[0]
        if flag in REFUSAL_FLAGS:
            reasons.append(f"refused: '{flag}' asks for a loop, schedule or unattended run")
        elif low == "/loop" or low.startswith("/loop"):
            reasons.append("refused: '/loop' re-fires the command; the Captain never runs under a loop")
    if reasons:
        return {"decision": "refuse", "reasons": sorted(set(reasons))}, EXIT_REFUSE
    default_max = config_max_issues(cfg)
    out = {"plan": None, "semi_unattended": False, "max_issues": default_max, "cap_usd": None, "dry_run": False,
           "resume": None}
    i = 0

    def value(name: str, inline):
        nonlocal i
        if inline is not None:
            return inline
        if i + 1 >= len(tokens) or tokens[i + 1].startswith("--"):
            raise InputError(f"{name} needs a value")
        i += 1
        return tokens[i]

    while i < len(tokens):
        name, eq, inline = tokens[i].partition("=")
        inline = inline if eq else None
        if name == "--semi-unattended" and inline is None:
            out["semi_unattended"] = True
        elif name == "--dry-run" and inline is None:
            out["dry_run"] = True
        elif name == "--plan":
            raw = value(name, inline)
            if not re.fullmatch(r"#?[1-9]\d*", raw):
                raise InputError("--plan needs a positive issue number (for example 12 or #12)")
            out["plan"] = int(raw.lstrip("#"))
        elif name == "--max-issues":
            raw = value(name, inline)
            if not re.fullmatch(r"-?\d+", raw):
                raise InputError("--max-issues needs a whole number")
            n = int(raw)
            if n <= 0:
                raise InputError("--max-issues must be greater than 0")
            if n > default_max:
                raise InputError(f"--max-issues {n} is above captain.max_issues {default_max}; it can only lower")
            out["max_issues"] = n
        elif name == "--cap-usd":
            raw = value(name, inline)
            try:
                v = float(raw)
            except ValueError:
                raise InputError("--cap-usd needs a number greater than 0")
            if not math.isfinite(v) or v <= 0:
                raise InputError("--cap-usd needs a number greater than 0")
            out["cap_usd"] = v
        elif name == "--resume":
            raw = value(name, inline)
            if not RUN_ID_RE.fullmatch(raw):
                raise InputError("--resume needs a run id (letters, digits, . _ -)")
            out["resume"] = raw
        elif tokens[i].startswith("-"):
            raise InputError(f"unknown flag {name}")
        else:
            raise InputError("/captain takes no issue ids or free text; use --plan <issue> for a plan")
        i += 1
    if out["resume"] is not None and out["plan"] is not None:
        raise InputError("--resume cannot be combined with --plan")
    return out, EXIT_OK


def cmd_parse_args(args, cfg) -> int:
    text = read_text("-") if args.text == "-" else args.text
    result, code = parse_arguments(text, cfg)
    emit(result)
    return code


# --- infer-kind ------------------------------------------------------------------------------------------

def infer_kind(title: str, labels, body: str) -> dict:
    lab = {x.lower() for x in labels}
    for line in body.splitlines():
        if len(line) <= MAX_LINE_CHARS:
            m = KIND_LINE_RE.fullmatch(line.strip())
            if m:
                return {"kind": m.group(1).lower(), "reason": "explicit-kind-line", "confidence": "high"}
    if TITLE_INVESTIGATE_RE.match(title.strip()):
        return {"kind": "investigate", "reason": "title-investigate", "confidence": "high"}
    if "docs" in lab:
        hay = (title + "\n" + body).lower()
        if any(x in hay for x in INSTRUCTION_MENTIONS):
            return {"kind": "implement", "reason": "instruction-files-are-code", "confidence": "high"}
        return {"kind": "docs", "reason": "docs-label", "confidence": "high"}
    if "bug" in lab:
        return {"kind": "implement", "reason": "bug-label", "confidence": "high"}
    if "enhancement" in lab:
        return {"kind": "implement", "reason": "enhancement-label", "confidence": "high"}
    return {"kind": "implement", "reason": "default-no-type-label", "confidence": "low"}


def cmd_infer_kind(args, cfg) -> int:
    body = read_text(args.body_file) if args.body_file else ""
    labels = [x.strip() for x in (args.labels or "").split(",") if x.strip()]
    emit(infer_kind(args.title, labels, body))
    return EXIT_OK


# --- claim-check -----------------------------------------------------------------------------------------

def evaluate_claims(comments, allowed: set, now: datetime, ttl_hours: int, run_id=None, by=None) -> dict:
    """Pure claim resolution. Only first-characters markers from `allowed` authors count."""
    ignored, claims = 0, []
    for c in ordered_comments(comments):
        lead = body_of(c).lstrip()
        if not lead.startswith("<!-- kingdom-claim"):
            continue
        first = lead.split("\n", 1)[0].rstrip()
        cm, rm = CLAIM_MARKER_RE.fullmatch(first), RELEASE_MARKER_RE.fullmatch(first)
        if author_of(c) not in allowed or not (cm or rm):
            ignored += 1
            continue
        if rm:
            claims = [x for x in claims if x["run"] != rm.group(1)]
        else:
            claims.append({"run": cm.group(1), "by": cm.group(2), "at": cm.group(3), "created": comment_time(c)})
    far = datetime.max.replace(tzinfo=timezone.utc)
    claims.sort(key=lambda x: (x["created"] or far, x["run"]))
    winner = claims[0] if claims else None
    status = "free"
    if winner is not None:
        own = [x for x in claims if run_id is not None and x["run"] == run_id and (by is None or x["by"] == by)]
        if own and winner is own[0]:
            status = "mine"
        elif own:
            status = "lost"
        elif winner["created"] is not None and now - winner["created"] > timedelta(hours=ttl_hours):
            status = "stale"
        else:
            status = "held"
    holder = {"run": winner["run"], "by": winner["by"], "at": winner["at"]} if winner else None
    return {"status": status, "holder": holder, "ignored_markers": ignored}


def approver_set(approvers, me) -> set:
    out = {a.lower() for a in (approvers or []) if isinstance(a, str) and a}
    if me:
        out.add(me.lower())
    return out


def cmd_claim_check(args, cfg) -> int:
    if not RUN_ID_RE.fullmatch(args.run_id):
        raise InputError("--run-id must match [A-Za-z0-9._-]+")
    ttl = cap_int(cfg_get(cfg, "queue.claim_ttl_hours", 24), "queue.claim_ttl_hours", 1, 100000)
    comments = load_json(args.comments, "comments")
    emit(evaluate_claims(comments, approver_set(args.approver, args.me), now_from(args.now), ttl, args.run_id, args.by))
    return EXIT_OK


# --- select ----------------------------------------------------------------------------------------------

def normalize_issue(raw) -> dict:
    if not isinstance(raw, dict) or not is_int(raw.get("number")) or raw["number"] < 1:
        raise InputError("every issue needs an integer 'number'")
    blocked = raw.get("blocked_by") or []
    if not isinstance(blocked, list) or not all(is_int(b) and b > 0 for b in blocked):
        raise InputError(f"issue #{raw['number']}: blocked_by must be a list of issue numbers")
    comments = raw.get("comments") or []
    if not isinstance(comments, list) or not all(isinstance(c, dict) for c in comments):
        raise InputError(f"issue #{raw['number']}: comments must be a list of objects")
    return {"number": raw["number"], "title": raw["title"] if isinstance(raw.get("title"), str) else "",
            "state": str(raw.get("state") or "open").lower(), "labels": names_of(raw.get("labels"), "name"),
            "assignees": names_of(raw.get("assignees"), "login"), "createdAt": raw.get("createdAt"),
            "body": raw["body"] if isinstance(raw.get("body"), str) else "", "comments": comments,
            "blocked_by": list(blocked)}


def declared_blockers(issue: dict) -> list:
    found = set(issue["blocked_by"])
    texts = [issue["body"]] + [body_of(c) for c in issue["comments"]]
    for text in texts:
        for line in text.split("\n"):
            m = BLOCKED_LINE_RE.fullmatch(line.rstrip("\r"))
            if m:
                found.add(int(m.group(1)))
    return sorted(found)


def select_queue(doc, cfg: dict, me, approvers, now: datetime, max_issues=None) -> dict:
    if isinstance(doc, list):
        doc = {"issues": doc}
    if not isinstance(doc, dict) or not isinstance(doc.get("issues"), list):
        raise InputError("input must be a list of issues or an object with an 'issues' list")
    issues = [normalize_issue(x) for x in doc["issues"]]
    if len({i["number"] for i in issues}) != len(issues):
        raise InputError("issue numbers must be unique")
    states = doc.get("blocker_states") or {}
    if not isinstance(states, dict):
        raise InputError("blocker_states must be an object")
    prs = doc.get("open_prs") or []
    if not isinstance(prs, list) or not all(isinstance(p, dict) and is_int(p.get("number")) for p in prs):
        raise InputError("open_prs must be a list of {number, headRefName}")
    if max_issues is not None:
        cap_int(max_issues, "--max-issues", 1, config_max_issues(cfg))
    pr_for = {}
    for p in prs:
        m = BRANCH_ISSUE_RE.match(p.get("headRefName") if isinstance(p.get("headRefName"), str) else "")
        if m:
            pr_for.setdefault(int(m.group(1)), []).append(p["number"])
    skip_labels = {x.lower() for x in (cfg_get(cfg, "queue.skip_labels", []) or [])}
    special = {x.lower() for x in (cfg_get(cfg, "labels.conclave", ""), cfg_get(cfg, "execution_log.label", ""),
                                   cfg_get(cfg, "release.label", "")) if x}
    prio_keys = sorted(cfg_get(cfg, "labels.priority", {}) or {})
    ttl = cap_int(cfg_get(cfg, "queue.claim_ttl_hours", 24), "queue.claim_ttl_hours", 1, 100000)
    limit = cap_int(cfg_get(cfg, "queue.max_enumerate", 50), "queue.max_enumerate", 1, 200)
    allowed = approver_set(approvers, me)
    known_state = {str(i["number"]): i["state"] for i in issues}
    queue, skipped, stale, unresolved, warnings = [], [], [], set(), []
    for it in issues:
        n, reasons = it["number"], []
        if it["state"] == "closed":
            reasons.append("state:closed")
        for name in it["labels"]:
            low = name.lower()
            if low in special:
                reasons.append(f"special-label:{name}")
            elif low in skip_labels:
                reasons.append(f"label:{name}")
        for pr in sorted(pr_for.get(n, [])):
            reasons.append(f"open-pr:#{pr}")
        blockers = declared_blockers(it)
        for m in blockers:
            st = str(states.get(str(m), known_state.get(str(m), ""))).lower()
            if st == "closed":
                continue
            reasons.append(f"blocked-by:#{m}")
            if st != "open":
                unresolved.add(m)
        for login in it["assignees"]:
            if login.lower() not in allowed:
                reasons.append(f"assigned:{login}")
        claim = evaluate_claims(it["comments"], allowed, now, ttl)
        if claim["status"] == "held":
            reasons.append(f"claimed:{claim['holder']['by']}:{claim['holder']['run']}")
        elif claim["status"] == "stale":
            reasons.append(f"stale-claim:{claim['holder']['run']}")
            stale.append({"number": n, "holder": claim["holder"]})
        title = safe_text(it["title"], 120)
        if reasons:
            skipped.append({"number": n, "title": title, "reasons": reasons})
            continue
        ranks = [prio_keys.index(x) for x in prio_keys if x in {lab.upper() for lab in it["labels"]}]
        if len(ranks) > 1:
            warnings.append(f"#{n}: several priority labels; using {prio_keys[min(ranks)]}")
        rank = min(ranks) if ranks else len(prio_keys)
        created = parse_iso(it["createdAt"]) if isinstance(it["createdAt"], str) else None
        if created is None:
            warnings.append(f"#{n}: createdAt missing or invalid; sorted last within its priority")
        kind = infer_kind(it["title"], it["labels"], it["body"])
        queue.append({
            "number": n, "title": title, "priority": prio_keys[rank] if ranks else None, "rank": rank,
            "created_at": it["createdAt"] if created is not None else None, "kind": kind["kind"],
            "kind_reason": kind["reason"], "claim": {"status": "free"}, "blocked_by": blockers,
            "_key": (rank, 1 if created is None else 0, created.timestamp() if created else 0.0, n)})
    queue.sort(key=lambda q: q["_key"])
    for q in queue:
        del q["_key"]
    if max_issues is not None and len(queue) > max_issues:
        warnings.append(f"{len(queue) - max_issues} workable issue(s) beyond --max-issues {max_issues} are not driven")
        queue = queue[:max_issues]
    truncated = len(issues) >= limit
    if truncated:
        warnings.append(f"input holds {len(issues)} issues, at or above queue.max_enumerate {limit}; "
                        "more open issues may exist")
    warnings.sort()
    skipped.sort(key=lambda s: s["number"])
    stale.sort(key=lambda s: s["number"])
    return {"schema": SCHEMA_VERSION, "me": me or None, "queue": queue, "skipped": skipped, "stale_claims": stale,
            "unresolved_blockers": sorted(unresolved), "truncated_possible": truncated, "warnings": warnings,
            "counts": {"input": len(issues), "queue": len(queue), "skipped": len(skipped)}}


def cmd_select(args, cfg) -> int:
    doc = load_json(args.input, "input")
    emit(select_queue(doc, cfg, args.me, args.approver, now_from(args.now), args.max_issues))
    return EXIT_OK


# --- drive-gate ------------------------------------------------------------------------------------------

def gate_decision(phase: str, ceiling, spent, started: int, max_issues: int, issue_costs=()) -> tuple:
    if phase not in GATE_PHASES:
        raise InputError(f"phase must be one of {', '.join(GATE_PHASES)}")
    for label, v in (("--started", started), ("--max-issues", max_issues)):
        if not is_int(v):
            raise InputError(f"{label} must be an integer")
    if started < 0 or max_issues < 1:
        raise InputError("--started must be >= 0 and --max-issues >= 1")
    result, code = decide(ceiling, spent, started + 1, max_issues, list(issue_costs))
    if result["reason"] == "rounds":
        result["reason"] = "queue-cap"
    result["issues_left"] = max(0, max_issues - started)
    result["phase"] = phase
    return result, code


def cmd_drive_gate(args, cfg) -> int:
    try:
        spent = number_or(args.spent_usd, "unknown", "--spent-usd")
        costs = [number_or(c, "", "--issue-costs") for c in args.issue_costs.split(",") if c.strip()]
        argv_ceiling = number_or(args.ceiling_usd, "none", "--ceiling-usd") if args.ceiling_usd is not None else None
    except _CtInputError as e:
        raise InputError(str(e))
    if args.run_id is None:
        if args.ceiling_usd is None or args.max_issues is None:
            raise InputError("--ceiling-usd and --max-issues are required without --run-id")
        ceiling, max_issues = argv_ceiling, args.max_issues
    else:
        caps = read_state(config_root(args), args.run_id)["caps"]
        ceiling, max_issues = caps["ceiling_usd"], caps["max_issues"]
        if args.ceiling_usd is not None:
            if ceiling is not None and (argv_ceiling is None or argv_ceiling > ceiling):
                raise InputError("--ceiling-usd can only lower the run's frozen ceiling")
            ceiling = argv_ceiling
        if args.max_issues is not None:
            if not is_int(args.max_issues) or args.max_issues > max_issues:
                raise InputError("--max-issues can only lower the run's frozen cap")
            max_issues = args.max_issues
    result, code = gate_decision(args.phase, ceiling, spent, args.started, max_issues, costs)
    emit(result)
    return code


# --- chain -----------------------------------------------------------------------------------------------

def chain_plan(plan, states) -> dict:
    if not isinstance(plan, dict) or not isinstance(plan.get("tasks"), list) or not plan["tasks"]:
        raise InputError("plan must be the JSON of `conclave_tools.py tasks` (an object with a tasks list)")
    states = states or {}
    if not isinstance(states, dict):
        raise InputError("issue states must be an object keyed by issue number")
    tasks = {}
    for t in plan["tasks"]:
        if not isinstance(t, dict) or not isinstance(t.get("id"), str) or not re.fullmatch(r"T[1-9]\d*", t["id"]):
            raise InputError("every task needs an id like T1")
        if t["id"] in tasks:
            raise InputError(f"duplicate task id {t['id']}")
        if t.get("issue") is not None and not is_int(t["issue"]):
            raise InputError(f"{t['id']}: issue must be an integer or null")
        if not isinstance(t.get("deps"), list) or not all(isinstance(d, str) for d in t["deps"]):
            raise InputError(f"{t['id']}: deps must be a list of task ids")
        tasks[t["id"]] = t
    for t in tasks.values():
        for d in t["deps"]:
            if d not in tasks:
                raise InputError(f"{t['id']}: dependency {d} is not a task of this plan")

    def action_of(t) -> str:
        if t.get("issue") is None:
            return "create"
        st = states.get(str(t["issue"])) or {}
        if str(st.get("state", "")).lower() == "closed":
            return "skip-closed"
        if st.get("has_open_pr") is True:
            return "skip-has-pr"
        return "adopt"

    actions = {k: action_of(t) for k, t in tasks.items()}

    def rank(k) -> tuple:
        p = tasks[k].get("prio")
        return (PRIORITIES.index(p) if p in PRIORITIES else len(PRIORITIES), int(k[1:]))

    remaining, done, order = set(tasks), set(), []
    while remaining:
        ready = sorted((k for k in remaining if all(d in done for d in tasks[k]["deps"])), key=rank)
        if not ready:
            raise InputError("the plan's dependencies contain a cycle")
        order.append(ready[0])
        done.add(ready[0])
        remaining.discard(ready[0])
    position = {k: i + 1 for i, k in enumerate(order)}

    ancestors = {}

    def anc(k) -> set:
        if k not in ancestors:
            acc = set()
            for d in tasks[k]["deps"]:
                acc.add(d)
                acc |= anc(d)
            ancestors[k] = acc
        return ancestors[k]

    steps = []
    for k in order:
        t = tasks[k]
        considered = [d for d in t["deps"] if tasks[d].get("kind") in ("implement", "docs")
                      and actions[d] not in ("skip-closed", "skip-has-pr")]
        if not considered:
            base = {"type": "default"}
        elif len(considered) == 1:
            base = {"type": "stack", "task": considered[0]}
        else:
            tip = [d for d in considered if all(o == d or o in anc(d) for o in considered)]
            base = {"type": "stack", "task": tip[0]} if tip else {"type": "wait", "tasks": sorted(considered, key=position.get)}
        steps.append({"task": k, "issue": t.get("issue"), "title": safe_text(t.get("title", ""), 120),
                      "kind": t.get("kind"), "prio": t.get("prio"), "size": t.get("size"), "deps": list(t["deps"]),
                      "base": base, "action": actions[k], "order": position[k]})
    warnings = []
    marker = plan.get("marker") if isinstance(plan.get("marker"), dict) else {}
    if marker.get("status") in ("ceiling-stop", "rounds-stop"):
        warnings.append("flagged-plan")
    return {"schema": CHAIN_SCHEMA, "steps": steps, "warnings": warnings}


def cmd_chain(args, cfg) -> int:
    plan = load_json(args.plan, "plan")
    states = load_json(args.issue_states, "issue states") if args.issue_states else None
    emit(chain_plan(plan, states))
    return EXIT_OK


# --- render and render-check -----------------------------------------------------------------------------

def checkpoint_hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def checkpoint_lines(text: str) -> list:
    """The lines of a posted comment body, normalized the way render-check and parse-reply both read them."""
    norm = text.replace("\r\n", "\n")
    if norm.endswith("\n"):
        norm = norm[:-1]
    return norm.split("\n")


def valid_ts(ts: str) -> bool:
    return bool(TS_RE.fullmatch(ts)) and parse_iso(ts) is not None


def check_text(cls: str, text: str, allow_mention=None) -> list:
    """Every grammar violation of `text` for a standing-consent class (never echoes matched content)."""
    if cls not in CONSENT_CLASSES:
        raise InputError(f"unknown class '{cls[:30]}'; expected one of {', '.join(CONSENT_CLASSES)}")
    out = []
    lines = checkpoint_lines(text)
    long_lines = {i for i, ln in enumerate(lines) if len(ln) > MAX_LINE_CHARS}
    for i in sorted(long_lines):
        out.append(f"line {i + 1} is over {MAX_LINE_CHARS} characters")
    for i, ln in enumerate(lines):
        if i not in long_lines and redact(ln) != ln:
            out.append(f"line {i + 1} holds secret-like or home-path content")
    first = lines[0] if 0 not in long_lines else ""
    marker_re = {"claim": CLAIM_MARKER_RE, "release": RELEASE_MARKER_RE, "park": PARK_MARKER_RE,
                 "milestone": MILESTONE_MARKER_RE, "checkpoint": CHECKPOINT_MARKER_RE}[cls]
    m = marker_re.fullmatch(first)
    if not m:
        out.append(f"line 1 must be the {cls} marker")
    else:
        groups = m.groups()
        at = groups[-1] if cls != "checkpoint" else groups[4]
        if not valid_ts(at):
            out.append("marker timestamp is not a valid ISO UTC time")
    body = lines[1:]
    if cls == "checkpoint":
        payload = "\n".join(body)
        if len(payload) > MAX_CHECKPOINT_CHARS:
            out.append(f"payload is over {MAX_CHECKPOINT_CHARS} characters")
        if m and checkpoint_hash(payload) != m.group(4):
            out.append("marker hash does not match the payload")
        if not body or body[-1] != CHECKPOINT_LAST_LINE:
            out.append("last line must be the exact reply instruction")
        allowed = (allow_mention or "").lower()
        for i, ln in enumerate(body, 2):
            if i - 1 in long_lines:
                continue
            for mention in MENTION_RE.findall(ln):
                if mention.lower() != allowed:
                    out.append(f"line {i} holds an @ mention that is not allowed")
                    break
        return sorted(set(out))
    limits = {"claim": 1, "release": 1, "park": 2, "milestone": 5}
    if len(body) > limits[cls]:
        out.append(f"at most {limits[cls]} body line(s) allowed for the {cls} class")
    for i, ln in enumerate(body, 2):
        if i - 1 in long_lines:
            continue
        pos = i - 2
        if cls == "claim":
            ok = any(r.fullmatch(ln) for r in CLAIM_BODY_RES)
        elif cls == "release":
            ok = bool(RELEASE_BODY_RE.fullmatch(ln))
        elif cls == "park":
            ok = bool(PARK_BODY_RE.fullmatch(ln)) if pos == 0 else bool(PARK_RESUME_RE.fullmatch(ln))
        else:
            ok = bool(MILESTONE_HEAD_RE.fullmatch(ln)) if pos == 0 else bool(MILESTONE_LINE_RE.fullmatch(ln))
        if not ok:
            out.append(f"line {i} does not match the {cls} body grammar")
    if not body:
        out.append(f"the {cls} class needs a body line")
    return sorted(set(out))


def render_text(cls: str, fields: dict, body: str, now: datetime) -> str:
    if cls not in CONSENT_CLASSES:
        raise InputError(f"unknown class '{cls[:30]}'; expected one of {', '.join(CONSENT_CLASSES)}")
    at = fields.get("at") or iso_z(now)
    run = fields.get("run", "")

    def need(name: str) -> str:
        if not fields.get(name):
            raise InputError(f"--field {name}=... is required for the {cls} class")
        return fields[name]

    if cls == "claim":
        branch = fields.get("branch")
        marker = f"<!-- kingdom-claim v1 run={need('run')} by={fields.get('by', 'captain')} at={at} -->"
        lines = [marker, f"Grabbing this; branch {branch}." if branch else "Grabbing this."]
    elif cls == "release":
        lines = [f"<!-- kingdom-claim-release v1 run={need('run')} at={at} -->", f"Released: {need('reason')}"]
    elif cls == "park":
        lines = [f"<!-- kingdom-captain v1 kind=park run={need('run')} at={at} -->", f"Parked: {need('reason')}"]
        if fields.get("resume"):
            lines.append(f"Resume with /captain --resume {fields['resume']}")
    elif cls == "milestone":
        lines = [f"<!-- kingdom-captain v1 kind=milestone run={need('run')} at={at} -->", f"Dev log: {need('log')}"]
        for key, label in (("branch", "Branch"), ("base", "Base"), ("sha", "Sha"), ("pr", "PR"), ("status", "Status")):
            if fields.get(key):
                lines.append(f"{label}: {fields[key]}")
    else:
        cp = need("cp")
        if not re.fullmatch(r"[1-9]\d*:[A-Za-z0-9._-]+", cp):
            raise InputError("--field cp=<issue>:<k> is malformed")
        payload_lines = []
        if fields.get("mention"):
            payload_lines.append(f"@{fields['mention']}")
        payload_lines.extend(body.replace("\r\n", "\n").rstrip("\n").split("\n") if body.strip() else [])
        payload_lines.append(CHECKPOINT_LAST_LINE)
        payload = "\n".join(payload_lines)
        marker = (f"<!-- kingdom-captain v1 kind=checkpoint run={need('run')} cp={cp} "
                  f"hash={checkpoint_hash(payload)} at={at} -->")
        lines = [marker, payload]
    text = "\n".join(lines)
    problems = check_text(cls, text, fields.get("mention"))
    if problems:
        raise InputError("; ".join(problems))
    return text


def parse_fields(pairs) -> dict:
    out = {}
    for p in pairs or []:
        k, eq, v = p.partition("=")
        if not eq or not re.fullmatch(r"[a-z_]+", k):
            raise InputError(f"--field needs key=value, got '{p[:30]}'")
        out[k] = v
    return out


def cmd_render(args, cfg) -> int:
    body = read_text(args.body_file) if args.body_file else ""
    sys.stdout.write(render_text(args.cls, parse_fields(args.field), body, now_from(args.now)) + "\n")
    return EXIT_OK


def cmd_render_check(args, cfg) -> int:
    problems = check_text(args.cls, read_text(args.text), args.allow_mention)
    emit({"ok": not problems, "class": args.cls, "violations": problems})
    return EXIT_LINT if problems else EXIT_OK


# --- parse-reply -----------------------------------------------------------------------------------------

def edited(comment: dict) -> bool:
    if comment.get("includesCreatedEdit") is True:
        return True
    upd, cre = comment.get("updatedAt"), comment.get("createdAt")
    return isinstance(upd, str) and isinstance(cre, str) and upd != cre


def first_line(text: str) -> str:
    for ln in text.split("\n"):
        if ln.strip():
            return ln.strip()
    return ""


def classify_reply(line: str) -> str:
    for pat, decision in REPLY_WORDS:
        if pat.match(line):
            return decision
    return "unclear"


def parse_reply(comments, run_id: str, cp: str, approvers, me=None) -> dict:
    empty = {"decision": "none", "words": "", "text": "", "reply_url": None, "checkpoint_url": None, "stale": False}
    if not RUN_ID_RE.fullmatch(run_id):
        raise InputError("--run-id must match [A-Za-z0-9._-]+")
    if not re.fullmatch(r"[1-9]\d*:[A-Za-z0-9._-]+", cp):
        raise InputError("--cp must look like <issue>:<k>")
    approved = approver_set(approvers, None)
    if not approved:
        raise InputError("at least one --approver is required")
    poster = approver_set(approvers, me)
    seq = ordered_comments(comments)
    newest = None
    for idx, c in enumerate(seq):
        lead = body_of(c).lstrip()
        if lead.startswith(CHECKPOINT_PREFIX) and author_of(c) in poster:
            m = CHECKPOINT_MARKER_RE.fullmatch(lead.split("\n", 1)[0].rstrip())
            if m:
                newest = (idx, c, m)
    if newest is None:
        return empty
    idx, cp_comment, m = newest
    if m.group(1) != run_id or f"{m.group(2)}:{m.group(3)}" != cp:
        return empty
    url = cp_comment.get("url") if isinstance(cp_comment.get("url"), str) else None
    posted_payload = "\n".join(checkpoint_lines(body_of(cp_comment).lstrip())[1:])
    if edited(cp_comment) or checkpoint_hash(posted_payload) != m.group(4):
        return {**empty, "checkpoint_url": url, "stale": True}
    pick = None
    for c in seq[idx + 1:]:
        if author_of(c) not in approved or body_of(c).lstrip().startswith("<!-- kingdom-"):
            continue
        line = first_line(body_of(c))
        if not line:
            continue
        pick = (classify_reply(line[:MAX_LINE_CHARS]), c, line)
    if pick is None:
        return {**empty, "checkpoint_url": url}
    decision, c, line = pick
    return {"decision": decision, "words": safe_text(line, 500),
            "text": redact("\n".join(ln[:MAX_LINE_CHARS] for ln in body_of(c).split("\n")[:50]))[:500],
            "reply_url": c.get("url") if isinstance(c.get("url"), str) else None, "checkpoint_url": url,
            "stale": False}


def cmd_parse_reply(args, cfg) -> int:
    emit(parse_reply(load_json(args.comments, "comments"), args.run_id, args.cp, args.approver, args.me))
    return EXIT_OK


# --- state -----------------------------------------------------------------------------------------------

def config_root(args) -> Path:
    return Path(args.config_root) if args.config_root else config_resolver.find_root()


def state_dir(root: Path) -> Path:
    return Path(root).joinpath(*STATE_DIR_REL)


def inside(child: Path, parent: Path) -> bool:
    try:
        return os.path.commonpath([str(child), str(parent)]) == str(parent)
    except ValueError:
        return False


def state_path(root: Path, run_id: str) -> Path:
    """Confined path of a run's state file; a bad id or any escape (.., separators, symlinks) is exit 2."""
    if not isinstance(run_id, str) or not RUN_ID_RE.fullmatch(run_id) or set(run_id) <= {"."}:
        raise InputError("run id must match [A-Za-z0-9._-]+ and not be only dots")
    base = Path(root).resolve()
    sd = state_dir(base)
    path = sd / f"{run_id}.json"
    if not inside(sd.resolve(), base) or not inside(path.resolve(), sd.resolve()) or path.resolve().parent != sd.resolve():
        raise InputError("state path escapes the state directory")
    return path


def caps_hash(caps: dict) -> str:
    canon = json.dumps({k: caps.get(k) for k in CAPS_KEYS}, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


def validate_state(st) -> list:
    """Every schema problem of a state document ([] when valid)."""
    p = []
    if not isinstance(st, dict):
        return ["state is not an object"]
    if set(st) != set(STATE_KEYS):
        return [f"state keys differ from the schema: {sorted(set(st) ^ set(STATE_KEYS))}"]
    if st["schema"] != STATE_SCHEMA:
        p.append("schema is not captain-state/v1")
    if not isinstance(st["run_id"], str) or not RUN_ID_RE.fullmatch(st["run_id"]):
        p.append("run_id is malformed")
    if st["mode"] not in MODES:
        p.append("mode is invalid")
    if st["kind"] not in STATE_KINDS:
        p.append("kind is invalid")
    if st["plan_issue"] is not None and not (is_int(st["plan_issue"]) and st["plan_issue"] > 0):
        p.append("plan_issue must be null or a positive integer")
    for k in ("started_at", "updated_at"):
        if not isinstance(st[k], str) or parse_iso(st[k]) is None:
            p.append(f"{k} is not an ISO time")
    if st["status"] not in RUN_STATUSES:
        p.append("status is invalid")
    caps = st["caps"]
    if not isinstance(caps, dict) or set(caps) != set(CAPS_KEYS):
        p.append("caps keys differ from the schema")
    else:
        if not (is_int(caps["max_issues"]) and 1 <= caps["max_issues"] <= MAX_ISSUES_HARD):
            p.append("caps.max_issues out of range")
        if caps["ceiling_usd"] is not None and not (is_number(caps["ceiling_usd"]) and caps["ceiling_usd"] > 0):
            p.append("caps.ceiling_usd must be null or greater than 0")
        if not (is_int(caps["repoll_minutes"]) and 1 <= caps["repoll_minutes"] <= 60):
            p.append("caps.repoll_minutes out of range")
        if not (is_int(caps["max_repolls"]) and 0 <= caps["max_repolls"] <= 24):
            p.append("caps.max_repolls out of range")
    waits = st["waits"]
    if not isinstance(waits, dict) or set(waits) != {"count", "seconds"} \
            or not all(is_int(waits[k]) and waits[k] >= 0 for k in ("count", "seconds")):
        p.append("waits must be {count, seconds} of non-negative integers")
    elif isinstance(caps, dict) and is_int(caps.get("max_repolls")) and waits["count"] > caps["max_repolls"]:
        p.append("waits.count exceeds caps.max_repolls")
    sp = st["spend"]
    if not isinstance(sp, dict) or set(sp) != {"since", "last_usd", "issue_costs"} \
            or not isinstance(sp["since"], str) or parse_iso(sp["since"]) is None \
            or (sp["last_usd"] is not None and not (is_number(sp["last_usd"]) and sp["last_usd"] >= 0)) \
            or not isinstance(sp["issue_costs"], list) \
            or not all(is_number(x) and x >= 0 for x in sp["issue_costs"]):
        p.append("spend is malformed")
    items = st["items"]
    if not isinstance(items, list):
        p.append("items must be a list")
        items = []
    keys = set()
    for it in items:
        if not isinstance(it, dict) or set(it) != set(ITEM_KEYS):
            p.append("an item has keys that differ from the schema")
            continue
        k = it["key"]
        if not isinstance(k, str) or not k or k in keys:
            p.append("item keys must be unique non-empty strings")
        keys.add(k)
        if it["status"] not in ITEM_STATUSES:
            p.append(f"item {str(k)[:20]}: invalid status")
        if it["number"] is not None and not (is_int(it["number"]) and it["number"] > 0):
            p.append(f"item {str(k)[:20]}: number must be null or a positive integer")
        if it["pr"] is not None and not (is_int(it["pr"]) and it["pr"] > 0):
            p.append(f"item {str(k)[:20]}: pr must be null or a positive integer")
        if not isinstance(it["title"], str) or len(it["title"]) > 120:
            p.append(f"item {str(k)[:20]}: title must be a string of at most 120 characters")
        if it["prio"] is not None and it["prio"] not in PRIORITIES:
            p.append(f"item {str(k)[:20]}: invalid prio")
        if it["kind"] is not None and it["kind"] not in KINDS:
            p.append(f"item {str(k)[:20]}: invalid kind")
        for f in ("branch", "base"):
            if it[f] is not None and not (isinstance(it[f], str) and BRANCH_RE.fullmatch(it[f])):
                p.append(f"item {str(k)[:20]}: invalid {f}")
        if it["retro"] is not None and it["retro"] not in RETRO_STATES:
            p.append(f"item {str(k)[:20]}: invalid retro")
        if it["spend_usd"] is not None and not (is_number(it["spend_usd"]) and it["spend_usd"] >= 0):
            p.append(f"item {str(k)[:20]}: invalid spend_usd")
        if it["checkpoint"] is not None and not (isinstance(it["checkpoint"], dict)
                                                 and set(it["checkpoint"]) == set(CHECKPOINT_KEYS)):
            p.append(f"item {str(k)[:20]}: invalid checkpoint")
        if it["status"] == "parked" and it["branch"] is not None:
            p.append(f"item {str(k)[:20]}: an item with a branch cannot be parked")
    ap = st["approvals"]
    if not isinstance(ap, list) or not all(valid_approval_record(a) for a in ap):
        p.append("approvals are malformed")
    return p


def read_state(root: Path, run_id: str) -> dict:
    path = state_path(root, run_id)
    try:
        if path.stat().st_size > MAX_STATE_BYTES:
            raise StateError("state file is over 400 KB")
        st = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise StateError(f"no state file for run {run_id}")
    except (OSError, ValueError) as e:
        raise StateError(f"state file unreadable: {e.__class__.__name__}")
    problems = validate_state(st)
    if problems:
        raise StateError("state invalid: " + "; ".join(problems))
    if st["run_id"] != run_id:
        raise StateError("state run_id does not match its file name")
    if caps_hash(st["caps"]) != st["caps_hash"]:
        raise StateError("caps changed in-run: start a fresh run")
    return st


def serialize_state(st: dict) -> str:
    text = json.dumps(st, indent=2, ensure_ascii=False) + "\n"
    if len(text.encode("utf-8")) > MAX_STATE_BYTES:
        raise StateError("state would exceed the 400 KB cap")
    return text


def atomic_write(path: Path, text: str, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive and path.exists():
        raise TransitionError(f"state file for this run already exists: {path.name}")
    tmp = path.with_name(f".{path.name}.tmp-{os.urandom(3).hex()}")
    try:
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink()


class state_lock:
    """Exclusive lock file next to the state file; a lock older than LOCK_STALE_SECONDS is taken over."""

    def __init__(self, path: Path):
        self.lock = path.with_name(path.name + ".lock")

    def __enter__(self):
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        for _ in range(2):
            try:
                os.close(os.open(self.lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
                return self
            except FileExistsError:
                try:
                    if time.time() - self.lock.stat().st_mtime > LOCK_STALE_SECONDS:
                        self.lock.unlink()
                        continue
                except OSError:
                    continue
                break
        raise TransitionError("another process holds the run's state lock")

    def __exit__(self, *exc):
        try:
            self.lock.unlink()
        except OSError:
            pass
        return False


def new_item(key, number, task, title, prio, kind) -> dict:
    return {"key": key, "number": number, "task": task, "title": safe_text(title, 120),
            "prio": prio if prio in PRIORITIES else None, "kind": kind if kind in KINDS else None,
            "status": "queued", "branch": None, "base": None, "pr": None, "park_reason": None, "resume_at": None,
            "checkpoint": None, "spend_usd": None, "retro": None}


def items_from_input(doc, kind: str) -> list:
    if not isinstance(doc, dict):
        raise InputError("queue input must be the JSON of `select` or `chain`")
    if kind == "queue":
        if doc.get("schema") != SCHEMA_VERSION or not isinstance(doc.get("queue"), list):
            raise InputError("a queue run needs queue/v1 input (the output of `select`)")
        return [new_item(f"#{q['number']}", q["number"], None, q.get("title", ""), q.get("priority"), q.get("kind"))
                for q in doc["queue"] if isinstance(q, dict) and is_int(q.get("number"))]
    if doc.get("schema") != CHAIN_SCHEMA or not isinstance(doc.get("steps"), list):
        raise InputError("a plan run needs chain/v1 input (the output of `chain`)")
    return [new_item(s["task"], s.get("issue"), s["task"], s.get("title", ""), s.get("prio"), s.get("kind"))
            for s in doc["steps"] if isinstance(s, dict) and isinstance(s.get("task"), str)]


def cmd_state_init(args, cfg) -> int:
    root = config_root(args)
    now = now_from(args.now)
    cfg_max = config_max_issues(cfg)
    max_issues = args.max_issues if args.max_issues is not None else cfg_max
    if not is_int(max_issues) or not 1 <= max_issues <= cfg_max:
        raise InputError(f"--max-issues must be between 1 and captain.max_issues ({cfg_max}); it can only lower")
    try:
        ceiling = number_or(args.ceiling_usd, "none", "--ceiling-usd")
    except _CtInputError as e:
        raise InputError(str(e))
    if ceiling is not None and ceiling <= 0:
        raise InputError("--ceiling-usd must be greater than 0 or 'none'")
    try:
        cfg_ceiling = compute_ceiling(cfg, None)["ceiling_usd"]
    except _CtInputError as e:
        raise InputError(str(e))
    if cfg_ceiling is not None:
        if ceiling is not None and ceiling > cfg_ceiling:
            raise InputError(f"--ceiling-usd is above the configured ceiling {cfg_ceiling}; it can only lower")
        ceiling = cfg_ceiling if ceiling is None else ceiling
    repoll = cap_int(cfg_get(cfg, "captain.repoll_minutes", 15), "captain.repoll_minutes", 1, 60)
    max_repolls = cap_int(cfg_get(cfg, "captain.max_repolls", 8), "captain.max_repolls", 0, 24)
    run_id = args.run_id if args.run_id is not None else f"{now.strftime('%Y%m%dT%H%MZ')}-{os.urandom(2).hex()}"
    path = state_path(root, run_id)
    kind = "plan" if args.plan is not None else "queue"
    if args.plan is not None and not (is_int(args.plan) and args.plan > 0):
        raise InputError("--plan must be a positive issue number")
    items = items_from_input(load_json(args.queue, "queue input"), kind)
    not_driven = []
    if kind == "queue" and len(items) > max_issues:
        not_driven = [i["number"] for i in items[max_issues:]]
        items = items[:max_issues]
    caps = {"max_issues": max_issues, "ceiling_usd": ceiling, "repoll_minutes": repoll, "max_repolls": max_repolls}
    st = {"schema": STATE_SCHEMA, "run_id": run_id, "mode": args.mode, "kind": kind, "plan_issue": args.plan,
          "started_at": iso_z(now), "updated_at": iso_z(now), "status": "active", "caps": caps,
          "caps_hash": caps_hash(caps), "waits": {"count": 0, "seconds": 0},
          "spend": {"since": iso_z(now), "last_usd": None, "issue_costs": []}, "items": items, "approvals": []}
    problems = validate_state(st)
    if problems:
        raise InputError("; ".join(problems))
    text = serialize_state(st)
    with state_lock(path):
        atomic_write(path, text, exclusive=True)
    emit({"run_id": run_id, "path": path.relative_to(Path(root).resolve()).as_posix(), "status": "active",
          "items": len(items), "not_driven": not_driven})
    return EXIT_OK


def summarize(st: dict) -> dict:
    counts = {}
    for it in st["items"]:
        counts[it["status"]] = counts.get(it["status"], 0) + 1
    last_known = st["spend"]["last_usd"] is not None
    driven = [i for i in st["items"] if i["status"] not in ("queued", "skipped", "parked") or i["spend_usd"] is not None]
    unmeasured_items = [i["key"] for i in driven if i["spend_usd"] is None]
    if not driven:
        spend_status = "measured" if last_known else "unmeasured"
    elif not unmeasured_items:
        spend_status = "measured"
    elif len(unmeasured_items) < len(driven):
        spend_status = "partial"
    else:
        spend_status = "partial" if last_known else "unmeasured"
    return {"run_id": st["run_id"], "mode": st["mode"], "kind": st["kind"], "status": st["status"],
            "updated_at": st["updated_at"], "caps": st["caps"], "waits": st["waits"], "spend": st["spend"],
            "spend_status": spend_status, "unmeasured_items": unmeasured_items, "counts": counts,
            "items": [{"key": i["key"], "number": i["number"], "status": i["status"], "branch": i["branch"],
                       "pr": i["pr"]} for i in st["items"]]}


def cmd_state_show(args, cfg) -> int:
    st = read_state(config_root(args), args.run_id)
    emit(summarize(st) if args.summary else st)
    return EXIT_OK


def apply_advance(st: dict, a: dict, now: datetime) -> dict:
    """Return the advanced copy of `st` for the option dict `a`; raise on any illegal change."""
    validate_approval(a.get("approval_id"), a.get("approval_scope"), a.get("approval_words"))
    st = copy.deepcopy(st)
    if a.get("run_status") is not None:
        cur, new = st["status"], a["run_status"]
        if new not in RUN_STATUSES or new not in RUN_TRANSITIONS.get(cur, ()):
            raise TransitionError(f"illegal run transition {cur} -> {new}")
        st["status"] = new
    if a.get("wait_seconds") is not None:
        if st["status"] not in ("active", "paused"):
            raise TransitionError("a finished run cannot wait")
        if not is_int(a["wait_seconds"]) or a["wait_seconds"] < 0:
            raise InputError("--wait-seconds must be a non-negative integer")
        if st["waits"]["count"] + 1 > st["caps"]["max_repolls"]:
            raise StopError("the repoll bound is reached; end the run as paused or stopped")
        st["waits"]["count"] += 1
        st["waits"]["seconds"] += a["wait_seconds"]
    if a.get("last_usd") is not None:
        st["spend"]["last_usd"] = a["last_usd"]
    if a.get("approval_id") is not None:
        st["approvals"].append({"id": safe_text(a["approval_id"], 80), "scope": safe_text(a.get("approval_scope") or "", 200),
                                "words": safe_text(a.get("approval_words") or "", 500), "at": iso_z(now)})
    item_opts = ("status", "branch", "base", "pr", "park_reason", "resume_at", "checkpoint_id", "checkpoint_url",
                 "checkpoint_at", "clear_checkpoint", "spend_usd", "retro", "set_issue", "title")
    if a.get("item") is None:
        if any(a.get(o) is not None and a.get(o) is not False for o in item_opts):
            raise InputError("item options need --item KEY")
    else:
        matches = [i for i in st["items"] if i["key"] == a["item"]]
        if not matches:
            raise InputError(f"no item with key {a['item'][:30]}")
        it = matches[0]
        if a.get("status") is not None:
            cur, new = it["status"], a["status"]
            if new not in ITEM_STATUSES or new not in ITEM_TRANSITIONS.get(cur, ()):
                raise TransitionError(f"illegal item transition {cur} -> {new}")
            it["status"] = new
        for opt, field in (("branch", "branch"), ("base", "base")):
            if a.get(opt) is not None:
                it[field] = a[opt]
        if a.get("pr") is not None:
            it["pr"] = a["pr"]
        if a.get("park_reason") is not None:
            it["park_reason"] = safe_text(a["park_reason"], 200)
        if a.get("resume_at") is not None:
            it["resume_at"] = a["resume_at"]
        if a.get("title") is not None:
            it["title"] = safe_text(a["title"], 120)
        if a.get("set_issue") is not None:
            it["number"] = a["set_issue"]
        if a.get("retro") is not None:
            it["retro"] = a["retro"]
        if a.get("spend_usd") is not None:
            it["spend_usd"] = a["spend_usd"]
        if a.get("clear_checkpoint"):
            it["checkpoint"] = None
        if a.get("checkpoint_id") is not None:
            it["checkpoint"] = {"id": safe_text(a["checkpoint_id"], 80), "url": a.get("checkpoint_url"),
                                "at": a.get("checkpoint_at") or iso_z(now)}
        if it["status"] == "parked" and it["branch"] is not None:
            raise TransitionError("an item with a branch cannot be parked")
    st["spend"]["issue_costs"] = [i["spend_usd"] for i in st["items"] if i["spend_usd"] is not None]
    st["updated_at"] = iso_z(now)
    problems = validate_state(st)
    if problems:
        raise InputError("; ".join(problems))
    return st


def cmd_state_advance(args, cfg) -> int:
    root = config_root(args)
    path = state_path(root, args.run_id)
    opts = {k: getattr(args, k) for k in ("run_status", "item", "status", "branch", "base", "pr", "park_reason",
                                          "resume_at", "checkpoint_id", "checkpoint_url", "checkpoint_at",
                                          "clear_checkpoint", "spend_usd", "last_usd", "retro", "set_issue", "title",
                                          "wait_seconds", "approval_id", "approval_scope", "approval_words")}
    for name in ("branch", "base"):
        if opts[name] is not None and not BRANCH_RE.fullmatch(opts[name]):
            raise InputError(f"--{name} is not a valid branch name")
    for name in ("resume_at", "checkpoint_at"):
        if opts[name] is not None and parse_iso(opts[name]) is None:
            raise InputError(f"--{name.replace('_', '-')} must be ISO-8601")
    for name in ("spend_usd", "last_usd"):
        if opts[name] is not None and (not math.isfinite(opts[name]) or opts[name] < 0):
            raise InputError(f"--{name.replace('_', '-')} must be a finite number >= 0")
    now = now_from(args.now)
    with state_lock(path):
        st = read_state(root, args.run_id)
        new = apply_advance(st, opts, now)
        atomic_write(path, serialize_state(new))
    emit(summarize(new))
    return EXIT_OK


# --- state-reentry ---------------------------------------------------------------------------------------

def scan_runs(root: Path) -> tuple:
    sd = state_dir(Path(root).resolve())
    runs, warnings = [], []
    if not sd.is_dir():
        return runs, warnings
    for f in sorted(sd.glob("*.json")):
        try:
            runs.append(read_state(root, f.stem))
        except ToolError as e:
            warnings.append(f"{f.name}: skipped ({str(e)[:80]})")
    return runs, warnings


def scan_legion_active(root: Path) -> tuple:
    """Return (run_id, updated_at-or-None) pairs for Legion state files whose status is `active`, plus warnings.

    Reads only the durable marker Legion writes (`status` and `updated_at` in `.claude/state/legion/<run>.json`);
    it does not re-verify Legion's caps, so a tampered but still-readable file counts as a live run.
    """
    sd = Path(root).resolve().joinpath(*LEGION_STATE_DIR_REL)
    found, warnings = [], []
    if not sd.is_dir():
        return found, warnings
    for f in sorted(sd.glob("*.json")):
        if not f.is_file():
            continue
        try:
            if f.stat().st_size > MAX_STATE_BYTES:
                raise ValueError("over 400 KB")
            st = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(st, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as e:
            warnings.append(f"legion {f.name}: skipped ({e.__class__.__name__})")
            continue
        if st.get("status") == "active":
            found.append((str(st.get("run_id") or f.stem), st.get("updated_at")))
    return found, warnings


def reentry(root: Path, resume, now: datetime) -> tuple:
    runs, warnings = scan_runs(root)
    window = timedelta(minutes=ORPHAN_MINUTES)

    def age_of(st):
        return now - (parse_iso(st["updated_at"]) or now)

    legion_active, legion_warnings = scan_legion_active(root)
    warnings += legion_warnings
    legion_recent = [rid for rid, upd in legion_active
                     if now - ((parse_iso(upd) if isinstance(upd, str) else None) or now) <= window]
    if legion_recent:
        return {"decision": "refuse", "run_id": resume, "warnings": warnings,
                "reasons": [f"a Legion run is active: {legion_recent[0]}"]}, EXIT_REFUSE

    recent = [r for r in runs if r["status"] == "active" and age_of(r) <= window]
    old = sorted((r for r in runs if r["status"] == "active" and age_of(r) > window),
                 key=lambda r: r["updated_at"], reverse=True)
    if resume is not None:
        st = read_state(root, resume)
        others = [r["run_id"] for r in recent if r["run_id"] != resume]
        if others:
            return {"decision": "refuse", "run_id": resume, "warnings": warnings,
                    "reasons": [f"another run is active: {others[0]}"]}, EXIT_REFUSE
        if st["status"] == "paused" or (st["status"] == "active" and age_of(st) > window):
            return {"decision": "resume", "run_id": resume, "warnings": warnings}, EXIT_OK
        why = "the run is active and recent (possible concurrent run)" if st["status"] == "active" \
            else f"a run with status {st['status']} cannot be resumed"
        return {"decision": "refuse", "run_id": resume, "warnings": warnings, "reasons": [why]}, EXIT_REFUSE
    if recent:
        return {"decision": "refuse", "run_id": recent[0]["run_id"], "warnings": warnings,
                "reasons": ["an active run exists (possible loop re-fire or concurrent run)"]}, EXIT_REFUSE
    if old:
        return {"decision": "orphaned", "run_id": old[0]["run_id"], "warnings": warnings}, EXIT_OK
    return {"decision": "new", "run_id": None, "warnings": warnings}, EXIT_OK


def cmd_state_reentry(args, cfg) -> int:
    result, code = reentry(config_root(args), args.resume, now_from(args.now))
    emit(result)
    return code


# --- wait ------------------------------------------------------------------------------------------------

def cmd_wait(args, cfg) -> int:
    n = max(0, min(WAIT_CAP_SECONDS, args.seconds))
    if n:
        time.sleep(n)
    emit({"slept": n})
    return EXIT_OK


# --- cli -------------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-root", help="directory holding kingdom.config.json and .claude/state (default: auto-detect)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("parse-args")
    p.add_argument("--text", required=True, help="the arguments string, or - for stdin")
    p.set_defaults(fn=cmd_parse_args)
    p = sub.add_parser("select")
    p.add_argument("--input", required=True, help="path, or - for stdin")
    p.add_argument("--me")
    p.add_argument("--approver", action="append", default=[])
    p.add_argument("--now")
    p.add_argument("--max-issues", type=int)
    p.set_defaults(fn=cmd_select)
    p = sub.add_parser("claim-check")
    p.add_argument("--comments", required=True, help="path, or - for stdin")
    p.add_argument("--run-id", required=True)
    p.add_argument("--by", required=True, choices=("captain", "legion"))
    p.add_argument("--approver", action="append", default=[])
    p.add_argument("--me")
    p.add_argument("--now")
    p.set_defaults(fn=cmd_claim_check)
    p = sub.add_parser("infer-kind")
    p.add_argument("--title", required=True)
    p.add_argument("--labels", default="")
    p.add_argument("--body-file", help="path, or - for stdin")
    p.set_defaults(fn=cmd_infer_kind)
    p = sub.add_parser("drive-gate")
    p.add_argument("--phase", required=True, choices=GATE_PHASES)
    p.add_argument("--ceiling-usd", help="required without --run-id; with --run-id it can only lower the state's ceiling")
    p.add_argument("--spent-usd", required=True)
    p.add_argument("--started", type=int, required=True)
    p.add_argument("--max-issues", type=int, help="required without --run-id; with --run-id it can only lower the state's cap")
    p.add_argument("--issue-costs", default="")
    p.add_argument("--run-id", help="read the caps from this run's verified state file (exit 3 on tamper)")
    p.set_defaults(fn=cmd_drive_gate)
    p = sub.add_parser("chain")
    p.add_argument("--plan", required=True, help="path, or - for stdin")
    p.add_argument("--issue-states", help="path, or - for stdin")
    p.set_defaults(fn=cmd_chain)
    p = sub.add_parser("render")
    p.add_argument("--class", dest="cls", required=True)
    p.add_argument("--field", action="append", default=[], help="key=value, repeatable")
    p.add_argument("--body-file", help="path, or - for stdin (checkpoint class)")
    p.add_argument("--now")
    p.set_defaults(fn=cmd_render)
    p = sub.add_parser("render-check")
    p.add_argument("--class", dest="cls", required=True)
    p.add_argument("--text", required=True, help="path, or - for stdin")
    p.add_argument("--allow-mention")
    p.set_defaults(fn=cmd_render_check)
    p = sub.add_parser("parse-reply")
    p.add_argument("--comments", required=True, help="path, or - for stdin")
    p.add_argument("--run-id", required=True)
    p.add_argument("--cp", required=True)
    p.add_argument("--approver", action="append", default=[])
    p.add_argument("--me")
    p.set_defaults(fn=cmd_parse_reply)
    p = sub.add_parser("state-init")
    p.add_argument("--queue", required=True, help="select (queue/v1) or chain (chain/v1) JSON; path, or - for stdin")
    p.add_argument("--run-id")
    p.add_argument("--mode", choices=MODES, default="supervised")
    p.add_argument("--plan", type=int)
    p.add_argument("--max-issues", type=int)
    p.add_argument("--ceiling-usd", default="none")
    p.add_argument("--now")
    p.set_defaults(fn=cmd_state_init)
    p = sub.add_parser("state-show")
    p.add_argument("--run-id", required=True)
    p.add_argument("--summary", action="store_true")
    p.set_defaults(fn=cmd_state_show)
    p = sub.add_parser("state-advance")
    p.add_argument("--run-id", required=True)
    p.add_argument("--run-status")
    p.add_argument("--item", help="item key, for example #12 or T2")
    p.add_argument("--status")
    p.add_argument("--branch")
    p.add_argument("--base")
    p.add_argument("--pr", type=int)
    p.add_argument("--park-reason")
    p.add_argument("--resume-at")
    p.add_argument("--checkpoint-id")
    p.add_argument("--checkpoint-url")
    p.add_argument("--checkpoint-at")
    p.add_argument("--clear-checkpoint", action="store_true")
    p.add_argument("--spend-usd", type=float)
    p.add_argument("--last-usd", type=float)
    p.add_argument("--retro", choices=RETRO_STATES)
    p.add_argument("--set-issue", type=int)
    p.add_argument("--title")
    p.add_argument("--wait-seconds", type=int)
    p.add_argument("--heartbeat", action="store_true", help="advisory: accepted for readability only; every advance already touches updated_at")
    p.add_argument("--approval-id")
    p.add_argument("--approval-scope")
    p.add_argument("--approval-words")
    p.add_argument("--now")
    p.set_defaults(fn=cmd_state_advance)
    p = sub.add_parser("state-reentry")
    p.add_argument("--resume")
    p.add_argument("--now")
    p.set_defaults(fn=cmd_state_reentry)
    p = sub.add_parser("wait")
    p.add_argument("--seconds", type=int, required=True)
    p.set_defaults(fn=cmd_wait)
    return ap


def fix_text_argument(argv: list) -> list:
    """argparse refuses `--text --loop`; glue a dash-leading value to its flag so parse-args can refuse it."""
    out, i = [], 0
    while i < len(argv):
        if argv[i] == "--text" and i + 1 < len(argv) and argv[i + 1].startswith("-") and argv[i + 1] != "-":
            out.append(f"--text={argv[i + 1]}")
            i += 2
        else:
            out.append(argv[i])
            i += 1
    return out


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    if _IMPORT_ERROR is not None:
        print(f"cannot import retro_tools or conclave_tools: {_IMPORT_ERROR}", file=sys.stderr)
        return EXIT_BAD
    argv = list(sys.argv[1:] if argv is None else argv)
    if "parse-args" in argv:
        argv = fix_text_argument(argv)
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config_root)
    except (OSError, ValueError) as e:
        return fail(f"config error: {e}", EXIT_BAD)
    try:
        return args.fn(args, cfg)
    except ToolError as e:
        return fail(str(e), e.code)
    except (OSError, ValueError) as e:
        return fail(f"{e.__class__.__name__}: {e}", EXIT_BAD)


if __name__ == "__main__":
    sys.exit(main())
