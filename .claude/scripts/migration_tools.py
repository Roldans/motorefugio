#!/usr/bin/env python3
"""Deterministic helpers for the multi-repo-migration skill (stdlib only, read-only: nothing here writes anywhere).

Subcommands:
  parse  --issue-json F|- --trusted L1,L2 [--max-steps N]
                       turn the plan issue (`gh issue view <n> --json body,author,state`) into migration-steps/v1.
                       Refused (exit 7) unless the author is trusted, the issue is OPEN and the plan marker is present;
                       a plan that breaks the grammar is a lint failure (exit 2).
  status --steps F|- --facts F|- [--confirmed S1,S3]
                       combine migration-steps/v1 with the tracked issue/PR states into migration-status/v1.
                       At most one of --steps and --facts may be `-`.

Global option (before the subcommand): --config-root DIR  the config root (default: auto-detect).
Pack gate: refused (exit 7) unless packs.multi_repo_migration is true in the merged config (fail-closed).
Exit codes: 0 ok, 2 bad input or lint failure, 6 status found an unknown step, 7 refused.
Codes 1, 3, 4 and 5 are unused. The helper never contacts GitHub and starts no process.
"""
import argparse
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

_IMPORT_ERROR = None
try:
    from retro_tools import emit, fail, read_text, redact
except ImportError as _e:  # pragma: no cover - exercised by a test that blocks the import
    _IMPORT_ERROR = _e

import config_resolver  # noqa: E402

EXIT_OK, EXIT_BAD, EXIT_UNKNOWN, EXIT_REFUSED = 0, 2, 6, 7
PACK_KEY = "multi_repo_migration"
STEPS_SCHEMA, STATUS_SCHEMA = "migration-steps/v1", "migration-status/v1"
MARKER = "<!-- kingdom-migration v1 -->"
STEPS_OPEN, STEPS_CLOSE = "<!-- kingdom-migration:steps -->", "<!-- /kingdom-migration:steps -->"
FIELDS = ("id", "title", "repo", "track", "deps", "gate")
STATUSES = ("done", "in-progress", "unknown", "blocked", "gated", "ready")
STEPS_OUTPUT_KEYS = ("schema", "issue_state", "repos", "steps")
STATUS_OUTPUT_KEYS = ("schema", "complete", "steps", "ready", "counts", "warnings")
STATUS_STEP_KEYS = ("id", "title", "repo", "status", "waiting_on", "gate", "reason")
TRACK_KINDS = ("issue", "pr")
MAX_GATE_CHARS = 120
MAX_STEPS_RANGE = (1, 30)
MAX_LINT_LINES = 20

LOGIN_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
OWNER_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
NAME_RE = re.compile(r"[A-Za-z0-9._-]{1,100}")
ID_RE = re.compile(r"S[1-9]\d{0,2}")
TRACK_RE = re.compile(r"(issue|pr)#([1-9]\d{0,8})")


class InputError(ValueError):
    pass


class Refused(ValueError):
    pass


class LintError(ValueError):
    def __init__(self, problems):
        super().__init__("; ".join(problems))
        self.problems = problems


# --- helpers ---------------------------------------------------------------------------------------------

def config_root_of(args) -> Path:
    return Path(args.config_root) if args.config_root else config_resolver.find_root()


def gate(args) -> dict:
    try:
        cfg = config_resolver.load(config_root_of(args))
    except (OSError, ValueError):
        raise Refused("pack disabled (the config could not be read)")
    if not config_resolver.pack_enabled(cfg, PACK_KEY):
        raise Refused("pack disabled")
    return cfg


def read_json(spec: str, label: str):
    try:
        return json.loads(read_text(spec))
    except (OSError, ValueError) as e:
        raise InputError(f"cannot read JSON for {label} from {spec if spec != '-' else 'stdin'}: {e.__class__.__name__}")


def valid_slug(slug) -> bool:
    if not isinstance(slug, str) or slug.count("/") != 1:
        return False
    owner, name = slug.split("/")
    return bool(OWNER_RE.fullmatch(owner) and NAME_RE.fullmatch(name) and name not in (".", "..")
                and not name.startswith("-"))


def split_ids(text: str, label: str) -> list:
    ids = [t.strip() for t in text.split(",")]
    for t in ids:
        if not ID_RE.fullmatch(t):
            raise InputError(f"{label}: '{t[:20]}' is not a step id like S1")
    return ids


