#!/usr/bin/env python3
"""Deterministic helpers for the Conclave skill (stdlib only, read-only: nothing here writes outside stdout).

Subcommands:
  scope --value <N>{d|w|m} [--now ISO]        parse a plan scope into a dated window
  parse-args --text <str|->                   split `$ARGUMENTS` into a scope and numbered declared interests
  ceiling [--override-usd X]                  interpret budget.allowance_usd / ceiling_pct (null = no USD ceiling)
  spend --since ISO [--repo-path P ...] [--rates-file F] [--pricing-file F]
                                              sum and price local transcript token usage since a moment
                                              (rates: --rates-file > non-empty budget.rates_usd_per_mtok > pricing.json)
  gate --ceiling-usd X|none --spent-usd X|unknown --round N [--max-rounds N] [--batch-costs a,b]
                                              pure stop/ask/continue decision before a spawn batch
  finalize --body-file F|-                    render the Plan view from the tasks block and print the full body
  lint-plan --body-file F|- [--max-tasks N]   lint a plan-issue body against the plan-issue grammar
  tasks --body-file F|-                       parse a lint-clean plan body into stable JSON

Global option (before the subcommand): --config-root DIR  read kingdom.config.json from DIR.
Exit codes: 0 ok, 1 lint violations, 2 bad input, 5 gate stop, 6 gate ask. Codes 3 and 4 are unused.
"""
import argparse
import json
import math
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

_IMPORT_ERROR = None
try:
    from retro_tools import emit, fail, parse_iso, read_text, redact, resolve_root, under
except ImportError as _e:  # pragma: no cover - exercised by a test that blocks the import
    _IMPORT_ERROR = _e

import config_resolver  # noqa: E402

EXIT_OK, EXIT_LINT, EXIT_BAD, EXIT_STOP, EXIT_ASK = 0, 1, 2, 5, 6

# --- frozen interface constants (the docs and the skill must agree with these) ---------------------------

SECTIONS = ["Summary", "Declared interests", "Plan", "Plan view", "Children", "Interest check",
            "Verdicts", "Dissent and open points", "Run record"]
CITE_KINDS = ("file", "fact", "issue", "pr", "config", "note")
TASK_FIELDS = ("id", "title", "issue", "prio", "deps", "kind", "size", "serves")
TASK_KINDS = ("implement", "investigate", "docs")
TASK_SIZES = ("S", "M", "L")
STATUSES = ("complete", "ceiling-stop", "rounds-stop")
INTEREST_STATUSES = ("satisfied", "partial", "deferred", "unsatisfied")
ADVISOR_ROWS = ("budget-advisor", "readiness-advisor", "scribe")
VERDICTS = ("agree", "dissent")

MARKER_PREFIX = "<!-- kingdom-conclave v1 "
MARKER_RE = re.compile(
    r"^<!-- kingdom-conclave v1 scope=(?P<scope>\S+) window=(?P<start>\d{4}-\d\d-\d\d)\.\.(?P<end>\d{4}-\d\d-\d\d) "
    r"ceiling=(?P<ceiling>none|\d+(?:\.\d+)?) status=(?P<status>[a-z-]+) "
    r"at=(?P<at>\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z) -->$")
TASKS_OPEN, TASKS_CLOSE = "<!-- kingdom-conclave:tasks -->", "<!-- /kingdom-conclave:tasks -->"
VIEW_OPEN, VIEW_CLOSE = "<!-- kingdom-conclave:view -->", "<!-- /kingdom-conclave:view -->"
VIEW_HEADER = ["Task", "Title", "Issue", "Prio", "Deps", "Kind", "Size", "Serves"]
SCOPE_RE = re.compile(r"^[1-9]\d*[dwm]$")
MAX_BODY_CHARS = 60000
MAX_LINE_CHARS = 2000
MAX_INTERESTS = 9
UNIT_DAYS = {"d": 1, "w": 7, "m": 30}

CITATION_RE = re.compile(
    r"(?<![\w:])(?:file:[\w./\\-]+:\d+|fact:F\d+|issue:#\d+|pr:#\d+|config:[A-Za-z0-9_]+(?:\.[A-Za-z0-9_]+)+|note:\d+\.\d+)")
CHECKBOX_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+\[[ xX]\]")
INTEREST_LINE_RE = re.compile(r"^- (I[1-9]\d*): (\S.*)$")
RUN_RECORD_RE = re.compile(
    r"^rounds: (\d+) \| objection-cycles: (\d+) \| spend-usd: (unmeasured|\d+(?:\.\d+)?) \| "
    r"ceiling-usd: (none|\d+(?:\.\d+)?) \| status: ([a-z-]+)$")


# --- config ----------------------------------------------------------------------------------------------

def load_config(root=None) -> dict:
    return config_resolver.load(Path(root) if root else None)


def cfg_get(cfg: dict, dotted: str, default=None):
    return config_resolver.get(cfg, dotted, default)


def is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# --- scope -----------------------------------------------------------------------------------------------

class InputError(ValueError):
    pass


