#!/usr/bin/env python3
"""Deterministic helper for the daily-digest skill (stdlib only, read-only: nothing here writes outside stdout).

Subcommands:
  summarize --issues PATH --prs PATH --runs PATH --limit N --base-branch B [--now ISO] [--hours N] [--stale-days N]
                       fold three already-fetched GitHub JSON lists into one digest/v1 object. At most one of the
                       three inputs may be `-` (stdin). The helper reads files and never contacts GitHub.

Global option (before the subcommand): --config-root DIR  the config root (default: auto-detect).
Pack gate: refused (exit 7) unless packs.daily_digest is true in the merged config (fail-closed).
Defaults: --hours from digest.default_hours, --stale-days from digest.stale_days.
Exit codes: 0 ok, 2 bad input, 7 pack disabled. Codes 1, 3, 4, 5 and 6 are unused.
Every figure is computed here; the conductor renders the JSON and does no arithmetic.
"""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

_IMPORT_ERROR = None
try:
    from retro_tools import emit, fail, parse_iso, read_text, redact
except ImportError as _e:  # pragma: no cover - exercised by a test that blocks the import
    _IMPORT_ERROR = _e

import config_resolver  # noqa: E402

EXIT_OK, EXIT_BAD, EXIT_REFUSED = 0, 2, 7
PACK_KEY = "daily_digest"
SCHEMA = "digest/v1"
OUTPUT_KEYS = ("schema", "now", "window", "limit", "truncated", "done", "in_flight", "attention", "health",
               "counts", "notes")
ATTENTION_REASONS = ("checks-failing", "changes-requested", "stale")
CHECK_STATES = ("none", "failing", "pending", "passing")
FAILING_CONCLUSIONS = ("FAILURE", "TIMED_OUT", "CANCELLED", "STARTUP_FAILURE", "ACTION_REQUIRED", "ERROR")
PENDING_STATES = ("", "PENDING", "EXPECTED")
TITLE_MAX = 120
LIMIT_MAX = 200
HOURS_RANGE = (1, 168)
STALE_RANGE = (1, 365)
DAY = 86400


class InputError(ValueError):
    pass


class Refused(ValueError):
    pass


# --- helpers ---------------------------------------------------------------------------------------------

def config_root_of(args) -> Path:
    return Path(args.config_root) if args.config_root else config_resolver.find_root()


def gate(args) -> dict:
    """The merged config, or Refused. Anything but a literal true (including an unreadable config) refuses."""
    try:
        cfg = config_resolver.load(config_root_of(args))
    except (OSError, ValueError):
        raise Refused("pack disabled (the config could not be read)")
    if not config_resolver.pack_enabled(cfg, PACK_KEY):
        raise Refused("pack disabled")
    return cfg


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def cfg_int(cfg: dict, dotted: str, lo: int, hi: int) -> int:
    v = config_resolver.get(cfg, dotted)
    if not is_int(v) or not lo <= v <= hi:
        raise InputError(f"config {dotted} must be an integer between {lo} and {hi}")
    return v


def ranged(value, name: str, lo: int, hi: int) -> int:
    if not is_int(value) or not lo <= value <= hi:
        raise InputError(f"{name} must be an integer between {lo} and {hi}")
    return value


def read_list(spec: str, label: str) -> list:
    try:
        data = json.loads(read_text(spec))
    except (OSError, ValueError) as e:
        raise InputError(f"cannot read JSON for {label} from {spec if spec != '-' else 'stdin'}: {e.__class__.__name__}")
    if not isinstance(data, list):
        raise InputError(f"{label} must be a JSON list")
    for item in data:
        if not isinstance(item, dict):
            raise InputError(f"{label} must be a list of objects")
    return data