# --- parse -----------------------------------------------------------------------------------------------

def author_login(author) -> str | None:
    if isinstance(author, dict):
        author = author.get("login")
    return author if isinstance(author, str) and LOGIN_RE.fullmatch(author) else None


def parse_step_line(line: str, position: int) -> tuple:
    """(step dict | None, problems). The step id stands in the messages even when the line is otherwise broken."""
    parts = [p.strip() for p in line.split(" | ")]
    label = parts[0][:12] if parts and parts[0] else f"line {position}"
    if len(parts) != len(FIELDS):
        return None, [f"{label}: expected {len(FIELDS)} fields separated by ' | ', found {len(parts)}"]
    sid, title, repo, track, deps, gate_text = parts
    problems = []
    if not ID_RE.fullmatch(sid):
        problems.append(f"{label}: bad id")
    if not title or "|" in title:
        problems.append(f"{label}: the title must be non-empty and hold no pipe")
    slug = repo[len("repo:"):] if repo.startswith("repo:") else None
    if not valid_slug(slug):
        problems.append(f"{label}: bad slug")
    tracked = None
    if not track.startswith("track:"):
        problems.append(f"{label}: bad track")
    elif track != "track:-":
        m = TRACK_RE.fullmatch(track[len("track:"):])
        if m:
            tracked = {"kind": m.group(1), "number": int(m.group(2))}
        else:
            problems.append(f"{label}: bad track")
    dep_ids = []
    if not deps.startswith("deps:"):
        problems.append(f"{label}: bad deps")
    elif deps != "deps:-":
        dep_ids = [d.strip() for d in deps[len("deps:"):].split(",")]
        if any(not ID_RE.fullmatch(d) for d in dep_ids):
            problems.append(f"{label}: bad deps")
            dep_ids = []
        elif len(set(dep_ids)) != len(dep_ids):
            problems.append(f"{label}: duplicate dep")
    gate_value = None
    if not gate_text.startswith("gate:"):
        problems.append(f"{label}: bad gate")
    elif gate_text != "gate:-":
        gate_value = gate_text[len("gate:"):].strip()
        if not gate_value or "|" in gate_value or len(gate_value) > MAX_GATE_CHARS:
            problems.append(f"{label}: the gate must be 1 to {MAX_GATE_CHARS} characters and hold no pipe")
            gate_value = None
    if problems:
        return None, problems
    return {"id": sid, "title": redact(title), "repo": slug, "track": tracked, "deps": dep_ids,
            "gate": redact(gate_value) if gate_value else None}, []


def find_cycle(steps: list):
    """The first dependency cycle as [S2, S4, S2] (ids in plan order, deps in listed order), or None."""
    deps = {s["id"]: s["deps"] for s in steps}
    state, stack = {}, []

    def visit(node):
        state[node] = 1
        stack.append(node)
        for d in deps.get(node, []):
            if d not in deps:
                continue
            if state.get(d) == 1:
                return stack[stack.index(d):] + [d]
            if d not in state:
                found = visit(d)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for s in steps:
        if s["id"] not in state:
            found = visit(s["id"])
            if found:
                return found
    return None


def parse_plan(body: str, max_steps: int) -> list:
    text = body.replace("\r\n", "\n").replace("\r", "\n")
    problems = []
    if text.count(STEPS_OPEN) != 1 or text.count(STEPS_CLOSE) != 1 or text.index(STEPS_OPEN) > text.index(STEPS_CLOSE):
        raise LintError(["the plan needs exactly one steps block"])
    inner = text.split(STEPS_OPEN, 1)[1].split(STEPS_CLOSE, 1)[0]
    raw = [ln for ln in inner.split("\n") if ln.strip()]
    if not raw:
        raise LintError(["the steps block holds no step"])
    if len(raw) > max_steps:
        problems.append(f"{len(raw)} steps is over the cap of {max_steps} (migration.max_steps)")
    steps = []
    for i, line in enumerate(raw, 1):
        step, errs = parse_step_line(line.strip(), i)
        problems.extend(errs)
        sid = line.split(" | ", 1)[0].strip()
        if ID_RE.fullmatch(sid):
            if sid != f"S{i}":
                if any(s["id"] == sid for s in steps):
                    problems.append(f"{sid}: duplicate id")
                else:
                    problems.append(f"{sid}: non-sequential id (expected S{i})")
        if step:
            steps.append(step)
    ids = {s["id"] for s in steps}
    for s in steps:
        for d in s["deps"]:
            if d == s["id"]:
                problems.append(f"{s['id']}: self-dep")
            elif d not in ids:
                problems.append(f"{s['id']}: unknown dep {d}")
    cycle = find_cycle(steps)
    if cycle:
        problems.append("cycle: " + " -> ".join(cycle))
    if problems:
        raise LintError(problems)
    return steps