def parse_scope(value: str, max_days: int, now: datetime) -> dict:
    if not isinstance(value, str) or not SCOPE_RE.match(value):
        raise InputError(f"scope '{value}' must look like <N>d, <N>w or <N>m (positive integer, no leading zero)")
    days = int(value[:-1]) * UNIT_DAYS[value[-1]]
    if days > max_days:
        raise InputError(f"scope '{value}' is {days} days, over the {max_days}-day cap (conclave.max_scope_days)")
    start = now.astimezone(timezone.utc).date()
    return {"value": value, "days": days, "start": start.isoformat(), "end": (start + timedelta(days=days)).isoformat()}


def now_from(text) -> datetime:
    if text is None:
        return datetime.now(timezone.utc)
    dt = parse_iso(text)
    if dt is None:
        raise InputError("--now must be ISO-8601")
    return dt


def cmd_scope(args, cfg) -> int:
    try:
        value = args.value if args.value is not None else cfg_get(cfg, "conclave.default_scope", "1w")
        emit(parse_scope(value, cfg_get(cfg, "conclave.max_scope_days", 90), now_from(args.now)))
    except InputError as e:
        return fail(str(e), EXIT_BAD)
    return EXIT_OK


# --- parse-args ------------------------------------------------------------------------------------------

FLAG_RE = re.compile(r"^\s*--plan-scope(?:=(\S*)|(?:\s+(\S+))?)(?=\s|$)")


def split_interests(text: str) -> list:
    out = []
    for part in re.split(r"[\n;]", text):
        t = " ".join(part.split())
        if t and t not in out:
            out.append(t)
    return out


def parse_arguments(text: str, cfg: dict) -> dict:
    scope_value, rest = None, text
    m = FLAG_RE.match(text)
    if m:
        scope_value = m.group(1) if m.group(1) is not None else m.group(2)
        if not scope_value or scope_value.startswith("--"):
            raise InputError("--plan-scope needs a value like 1d, 2w or 3m")
        rest = text[m.end():]
    if scope_value is None:
        scope_value = cfg_get(cfg, "conclave.default_scope", "1w")
    scope = parse_scope(scope_value, cfg_get(cfg, "conclave.max_scope_days", 90), datetime.now(timezone.utc))
    interests = split_interests(rest)
    if not interests:
        raise InputError("no declared interests: say what the Conclave should serve")
    if len(interests) > MAX_INTERESTS:
        raise InputError(f"{len(interests)} interests given; the cap is {MAX_INTERESTS}")
    return {"scope": scope, "interests": [{"id": f"I{i}", "text": t} for i, t in enumerate(interests, 1)]}


def cmd_parse_args(args, cfg) -> int:
    try:
        text = read_text("-") if args.text == "-" else args.text
        emit(parse_arguments(text, cfg))
    except (InputError, OSError, ValueError) as e:
        return fail(str(e), EXIT_BAD)
    return EXIT_OK


# --- ceiling ---------------------------------------------------------------------------------------------

def compute_ceiling(cfg: dict, override) -> dict:
    allowance = cfg_get(cfg, "budget.allowance_usd", None)
    pct = cfg_get(cfg, "budget.ceiling_pct", 90)
    if allowance is not None and (not is_number(allowance) or allowance <= 0):
        raise InputError("budget.allowance_usd must be null or a number greater than 0")
    if not is_number(pct) or not 0 < pct <= 100:
        raise InputError("budget.ceiling_pct must be a number in (0, 100]")
    if override is not None and (not is_number(override) or override <= 0):
        raise InputError("--override-usd must be a number greater than 0")
    if allowance is None:
        if override is None:
            return {"mode": "none", "ceiling_usd": None, "allowance_usd": None,
                    "note": "no allowance configured: run bounded by conclave.max_rounds, "
                    "conclave.max_objection_cycles and conclave.max_tasks"}
        return {"mode": "hard", "ceiling_usd": round(float(override), 4), "allowance_usd": None,
                "note": "one-run cap supplied by the King; no allowance configured"}
    ceiling = round(allowance * pct / 100, 4)
    if override is not None:
        if override > ceiling:
            raise InputError(f"--override-usd {override} is above the configured ceiling {ceiling}; "
                             "an override can only lower it")
        return {"mode": "hard", "ceiling_usd": round(float(override), 4), "allowance_usd": allowance,
                "note": "one-run cap lowered by the King; configured ceiling is " + str(ceiling)}
    return {"mode": "hard", "ceiling_usd": ceiling, "allowance_usd": allowance,
            "note": f"allowance x {pct}% ceiling"}


def cmd_ceiling(args, cfg) -> int:
    try:
        emit(compute_ceiling(cfg, args.override_usd))
    except InputError as e:
        return fail(str(e), EXIT_BAD)
    return EXIT_OK


# --- spend -----------------------------------------------------------------------------------------------

USAGE_FIELDS = (("input", "input_tokens"), ("output", "output_tokens"),
                ("cache_write", "cache_creation_input_tokens"), ("cache_read", "cache_read_input_tokens"))
RATE_FIELDS = ("input", "output", "cache_write", "cache_read")


def validate_rates(rates) -> dict:
    if not isinstance(rates, dict):
        raise InputError("rates must be an object keyed by model alias or id")
    for key, entry in rates.items():
        if not isinstance(entry, dict) or set(entry) != set(RATE_FIELDS) \
                or not all(is_number(entry[f]) and entry[f] >= 0 for f in RATE_FIELDS):
            raise InputError(f"rate for '{key}' needs numeric non-negative {', '.join(RATE_FIELDS)}")
    return rates


