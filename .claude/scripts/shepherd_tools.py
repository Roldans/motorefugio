#!/usr/bin/env python3
"""Deterministic helpers for the agents-shepherd skill (stdlib only, read-only: nothing here writes anywhere).

Subcommands:
  check --agent NAME [--tail F|-]
                       check the tail of a child agent's return for the one-line Agent report trailer and print
                       shepherd-check/v1. Exit 0 when conformant, 6 when it has defects. A missing first-line
                       announcement is never a defect.
  steer --cycle K --defects a,b [--max M]
                       decide whether to re-spawn the child (action respawn) or stop (action stop) and print the fixed
                       steering message for the defects. M defaults to shepherd.max_cycles and never exceeds 3.
                       No child-supplied text is ever copied into the message.

Global option (before the subcommand): --config-root DIR  the config root (default: auto-detect).
Pack gate: refused (exit 7) unless packs.agents_shepherd is true in the merged config (fail-closed).
Exit codes: 0 ok, 2 bad input, 6 check found defects, 7 refused. Codes 1, 3, 4 and 5 are unused.
"""
import argparse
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

EXIT_OK, EXIT_BAD, EXIT_NONCONFORMANT, EXIT_REFUSED = 0, 2, 6, 7
PACK_KEY = "agents_shepherd"
SCHEMA = "shepherd-check/v1"
OUTPUT_KEYS = ("schema", "ok", "agent", "status", "summary", "defects")
HEADING = "## Agent report"
STATUSES = ("done", "blocked", "needs-input")
FIELD_KEYS = ("agent", "status", "summary")
DEFECTS = ("no-trailer", "multiple-trailers", "trailer-not-last", "bad-line", "bad-status", "name-mismatch",
           "summary-too-long")
SUMMARY_MAX = 300
MAX_CYCLES_CAP = 3
TAIL_CHARS = 50000

STEER_TEXT = {
    "no-trailer": "Your return had no Agent report trailer. Resend it ending with a heading line reading "
                  "## Agent report and, after it, one line of three fields in this order: agent, status, summary, "
                  "each written as key: value and separated by a vertical bar.",
    "multiple-trailers": "Your return had more than one Agent report trailer. Resend it with exactly one trailer.",
    "trailer-not-last": "Text follows your Agent report trailer. Resend it with the trailer as the last block and "
                        "nothing after it.",
    "bad-line": "Your Agent report line is malformed. It must hold three fields in this order: agent, status, "
                "summary, each written as key: value and separated by a vertical bar, with a non-empty summary.",
    "bad-status": "Your Agent report status is not valid. Use exactly one of: done, blocked, needs-input.",
    "name-mismatch": "Your Agent report names a different agent than the one that was spawned. Resend it with the "
                     "spawned agent name in the agent field.",
    "summary-too-long": "Your Agent report summary is too long. Resend it with a summary of at most 300 characters "
                        "on one line.",
}
STOP_TEXT = "The steering cap is reached. Stop re-spawning and report the unresolved defects to the King as needs-input."

NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,63}")


class InputError(ValueError):
    pass


class Refused(ValueError):
    pass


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


def is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


# --- check -----------------------------------------------------------------------------------------------

def check_tail(text: str, agent: str) -> dict:
    lines = text.replace("\r\n", "\n").replace("\r", "\n")[-TAIL_CHARS:].split("\n")
    heads = [i for i, ln in enumerate(lines) if ln.strip() == HEADING]
    defects, status, summary = set(), None, None
    if not heads:
        defects.add("no-trailer")
    else:
        if len(heads) > 1:
            defects.add("multiple-trailers")
        after = lines[heads[-1] + 1:]
        content = [i for i, ln in enumerate(after) if ln.strip()]
        if not content:
            defects.add("bad-line")
        else:
            line = after[content[0]].strip()
            if any(ln.strip() for ln in after[content[0] + 1:]):
                defects.add("trailer-not-last")
            parts = line.split(" | ", 2)
            fields = {}
            if len(parts) == 3:
                for want, part in zip(FIELD_KEYS, parts):
                    key, sep, value = part.partition(":")
                    if key.strip() != want or not sep:
                        break
                    fields[want] = value.strip()
            if len(fields) != 3 or not fields["summary"]:
                defects.add("bad-line")
            else:
                if fields["status"] in STATUSES:
                    status = fields["status"]
                else:
                    defects.add("bad-status")
                if fields["agent"] != agent:
                    defects.add("name-mismatch")
                if len(fields["summary"]) > SUMMARY_MAX:
                    defects.add("summary-too-long")
                summary = redact(fields["summary"])[:SUMMARY_MAX]
    ordered = [d for d in DEFECTS if d in defects]
    return {"schema": SCHEMA, "ok": not ordered, "agent": agent, "status": status, "summary": summary,
            "defects": ordered}


def cmd_check(args) -> int:
    try:
        gate(args)
        if not NAME_RE.fullmatch(args.agent or ""):
            raise InputError("--agent must be a lowercase agent name such as planner")
        try:
            text = read_text(args.tail)
        except (OSError, ValueError) as e:
            raise InputError(f"cannot read the tail from {args.tail if args.tail != '-' else 'stdin'}: "
                             f"{e.__class__.__name__}")
        result = check_tail(text, args.agent)
        emit(result)
        return EXIT_OK if result["ok"] else EXIT_NONCONFORMANT
    except Refused as e:
        return fail(f"refused: {e}", EXIT_REFUSED)
    except InputError as e:
        return fail(str(e), EXIT_BAD)


# --- steer -----------------------------------------------------------------------------------------------

def steer(cycle: int, defects: list, max_cycles: int) -> dict:
    action = "respawn" if cycle <= max_cycles else "stop"
    ordered = [d for d in DEFECTS if d in defects]
    message = " ".join(STEER_TEXT[d] for d in ordered) if action == "respawn" else STOP_TEXT
    return {"action": action, "cycle": cycle, "max": max_cycles, "message": message}


def cmd_steer(args) -> int:
    try:
        cfg = gate(args)
        if not is_int(args.cycle) or args.cycle < 1:
            raise InputError("--cycle must be an integer of at least 1")
        limit = args.max if args.max is not None else config_resolver.get(cfg, "shepherd.max_cycles")
        if not is_int(limit) or not 1 <= limit <= MAX_CYCLES_CAP:
            raise InputError(f"--max must be an integer between 1 and {MAX_CYCLES_CAP}")
        names = [d.strip() for d in (args.defects or "").split(",") if d.strip()]
        if not names or any(d not in DEFECTS for d in names):
            raise InputError(f"--defects must list one or more of: {', '.join(DEFECTS)}")
        emit(steer(args.cycle, names, limit))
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
    p = sub.add_parser("check")
    p.add_argument("--agent", required=True, help="the name of the agent that was spawned")
    p.add_argument("--tail", default="-", help="path to the tail of the child's return, or - for stdin (default)")
    p.set_defaults(fn=cmd_check)
    p = sub.add_parser("steer")
    p.add_argument("--cycle", required=True, type=int, help="the steering cycle about to start, from 1")
    p.add_argument("--defects", required=True, help="comma-separated defect ids from the check output")
    p.add_argument("--max", type=int, help="cycle cap (default shepherd.max_cycles, at most 3)")
    p.set_defaults(fn=cmd_steer)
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