def cmd_parse(args) -> int:
    try:
        cfg = gate(args)
        trusted = [t.strip() for t in args.trusted.split(",") if t.strip()]
        if not trusted or any(not LOGIN_RE.fullmatch(t) for t in trusted):
            raise InputError("--trusted needs one or more GitHub logins separated by commas")
        max_steps = args.max_steps if args.max_steps is not None else config_resolver.get(cfg, "migration.max_steps")
        if isinstance(max_steps, bool) or not isinstance(max_steps, int) or not MAX_STEPS_RANGE[0] <= max_steps <= MAX_STEPS_RANGE[1]:
            raise InputError(f"--max-steps must be an integer between {MAX_STEPS_RANGE[0]} and {MAX_STEPS_RANGE[1]}")
        issue = read_json(args.issue_json, "the issue")
        if not isinstance(issue, dict) or not isinstance(issue.get("body"), str) or not isinstance(issue.get("state"), str):
            raise InputError("the issue JSON must be an object with a string body and state")
        login = author_login(issue.get("author"))
        if login is None:
            raise InputError("the issue JSON needs an author login")
        if login.lower() not in {t.lower() for t in trusted}:
            raise Refused("the plan issue author is not trusted")
        if issue["state"].upper() != "OPEN":
            raise Refused("the plan issue is not OPEN")
        first = issue["body"].replace("\r\n", "\n").split("\n", 1)[0].lstrip("﻿").strip()
        if first != MARKER:
            raise Refused("the plan marker is absent from line 1 of the issue body")
        steps = parse_plan(issue["body"], max_steps)
        emit({"schema": STEPS_SCHEMA, "issue_state": "OPEN", "repos": sorted({s["repo"] for s in steps}),
              "steps": [{k: s[k] for k in FIELDS} for s in steps]})
    except Refused as e:
        return fail(f"refused: {e}", EXIT_REFUSED)
    except LintError as e:
        shown = e.problems[:MAX_LINT_LINES]
        more = len(e.problems) - len(shown)
        return fail("lint: " + "\nlint: ".join(shown) + (f"\nlint: ... and {more} more" if more > 0 else ""), EXIT_BAD)
    except InputError as e:
        return fail(str(e), EXIT_BAD)
    return EXIT_OK


# --- status ----------------------------------------------------------------------------------------------

def load_steps(data) -> list:
    if not isinstance(data, dict) or data.get("schema") != STEPS_SCHEMA or not isinstance(data.get("steps"), list):
        raise InputError(f"--steps must be {STEPS_SCHEMA} output of the parse subcommand")
    steps, seen = [], set()
    for s in data["steps"]:
        if not isinstance(s, dict) or set(s) != set(FIELDS):
            raise InputError(f"every step needs exactly the fields {', '.join(FIELDS)}")
        if not ID_RE.fullmatch(str(s["id"])) or s["id"] in seen:
            raise InputError("step ids must be unique and look like S1")
        seen.add(s["id"])
        t = s["track"]
        if t is not None and not (isinstance(t, dict) and t.get("kind") in TRACK_KINDS
                                  and isinstance(t.get("number"), int) and not isinstance(t.get("number"), bool)):
            raise InputError(f"{s['id']}: bad track")
        if not isinstance(s["deps"], list) or any(not isinstance(d, str) for d in s["deps"]):
            raise InputError(f"{s['id']}: bad deps")
        if not isinstance(s["title"], str) or not valid_slug(s["repo"]) or not (s["gate"] is None or isinstance(s["gate"], str)):
            raise InputError(f"{s['id']}: bad title, repo or gate")
        steps.append(s)
    for s in steps:
        for d in s["deps"]:
            if d not in seen or d == s["id"]:
                raise InputError(f"{s['id']}: unknown or self dep {d[:20]}")
    return steps