def match_rate(model: str, rates: dict):
    if model in rates:
        return rates[model]
    hits = sorted((k for k in rates if k and k in model), key=lambda k: (-len(k), k))
    return rates[hits[0]] if hits else None


def tok(v) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


PRICING_KEYS = frozenset({"version", "currency", "unit", "as_of", "source", "models"})
PRICING_KEY_RE = re.compile(r"[a-z0-9][a-z0-9._-]*")
PRICING_REL = Path(".claude") / "context" / "pricing.json"


def _unique_pairs(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise InputError(f"duplicate key '{k}'")
        out[k] = v
    return out


def load_pricing(path) -> dict:
    """Load and validate a pricing file; return {"as_of", "source", "models"} with `models` a flat rates map
    (the shape `validate_rates` accepts). Raises InputError/OSError/ValueError on any problem."""
    data = json.loads(read_text(str(path)), object_pairs_hook=_unique_pairs)
    if not isinstance(data, dict) or set(data) != PRICING_KEYS:
        raise InputError("pricing file needs exactly the keys " + ", ".join(sorted(PRICING_KEYS)))
    if data["version"] != 1 or isinstance(data["version"], bool):
        raise InputError("pricing version must be 1")
    if data["currency"] != "USD":
        raise InputError("pricing currency must be USD")
    if data["unit"] != "per_million_tokens":
        raise InputError("pricing unit must be per_million_tokens")
    as_of = data["as_of"]
    if not isinstance(as_of, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", as_of):
        raise InputError("pricing as_of must be YYYY-MM-DD")
    try:
        datetime.strptime(as_of, "%Y-%m-%d")
    except ValueError:
        raise InputError("pricing as_of is not a real date")
    if not isinstance(data["source"], str) or not data["source"].strip():
        raise InputError("pricing source must be a non-empty string")
    models = data["models"]
    if not isinstance(models, dict):
        raise InputError("pricing models must be an object")
    for key in models:
        if not PRICING_KEY_RE.fullmatch(key):
            raise InputError(f"pricing model key '{key[:40]}' must match [a-z0-9][a-z0-9._-]*")
    return {"as_of": as_of, "source": data["source"], "models": validate_rates(models)}


def default_pricing_path(config_root=None) -> Path:
    return Path(config_root or config_resolver.find_root()) / PRICING_REL


def load_pricing_rates(pricing_file, config_root=None) -> dict:
    """Flat rates from --pricing-file (must exist) or, absent that, the shipped pricing.json (missing = {})."""
    if pricing_file:
        return load_pricing(pricing_file)["models"]
    path = default_pricing_path(config_root)
    return load_pricing(path)["models"] if path.is_file() else {}


def collect_usage(path: Path, since: datetime, repo_paths: list) -> dict | None:
    """Return {key: (model, {field: n})} for the counted records of one transcript file, or None if the
    file's cwd is not under a repo path. Only counts and model names leave this function."""
    cwd_hit, found = False, {}
    with path.open(encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f):
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            if isinstance(rec.get("cwd"), str) and any(under(rec["cwd"], rp) for rp in repo_paths):
                cwd_hit = True
            msg = rec.get("message")
            if rec.get("type") != "assistant" or not isinstance(msg, dict) or not isinstance(msg.get("usage"), dict):
                continue
            ts = parse_iso(rec["timestamp"]) if isinstance(rec.get("timestamp"), str) else None
            model = msg.get("model")
            if ts is None or ts < since or not isinstance(model, str) or model.startswith("<"):
                continue
            usage = {name: tok(msg["usage"].get(src)) for name, src in USAGE_FIELDS}
            mid = msg.get("id")
            key = ("id", mid) if isinstance(mid, str) and mid else ("line", str(path), n)
            prev = found.get(key)
            if prev:
                usage = {k: max(usage[k], prev[1][k]) for k in usage}
            found[key] = (model, usage)
    return found if cwd_hit else None


def measure_spend(root: Path, since: datetime, repo_paths: list, rates: dict, max_bytes: int) -> dict:
    out = {"since": since.isoformat().replace("+00:00", "Z"), "sessions": 0, "by_model": {}, "usd": None,
           "unpriced": [], "note": ""}
    notes = []
    if not root.is_dir():
        out["note"] = "transcripts root not found; nothing measured"
        return out
    files = {p for p in [*root.glob("*.jsonl"), *root.glob("*/*.jsonl"), *root.glob("*/*/subagents/*.jsonl")]
             if p.is_file()}
    merged = {}
    for p in sorted(files):
        st = p.stat()
        if datetime.fromtimestamp(st.st_mtime, timezone.utc) < since:
            continue
        if st.st_size > max_bytes:
            notes.append(f"skipped {p.name}: over the {max_bytes}-byte cap")
            continue
        try:
            found = collect_usage(p, since, repo_paths)
        except OSError as e:
            notes.append(f"skipped {p.name}: {e.__class__.__name__}")
            continue
        if not found:
            continue
        out["sessions"] += 1
        for key, (model, usage) in found.items():
            prev = merged.get(key)
            if prev:
                usage = {k: max(usage[k], prev[1][k]) for k in usage}
            merged[key] = (model, usage)
    by_model = {}
    for model, usage in merged.values():
        acc = by_model.setdefault(model, {k: 0 for k in RATE_FIELDS})
        for k, v in usage.items():
            acc[k] += v
    total, unpriced = 0.0, []
    for model in sorted(by_model):
        acc = by_model[model]
        rate = match_rate(model, rates)
        if rate is None:
            acc["usd"] = None
            unpriced.append(model)
        else:
            acc["usd"] = round(sum(acc[k] * rate[k] for k in RATE_FIELDS) / 1_000_000, 6)
            total += acc["usd"]
        out["by_model"][model] = acc
    out["unpriced"] = unpriced
    if out["sessions"] == 0:
        notes.append("no matching transcripts since the start moment; spend cannot be measured")
    elif unpriced:
        notes.append("unpriced model(s): " + ", ".join(unpriced))
    else:
        out["usd"] = round(total, 6)
    out["note"] = "; ".join(notes)
    return out


def cmd_spend(args, cfg) -> int:
    since = parse_iso(args.since)
    if since is None:
        return fail("--since must be ISO-8601", EXIT_BAD)
    try:
        if args.rates_file:
            rates = validate_rates(json.loads(read_text(args.rates_file)))
        else:
            rates = validate_rates(cfg_get(cfg, "budget.rates_usd_per_mtok", {}))
            if not rates:
                rates = load_pricing_rates(args.pricing_file, args.config_root)
    except (InputError, OSError, ValueError) as e:
        return fail(f"cannot use rates: {e}", EXIT_BAD)
    repo_paths = args.repo_path or [os.getcwd()]
    emit(measure_spend(resolve_root(args.root), since, repo_paths, rates, args.max_bytes))
    return EXIT_OK


# --- gate ------------------------------------------------------------------------------------------------

def decide(ceiling, spent, rnd: int, max_rounds: int, batch_costs=()) -> tuple:
    """Pure decision. ceiling/spent are numbers, or None for `none`/`unknown`. Returns (result, exit code)."""
    remaining = None if ceiling is None or spent is None else round(ceiling - spent, 6)
    if rnd > max_rounds:
        return {"decision": "stop", "reason": "rounds", "remaining_usd": remaining}, EXIT_STOP
    if ceiling is None:
        return {"decision": "continue", "reason": "no-allowance", "remaining_usd": None}, EXIT_OK
    if spent is None:
        return {"decision": "ask", "reason": "unmeasurable", "remaining_usd": None}, EXIT_ASK
    if spent >= ceiling:
        return {"decision": "stop", "reason": "ceiling", "remaining_usd": remaining}, EXIT_STOP
    if batch_costs and spent + max(batch_costs) > ceiling:
        return {"decision": "stop", "reason": "projected", "remaining_usd": remaining}, EXIT_STOP
    return {"decision": "continue", "reason": "ok", "remaining_usd": remaining}, EXIT_OK


def number_or(text: str, word: str, label: str):
    if text.strip().lower() == word:
        return None
    try:
        v = float(text)
    except ValueError:
        raise InputError(f"{label} must be a number or '{word}'")
    if not math.isfinite(v) or v < 0:
        raise InputError(f"{label} must be a finite number >= 0")
    return v


def cmd_gate(args, cfg) -> int:
    try:
        ceiling = number_or(args.ceiling_usd, "none", "--ceiling-usd")
        spent = number_or(args.spent_usd, "unknown", "--spent-usd")
        costs = [number_or(c, "", "--batch-costs") for c in args.batch_costs.split(",") if c.strip()] \
            if args.batch_costs else []
        if args.round < 1:
            raise InputError("--round must be >= 1")
        max_rounds = args.max_rounds if args.max_rounds is not None else cfg_get(cfg, "conclave.max_rounds", 3)
        if not isinstance(max_rounds, int) or isinstance(max_rounds, bool) or max_rounds < 1:
            raise InputError("max rounds must be an integer >= 1")
    except InputError as e:
        return fail(str(e), EXIT_BAD)
    result, code = decide(ceiling, spent, args.round, max_rounds, costs)
    emit(result)
    return code


# --- plan body parsing -----------------------------------------------------------------------------------

def norm_body(body: str) -> str:
    return body.replace("\r\n", "\n").replace("\r", "\n")


def split_sections(lines: list) -> list:
    """[(heading, start_idx, [content lines])] for every `## ` heading, in order."""
    heads = [i for i, ln in enumerate(lines) if ln.startswith("## ")]
    out = []
    for n, i in enumerate(heads):
        end = heads[n + 1] if n + 1 < len(heads) else len(lines)
        out.append((lines[i][3:].strip(), i, lines[i + 1:end]))
    return out


def section_map(sections: list) -> dict:
    return {name: content for name, _, content in sections}


def parse_task_line(line: str):
    parts = line.split(" | ")
    if len(parts) != len(TASK_FIELDS):
        return None, f"task line needs {len(TASK_FIELDS)} fields separated by ' | ': {line.strip()[:60]}"
    tid, title = parts[0].strip(), parts[1].strip()
    if not re.fullmatch(r"T[1-9]\d*", tid):
        return None, f"bad task id '{tid[:20]}'"
    if not title:
        return None, f"{tid}: empty title"
    vals = {}
    for part, name in zip(parts[2:], TASK_FIELDS[2:]):
        key, _, val = part.strip().partition(":")
        if key != name or not val:
            return None, f"{tid}: field '{name}:<value>' expected in position {TASK_FIELDS.index(name) + 1}"
        vals[name] = val
    if not re.fullmatch(r"#[1-9]\d*|new", vals["issue"]):
        return None, f"{tid}: issue must be #<n> or new"
    if not re.fullmatch(r"-|T[1-9]\d*(,T[1-9]\d*)*", vals["deps"]):
        return None, f"{tid}: deps must be - or a comma list of T ids"
    if not re.fullmatch(r"-|I[1-9]\d*(,I[1-9]\d*)*", vals["serves"]):
        return None, f"{tid}: serves must be - or a comma list of I ids"
    return {"id": tid, "title": title, "issue": vals["issue"],
            "prio": vals["prio"], "deps": [] if vals["deps"] == "-" else vals["deps"].split(","),
            "kind": vals["kind"], "size": vals["size"],
            "serves": [] if vals["serves"] == "-" else vals["serves"].split(","), "raw_deps": vals["deps"],
            "raw_serves": vals["serves"]}, None


def parse_tasks_block(lines: list) -> tuple:
    """Return (tasks, problems) from the single tasks block anywhere in the body (grammar level only)."""
    opens = [i for i, ln in enumerate(lines) if ln.strip() == TASKS_OPEN]
    closes = [i for i, ln in enumerate(lines) if ln.strip() == TASKS_CLOSE]
    if len(opens) != 1 or len(closes) != 1 or closes[0] < opens[0]:
        return [], [f"expected exactly one tasks block ('{TASKS_OPEN}' ... '{TASKS_CLOSE}')"]
    tasks, problems = [], []
    for ln in lines[opens[0] + 1: closes[0]]:
        if not ln.strip():
            continue
        t, err = parse_task_line(ln.strip())
        if err:
            problems.append(err)
        else:
            tasks.append(t)
    if not tasks and not problems:
        problems.append("the tasks block holds no task lines")
    return tasks, problems


def render_view(tasks: list) -> list:
    rows = ["| " + " | ".join(VIEW_HEADER) + " |", "|" + "---|" * len(VIEW_HEADER)]
    for t in tasks:
        rows.append("| " + " | ".join([t["id"], t["title"], t["issue"], t["prio"], t["raw_deps"], t["kind"],
                                        t["size"], t["raw_serves"]]) + " |")
    return rows


def finalize_body(body: str) -> str:
    text = norm_body(body)
    lines = text.split("\n")
    tasks, problems = parse_tasks_block(lines)
    if problems:
        raise InputError("; ".join(problems))
    heads = [i for i, ln in enumerate(lines) if ln.strip() == "## Plan view"]
    if len(heads) != 1:
        raise InputError("expected exactly one '## Plan view' heading")
    h = heads[0]
    nxt = next((i for i in range(h + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    view = render_view(tasks)
    region = lines[h + 1: nxt]
    opens = [i for i, ln in enumerate(region) if ln.strip() == VIEW_OPEN]
    closes = [i for i, ln in enumerate(region) if ln.strip() == VIEW_CLOSE]
    if len(opens) == 1 and len(closes) == 1 and opens[0] < closes[0]:
        region = region[: opens[0] + 1] + view + region[closes[0]:]
    elif not opens and not closes:
        region = ["", VIEW_OPEN, *view, VIEW_CLOSE, ""]
    else:
        raise InputError("the Plan view markers are malformed")
    return "\n".join(lines[: h + 1] + region + lines[nxt:])


def table_rows(content: list) -> tuple:
    """(header cells, [data rows]) of the first Markdown table in a section."""
    rows = []
    for ln in content:
        s = ln.strip()
        if s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue
            rows.append(cells)
    return (rows[0], rows[1:]) if rows else ([], [])


def find_cycle(tasks: dict) -> bool:
    state = {}

    def visit(n) -> bool:
        if state.get(n) == 1:
            return True
        if state.get(n) == 2:
            return False
        state[n] = 1
        for d in tasks[n]:
            if d in tasks and visit(d):
                return True
        state[n] = 2
        return False

    return any(visit(n) for n in tasks)


def lint_plan(body: str, cfg: dict, max_tasks: int | None = None) -> list:
    v = []
    text = norm_body(body)
    lines = text.split("\n")
    if len(text) > MAX_BODY_CHARS:
        v.append(f"body is {len(text)} chars, over the {MAX_BODY_CHARS} cap")
    # The shared redaction patterns backtrack quadratically on one very long unbroken line, so lines are
    # scanned one at a time and an over-long line is a violation by itself (never fed to redact).
    long_lines = [n for n, ln in enumerate(lines, 1) if len(ln) > MAX_LINE_CHARS]
    if long_lines:
        v.append(f"line {long_lines[0]} is over the {MAX_LINE_CHARS}-char line cap")
    if any(redact(ln) != ln for ln in lines if len(ln) <= MAX_LINE_CHARS):
        v.append("body holds a secret-shaped string, an email address or a home-directory path")
    # 1 marker
    first = lines[0] if lines else ""
    m = MARKER_RE.match(first)
    marker = None
    if not first.startswith(MARKER_PREFIX):
        v.append("the marker must be the FIRST line of the body")
    elif not m:
        v.append("marker line is malformed (needs v1, scope, window, ceiling, status, at)")
    else:
        marker = m.groupdict()
        try:
            parse_scope(marker["scope"], cfg_get(cfg, "conclave.max_scope_days", 90), datetime.now(timezone.utc))
        except InputError as e:
            v.append(f"marker scope invalid: {e}")
        if marker["start"] > marker["end"]:
            v.append("marker window dates are out of order")
        if marker["status"] not in STATUSES:
            v.append(f"marker status '{marker['status']}' is not one of {', '.join(STATUSES)}")
        for key in ("start", "end"):
            try:
                datetime.strptime(marker[key], "%Y-%m-%d")
            except ValueError:
                v.append(f"marker window date '{marker[key]}' is not a real date")
        if parse_iso(marker["at"]) is None:
            v.append("marker 'at' is not a valid timestamp")
    # 2 sections
    sections = split_sections(lines)
    names = [n for n, _, _ in sections]
    for n in names:
        if n not in SECTIONS:
            v.append(f"unexpected section '## {n}'")
    for n in SECTIONS:
        if names.count(n) == 0:
            v.append(f"missing section '## {n}'")
        elif names.count(n) > 1:
            v.append(f"section '## {n}' appears {names.count(n)} times")
    if len(names) == len(set(names)) and [n for n in names if n in SECTIONS] != [n for n in SECTIONS if n in names]:
        v.append("sections are out of order (expected: " + ", ".join(SECTIONS) + ")")
    sec = section_map(sections)
    pre = lines[: sections[0][1]] if sections else lines
    in_children = False
    for ln in lines:
        if ln.startswith("## "):
            in_children = ln[3:].strip() == "Children"
        elif CHECKBOX_RE.match(ln) and not in_children:
            v.append(f"checkbox line outside '## Children': {ln.strip()[:50]}")
            break
    if any(CHECKBOX_RE.match(ln) for ln in pre):
        v.append("checkbox line before the first section")
    summary = [ln for ln in sec.get("Summary", []) if ln.strip()]
    if len(summary) > 6:
        v.append(f"Summary has {len(summary)} non-empty lines (max 6)")
    # 3 tasks
    tasks, problems = parse_tasks_block(lines)
    v.extend(problems)
    prios = set(cfg_get(cfg, "labels.priority", {}) or {})
    limit = max_tasks if max_tasks is not None else cfg_get(cfg, "conclave.max_tasks", 12)
    prose = []
    inside = False
    for ln in sec.get("Plan", []):
        if ln.strip() == TASKS_OPEN:
            inside = True
        elif ln.strip() == TASKS_CLOSE:
            inside = False
        elif not inside and ln.strip():
            prose.append(ln)
    if len(prose) > 3:
        v.append(f"Plan prose has {len(prose)} lines (max 3)")
    if tasks:
        if TASKS_OPEN not in [ln.strip() for ln in sec.get("Plan", [])]:
            v.append("the tasks block must sit inside '## Plan'")
        ids = [t["id"] for t in tasks]
        if ids != [f"T{i}" for i in range(1, len(tasks) + 1)]:
            v.append("task ids must be unique and sequential T1..Tn in order")
        if len(tasks) > limit:
            v.append(f"{len(tasks)} tasks, over the cap of {limit}")
        known = set(ids)
        graph = {}
        for t in tasks:
            if t["prio"] not in prios:
                v.append(f"{t['id']}: prio '{t['prio']}' is not one of {', '.join(sorted(prios))}")
            if t["kind"] not in TASK_KINDS:
                v.append(f"{t['id']}: kind '{t['kind']}' is not one of {', '.join(TASK_KINDS)}")
            if t["size"] not in TASK_SIZES:
                v.append(f"{t['id']}: size '{t['size']}' is not one of {', '.join(TASK_SIZES)}")
            for d in t["deps"]:
                if d == t["id"]:
                    v.append(f"{t['id']}: depends on itself")
                elif d not in known:
                    v.append(f"{t['id']}: dep {d} does not exist")
            graph[t["id"]] = [d for d in t["deps"] if d != t["id"]]
        if find_cycle(graph):
            v.append("task deps contain a cycle")
        adopted = [t["issue"] for t in tasks if t["issue"] != "new"]
        if len(adopted) != len(set(adopted)):
            v.append("issue numbers must be unique across tasks")
    # 4 children
    adopted_nums = sorted({int(t["issue"][1:]) for t in tasks if t["issue"] != "new"})
    child_lines = [ln.strip() for ln in sec.get("Children", []) if ln.strip()]
    expected_children = [f"- [ ] #{n}" for n in adopted_nums] or ["_none yet_"]
    if "Children" in sec and tasks and child_lines != expected_children:
        v.append("'## Children' must list exactly the adopted issues, ascending, as '- [ ] #<n>' lines "
                 "(or '_none yet_' when there are none)")
    # 5 interests
    declared = []
    if "Declared interests" in sec:
        for ln in sec["Declared interests"]:
            if not ln.strip():
                continue
            im = INTEREST_LINE_RE.match(ln.rstrip())
            if im:
                declared.append(im.group(1))
            else:
                v.append(f"declared interest line does not match '- I<k>: <text>': {ln.strip()[:40]}")
        if not declared:
            v.append("no declared interests found")
        elif declared != [f"I{i}" for i in range(1, len(declared) + 1)]:
            v.append("declared interests must be numbered I1..In in order")
    serves_of = {i: sorted(t["id"] for t in tasks if i in t["serves"]) for i in declared}
    for t in tasks:
        for s in t["serves"]:
            if s not in declared:
                v.append(f"{t['id']}: serves unknown interest {s}")
    if "Interest check" in sec:
        header, rows = table_rows(sec["Interest check"])
        if header != ["Interest", "Status", "Tasks", "Evidence"]:
            v.append("Interest check table needs the header | Interest | Status | Tasks | Evidence |")
        seen = {}
        for cells in rows:
            if len(cells) != 4:
                v.append(f"Interest check row needs 4 cells: {'|'.join(cells)[:40]}")
                continue
            iid, status, tcell, evidence = cells
            seen[iid] = seen.get(iid, 0) + 1
            if iid not in declared:
                v.append(f"Interest check names unknown interest '{iid}'")
                continue
            if status not in INTEREST_STATUSES:
                v.append(f"{iid}: status '{status}' is not one of {', '.join(INTEREST_STATUSES)}")
            elif status == "unsatisfied":
                v.append(f"{iid}: unsatisfied; convert it to deferred with a reason or serve it")
            elif status in ("satisfied", "partial"):
                listed = [] if tcell in ("", "-") else sorted(x.strip() for x in tcell.split(","))
                if not listed or listed != serves_of.get(iid, []):
                    v.append(f"{iid}: {status} tasks '{tcell}' do not match the serves fields "
                             f"({', '.join(serves_of.get(iid, [])) or 'none'})")
            elif status == "deferred" and "reason:" not in evidence:
                v.append(f"{iid}: deferred needs 'reason:' in Evidence")
        for iid in declared:
            if seen.get(iid, 0) != 1:
                v.append(f"{iid}: must appear exactly once in Interest check (found {seen.get(iid, 0)})")
    # 6 verdicts
    verdict_of = {}
    if "Verdicts" in sec:
        header, rows = table_rows(sec["Verdicts"])
        if header != ["Advisor", "Verdict", "Evidence"]:
            v.append("Verdicts table needs the header | Advisor | Verdict | Evidence |")
        counts = {}
        for cells in rows:
            if len(cells) != 3:
                v.append(f"Verdicts row needs 3 cells: {'|'.join(cells)[:40]}")
                continue
            adv, verdict, evidence = cells
            counts[adv] = counts.get(adv, 0) + 1
            if adv not in ADVISOR_ROWS:
                v.append(f"Verdicts names unknown advisor '{adv}'")
            if verdict not in VERDICTS:
                v.append(f"{adv}: verdict '{verdict}' is not agree or dissent")
            elif verdict == "agree" and not CITATION_RE.search(evidence):
                v.append(f"{adv}: agree needs at least one valid citation in Evidence")
            verdict_of[adv] = verdict
        for adv in ADVISOR_ROWS:
            if counts.get(adv, 0) != 1:
                v.append(f"Verdicts needs exactly one row for {adv} (found {counts.get(adv, 0)})")
    if "Dissent and open points" in sec:
        dis = [ln.strip() for ln in sec["Dissent and open points"] if ln.strip()]
        for adv, verdict in verdict_of.items():
            if verdict == "dissent" and not any(adv in ln for ln in dis if ln.lower() != "none"):
                v.append(f"{adv}: dissent has no matching line in 'Dissent and open points'")
    # 7 plan view
    if "Plan view" in sec and tasks:
        region = sec["Plan view"]
        opens = [i for i, ln in enumerate(region) if ln.strip() == VIEW_OPEN]
        closes = [i for i, ln in enumerate(region) if ln.strip() == VIEW_CLOSE]
        if len(opens) != 1 or len(closes) != 1 or closes[0] < opens[0]:
            v.append("Plan view needs exactly one view marker pair")
        else:
            got = [ln.rstrip() for ln in region[opens[0] + 1: closes[0]] if ln.strip()]
            if got != render_view(tasks):
                v.append("Plan view differs from the render of the tasks block; run finalize")
    # 8 run record
    if "Run record" in sec:
        rec = [ln.strip() for ln in sec["Run record"] if ln.strip() and ln.strip() != "---"]
        rr = RUN_RECORD_RE.match(rec[0]) if rec else None
        if not rr:
            v.append("Run record needs 'rounds: n | objection-cycles: n | spend-usd: x|unmeasured | "
                     "ceiling-usd: x|none | status: s'")
        elif marker:
            if rr.group(5) != marker["status"]:
                v.append("Run record status differs from the marker status")
            if (rr.group(4) == "none") != (marker["ceiling"] == "none") or \
                    (rr.group(4) != "none" and float(rr.group(4)) != float(marker["ceiling"])):
                v.append("Run record ceiling-usd differs from the marker ceiling")
    # 9 AI note
    rules = [i for i, ln in enumerate(lines) if ln.strip() == "---"]
    tag = cfg_get(cfg, "git.attribution.ai_tag", "")
    if not rules or not any(ln.strip() for ln in lines[rules[-1] + 1:]):
        v.append("the AI note is missing after the final '---'")
    elif tag and tag not in "\n".join(lines[rules[-1] + 1:]):
        v.append(f"the AI note must carry the configured tag {tag}")
    return v


def read_body(spec: str) -> str:
    return read_text(spec)


def cmd_finalize(args, cfg) -> int:
    try:
        out = finalize_body(read_body(args.body_file))
    except (InputError, OSError, ValueError) as e:
        return fail(f"cannot finalize: {e}", EXIT_BAD)
    sys.stdout.write(out)
    return EXIT_OK


def cmd_lint_plan(args, cfg) -> int:
    try:
        body = read_body(args.body_file)
    except (OSError, ValueError) as e:
        return fail(f"cannot read body: {e}", EXIT_BAD)
    violations = lint_plan(body, cfg, args.max_tasks)
    if violations:
        for x in violations:
            print(x)
        return EXIT_LINT
    print("OK: plan body conforms")
    return EXIT_OK


def parse_plan(body: str, cfg: dict) -> dict:
    text = norm_body(body)
    lines = text.split("\n")
    m = MARKER_RE.match(lines[0])
    tasks, _ = parse_tasks_block(lines)
    sec = section_map(split_sections(lines))
    interests = [{"id": im.group(1), "text": im.group(2)} for im in
                 (INTEREST_LINE_RE.match(ln.rstrip()) for ln in sec.get("Declared interests", [])) if im]
    children = [int(x) for x in re.findall(r"^- \[ \] #(\d+)\s*$", "\n".join(sec.get("Children", [])), re.M)]
    return {
        "marker": {"scope": m["scope"], "window": f"{m['start']}..{m['end']}",
                   "ceiling": None if m["ceiling"] == "none" else float(m["ceiling"]),
                   "status": m["status"], "at": m["at"]},
        "interests": interests,
        "tasks": [{"id": t["id"], "title": t["title"], "issue": None if t["issue"] == "new" else int(t["issue"][1:]),
                   "prio": t["prio"], "deps": t["deps"], "kind": t["kind"], "size": t["size"],
                   "serves": t["serves"]} for t in tasks],
        "children": children,
    }


def cmd_tasks(args, cfg) -> int:
    try:
        body = read_body(args.body_file)
    except (OSError, ValueError) as e:
        return fail(f"cannot read body: {e}", EXIT_BAD)
    violations = lint_plan(body, cfg)
    if violations:
        for x in violations:
            print(x)
        return EXIT_LINT
    emit(parse_plan(body, cfg))
    return EXIT_OK


# --- cli -------------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-root", help="directory holding kingdom.config.json (default: auto-detect)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("scope")
    p.add_argument("--value")
    p.add_argument("--now")
    p.set_defaults(fn=cmd_scope)
    p = sub.add_parser("parse-args")
    p.add_argument("--text", required=True, help="the arguments string, or - for stdin")
    p.set_defaults(fn=cmd_parse_args)
    p = sub.add_parser("ceiling")
    p.add_argument("--override-usd", type=float)
    p.set_defaults(fn=cmd_ceiling)
    p = sub.add_parser("spend")
    p.add_argument("--since", required=True)
    p.add_argument("--repo-path", action="append", help="repo root; repeat for each worktree path")
    p.add_argument("--root")
    p.add_argument("--rates-file")
    p.add_argument("--pricing-file")
    p.add_argument("--max-bytes", type=int, default=100_000_000)
    p.set_defaults(fn=cmd_spend)
    p = sub.add_parser("gate")
    p.add_argument("--ceiling-usd", required=True)
    p.add_argument("--spent-usd", required=True)
    p.add_argument("--round", type=int, required=True)
    p.add_argument("--max-rounds", type=int)
    p.add_argument("--batch-costs", default="")
    p.set_defaults(fn=cmd_gate)
    p = sub.add_parser("finalize")
    p.add_argument("--body-file", required=True, help="path, or - for stdin")
    p.set_defaults(fn=cmd_finalize)
    p = sub.add_parser("lint-plan")
    p.add_argument("--body-file", required=True, help="path, or - for stdin")
    p.add_argument("--max-tasks", type=int)
    p.set_defaults(fn=cmd_lint_plan)
    p = sub.add_parser("tasks")
    p.add_argument("--body-file", required=True, help="path, or - for stdin")
    p.set_defaults(fn=cmd_tasks)
    return ap


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    if _IMPORT_ERROR is not None:
        print(f"cannot import retro_tools: {_IMPORT_ERROR}", file=sys.stderr)
        return EXIT_BAD
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config_root)
    except (OSError, ValueError) as e:
        return fail(f"config error: {e}", EXIT_BAD)
    return args.fn(args, cfg)


if __name__ == "__main__":
    sys.exit(main())