def stamp(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def when(item: dict, key: str, label: str, required: bool):
    raw = item.get(key)
    if raw is None or raw == "":
        if required:
            raise InputError(f"{label} #{item.get('number')}: {key} is required")
        return None
    dt = parse_iso(raw) if isinstance(raw, str) else None
    if dt is None:
        raise InputError(f"{label} #{item.get('number')}: {key} is not an ISO-8601 time")
    return dt


def clean_title(raw) -> str:
    if not isinstance(raw, str):
        raise InputError("every item needs a string title")
    return redact(" ".join(raw.split()))[:TITLE_MAX]


def clean_url(raw):
    return redact(raw) if isinstance(raw, str) and raw else None


def number_of(item: dict, label: str) -> int:
    n = item.get("number")
    if not is_int(n) or n < 1:
        raise InputError(f"every {label} needs a positive integer number")
    return n


def state_of(item: dict, allowed: tuple, label: str) -> str:
    s = item.get("state")
    s = s.upper() if isinstance(s, str) else s
    if s not in allowed:
        raise InputError(f"{label} #{item.get('number')}: state must be one of {', '.join(allowed)}")
    return s


def checks_of(rollup) -> str:
    if rollup is None or rollup == []:
        return "none"
    if not isinstance(rollup, list) or any(not isinstance(e, dict) for e in rollup):
        raise InputError("statusCheckRollup must be a list of objects")
    pending = False
    for e in rollup:
        conclusion = e.get("conclusion") if isinstance(e.get("conclusion"), str) else ""
        state = e.get("state") if isinstance(e.get("state"), str) else ""
        outcome = (conclusion or state).upper()
        if outcome in FAILING_CONCLUSIONS:
            return "failing"
        status = e.get("status")
        if isinstance(status, str) and status:
            if status.upper() != "COMPLETED":
                pending = True
        elif outcome in PENDING_STATES:
            pending = True
    return "pending" if pending else "passing"


# --- summarize -------------------------------------------------------------------------------------------

def summarize(issues: list, prs: list, runs: list, limit: int, base: str, now: datetime, hours: int,
              stale_days: int) -> dict:
    since = now - timedelta(hours=hours)
    notes = []
    done_prs, done_issues, open_prs, open_issues, attention = [], [], [], [], []
    ignored = 0
    for item in sorted(prs, key=lambda i: number_of(i, "PR")):
        n, state = number_of(item, "PR"), state_of(item, ("OPEN", "CLOSED", "MERGED"), "PR")
        base_view = {"number": n, "title": clean_title(item.get("title")), "url": clean_url(item.get("url"))}
        if state == "MERGED":
            merged = when(item, "mergedAt", "PR", True)
            if merged >= since:
                done_prs.append({**base_view, "merged_at": stamp(merged)})
        elif state == "CLOSED":
            ignored += 1
        else:
            updated = when(item, "updatedAt", "PR", True)
            age = max(0, int((now - updated).total_seconds() // DAY))
            stale = age >= stale_days
            checks = checks_of(item.get("statusCheckRollup"))
            review = item.get("reviewDecision")
            review = review if isinstance(review, str) and review else None
            draft = item.get("isDraft") is True
            open_prs.append({**base_view, "draft": draft, "checks": checks, "review": review, "age_days": age,
                             "stale": stale})
            reasons = [r for r, hit in (("checks-failing", checks == "failing"),
                                        ("changes-requested", review == "CHANGES_REQUESTED"), ("stale", stale)) if hit]
            if reasons:
                attention.append({"kind": "pr", **base_view, "reasons": reasons})
    for item in sorted(issues, key=lambda i: number_of(i, "issue")):
        n, state = number_of(item, "issue"), state_of(item, ("OPEN", "CLOSED"), "issue")
        base_view = {"number": n, "title": clean_title(item.get("title")), "url": clean_url(item.get("url"))}
        if state == "CLOSED":
            closed = when(item, "closedAt", "issue", True)
            if closed >= since:
                done_issues.append({**base_view, "closed_at": stamp(closed)})
        else:
            updated = when(item, "updatedAt", "issue", True)
            age = max(0, int((now - updated).total_seconds() // DAY))
            stale = age >= stale_days
            open_issues.append({**base_view, "age_days": age, "stale": stale})
            if stale:
                attention.append({"kind": "issue", **base_view, "reasons": ["stale"]})
    last_run, last_at, failing = None, None, 0
    for run in runs:
        if run.get("headBranch") != base:
            continue
        created = when(run, "createdAt", "run", True)
        status = run.get("status").lower() if isinstance(run.get("status"), str) else ""
        conclusion = run.get("conclusion").lower() if isinstance(run.get("conclusion"), str) else ""
        if status == "completed" and (last_at is None or created > last_at):
            last_at = created
            last_run = {"name": redact(str(run.get("name") or ""))[:TITLE_MAX], "conclusion": conclusion or None,
                        "created_at": stamp(created), "url": clean_url(run.get("url"))}
        if conclusion == "failure" and created >= since:
            failing += 1
    if ignored:
        notes.append(f"{ignored} PR(s) closed without merge were ignored")
    truncated = {"issues": len(issues) >= limit, "prs": len(prs) >= limit, "runs": len(runs) >= limit}
    for name, hit in truncated.items():
        if hit:
            notes.append(f"the {name} list reached the fetch limit ({limit}); it may be incomplete")
    return {
        "schema": SCHEMA, "now": stamp(now), "window": {"since": stamp(since), "hours": hours}, "limit": limit,
        "truncated": truncated,
        "done": {"prs_merged": done_prs, "issues_closed": done_issues},
        "in_flight": {"prs_open": open_prs, "issues_open": open_issues},
        "attention": attention,
        "health": {"base_branch": base, "last_run": last_run, "failing_runs_in_window": failing},
        "counts": {"prs_merged": len(done_prs), "issues_closed": len(done_issues), "prs_open": len(open_prs),
                   "issues_open": len(open_issues), "attention": len(attention)},
        "notes": notes,
    }


def cmd_summarize(args) -> int:
    try:
        cfg = gate(args)
        specs = {"issues": args.issues, "prs": args.prs, "runs": args.runs}
        if sum(1 for s in specs.values() if s == "-") > 1:
            raise InputError("at most one of --issues, --prs and --runs may be - (stdin)")
        limit = ranged(args.limit, "--limit", 1, LIMIT_MAX)
        if not isinstance(args.base_branch, str) or not args.base_branch.strip():
            raise InputError("--base-branch must be a non-empty branch name")
        hours = ranged(args.hours if args.hours is not None else cfg_int(cfg, "digest.default_hours", *HOURS_RANGE),
                       "--hours", *HOURS_RANGE)
        stale = ranged(args.stale_days if args.stale_days is not None
                       else cfg_int(cfg, "digest.stale_days", *STALE_RANGE), "--stale-days", *STALE_RANGE)
        if args.now is None:
            now = datetime.now(timezone.utc)
        else:
            now = parse_iso(args.now)
            if now is None:
                raise InputError("--now must be ISO-8601")
        data = {name: read_list(spec, name) for name, spec in specs.items()}
        emit(summarize(data["issues"], data["prs"], data["runs"], limit, args.base_branch.strip(), now, hours, stale))
    except Refused as e:
        return fail(f"refused: {e}", EXIT_REFUSED)
    except InputError as e:
        return fail(str(e), EXIT_BAD)
    return EXIT_OK


# --- cli -------------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-root", help="the config root holding kingdom.config.json (default: auto-detect)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("summarize")
    p.add_argument("--issues", required=True, help="path to the issue list JSON, or - for stdin")
    p.add_argument("--prs", required=True, help="path to the PR list JSON, or - for stdin")
    p.add_argument("--runs", required=True, help="path to the run list JSON, or - for stdin")
    p.add_argument("--limit", required=True, type=int, help="the fetch limit the lists were read with")
    p.add_argument("--base-branch", required=True, help="the branch whose runs count for health")
    p.add_argument("--now", help="ISO-8601 instant standing for now (test hook)")
    p.add_argument("--hours", type=int, help="window length (default digest.default_hours)")
    p.add_argument("--stale-days", type=int, help="age at which open work is stale (default digest.stale_days)")
    p.set_defaults(fn=cmd_summarize)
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