def track_status(step: dict, fact) -> tuple:
    """(status, reason) of a tracked step from its fact."""
    state = fact.get("state") if isinstance(fact, dict) else None
    state = state.upper() if isinstance(state, str) else None
    if fact is None:
        return "unknown", "no-fact"
    kind = step["track"]["kind"]
    if kind == "issue":
        return {"CLOSED": ("done", None), "OPEN": ("in-progress", None)}.get(state, ("unknown", "invalid-fact"))
    if state == "CLOSED":
        return "unknown", "pr-closed-unmerged"
    return {"MERGED": ("done", None), "OPEN": ("in-progress", None)}.get(state, ("unknown", "invalid-fact"))


def compute_status(steps: list, facts: dict, confirmed: set) -> dict:
    results, warnings = {}, []
    for s in steps:
        if s["track"] is not None:
            results[s["id"]] = track_status(s, facts.get(s["id"]))
    done = {sid for sid, (st, _) in results.items() if st == "done"}
    out = []
    for s in steps:
        waiting = [d for d in s["deps"] if d not in done]
        if s["track"] is not None:
            status, reason = results[s["id"]]
            if waiting:
                warnings.append(f"started-before-deps:{s['id']}")
            waiting_on = []
        elif waiting:
            status, reason, waiting_on = "blocked", None, waiting
        elif s["gate"] and s["id"] not in confirmed:
            status, reason, waiting_on = "gated", None, []
        else:
            status, reason, waiting_on = "ready", None, []
        out.append({"id": s["id"], "title": s["title"], "repo": s["repo"], "status": status,
                    "waiting_on": waiting_on, "gate": s["gate"], "reason": reason})
    for sid in sorted(set(facts) - {s["id"] for s in steps}):
        warnings.append(f"fact-for-unknown-step:{str(sid)[:20]}")
    counts = {st: sum(1 for o in out if o["status"] == st) for st in STATUSES}
    return {"schema": STATUS_SCHEMA, "complete": bool(out) and counts["done"] == len(out), "steps": out,
            "ready": [o["id"] for o in out if o["status"] == "ready"], "counts": counts, "warnings": warnings}


def cmd_status(args) -> int:
    try:
        gate(args)
        if args.steps == "-" and args.facts == "-":
            raise InputError("at most one of --steps and --facts may be - (stdin)")
        steps = load_steps(read_json(args.steps, "--steps"))
        facts = read_json(args.facts, "--facts")
        if not isinstance(facts, dict):
            raise InputError("--facts must be a JSON object keyed by step id")
        confirmed = set(split_ids(args.confirmed, "--confirmed")) if args.confirmed else set()
        unknown = confirmed - {s["id"] for s in steps}
        if unknown:
            raise InputError(f"--confirmed names no such step: {', '.join(sorted(unknown))}")
        result = compute_status(steps, facts, confirmed)
        emit(result)
        return EXIT_UNKNOWN if result["counts"]["unknown"] else EXIT_OK
    except Refused as e:
        return fail(f"refused: {e}", EXIT_REFUSED)
    except InputError as e:
        return fail(str(e), EXIT_BAD)


# --- cli -------------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-root", help="the config root holding kingdom.config.json (default: auto-detect)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("parse")
    p.add_argument("--issue-json", required=True, help="path to `gh issue view --json body,author,state`, or - for stdin")
    p.add_argument("--trusted", required=True, help="comma-separated GitHub logins whose plan issues are trusted")
    p.add_argument("--max-steps", type=int, help="step cap (default migration.max_steps)")
    p.set_defaults(fn=cmd_parse)
    p = sub.add_parser("status")
    p.add_argument("--steps", required=True, help="path to the parse output, or - for stdin")
    p.add_argument("--facts", required=True, help="path to the facts JSON keyed by step id, or - for stdin")
    p.add_argument("--confirmed", help="comma-separated gated step ids the King confirmed in this run")
    p.set_defaults(fn=cmd_status)
    return ap


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    if _IMPORT_ERROR is not None:
        print(f"cannot import retro_tools: {_IMPORT_ERROR}", file=sys.stderr)
        return EXIT_BAD
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
