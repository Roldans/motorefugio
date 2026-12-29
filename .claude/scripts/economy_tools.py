#!/usr/bin/env python3
"""Deterministic helpers for the economy skill (stdlib only, read-only: nothing here writes outside stdout).

Subcommands:
  report [--days N | --since ISO] [--until ISO] [--issue N] [--top N] [--strict] [--format json|md]
                                  token and estimated-USD report from local transcripts, by model, day, skill, issue
  pricing-check [--days N | --since ISO] [--max-age-days N]
                                  validate the pricing file, list unpriced models seen in the window, check staleness
  context [--session-id S] [--max-age-minutes N]
                                  how full the current session's context window is (propose/urgent thresholds)

Scope flags (all subcommands): --root DIR  --repo-path P (repeatable)  --all-repos  --max-bytes N  --max-files N
                               --now ISO (test hook)    report and pricing-check also take --pricing-file F

Global option (before the subcommand): --config-root DIR  read kingdom.config.json from DIR.
Exit codes: 0 ok, 2 bad input, 6 alert (pricing-check always; report only with --strict).
Codes 1, 3, 4, 5 and 7 are unused. Every figure is an estimate from local transcripts, not an invoice.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from decimal import ROUND_FLOOR, ROUND_HALF_EVEN, Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

_IMPORT_ERROR = None
try:
    from retro_tools import block_texts, emit, fail, parse_iso, read_text, redact, resolve_root, under
    from conclave_tools import (RATE_FIELDS, USAGE_FIELDS, InputError, cfg_get, default_pricing_path, is_number,
                                load_config, load_pricing, match_rate, tok, validate_rates)
    from validate import HARNESS_COMMANDS
except ImportError as _e:  # pragma: no cover - exercised by a test that blocks the import
    _IMPORT_ERROR = _e

import config_resolver  # noqa: E402

EXIT_OK, EXIT_BAD, EXIT_ALERT = 0, 2, 6

SCHEMA = "economy-report/v1"
NONE_LABEL, OTHER_LABEL = "(none)", "(other)"
SAFE_MODEL_ID = re.compile(r"[A-Za-z0-9._:/-]{1,80}")
INVALID_MODEL_LABEL = "<invalid-model-id>"


def safe_model(model: str) -> str:
    """The model id as printed: anything outside [A-Za-z0-9._:/-]{1,80} becomes a fixed label (output only)."""
    return model if SAFE_MODEL_ID.fullmatch(model) else INVALID_MODEL_LABEL


LABEL_RE = re.compile(r"[A-Za-z0-9._:-]{1,64}")
CMD_RE = re.compile(r"<command-name>\s*/?([^<\s]*)\s*</command-name>")
SKILL_PATH_RE = re.compile(r"(^|[\\/])\.claude[\\/]skills[\\/]([A-Za-z0-9._-]+)[\\/]SKILL\.md$")
LEVELS = ("ok", "propose", "urgent", "unknown")
DEFAULT_MAX_BYTES = 100_000_000
DEFAULT_MAX_FILES = 2000
MAX_DAYS = 3650

# Always emitted in `unverified` and listed in .claude/context/economy/attribution.md.
UNVERIFIED = (
    "Skill tool_use, command-name and gitBranch record shapes are fixture-only until probe E-a",
    "gitBranch and file location of subagent records are unverified; subagents inherit the parent's skill and issue",
    "cache-write 1h tier, long-context, fast-mode, batch and server-tool surcharges are not priced; "
    "cache_creation tokens use the single cache_write rate",
    "transcript retention is unverified: days older than coverage.oldest_record_at are unmeasured, not zero",
    "the context window size (hygiene.window_tokens) is an assumption",
    "skill attribution is a heuristic",
)


# --- config and pricing ----------------------------------------------------------------------------------

def config_root_of(args) -> Path:
    return Path(args.config_root) if args.config_root else config_resolver.find_root()


def now_from(text) -> datetime:
    if text is None:
        return datetime.now(timezone.utc)
    dt = parse_iso(text)
    if dt is None:
        raise InputError("--now must be ISO-8601")
    return dt


def zulu(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def load_rates(args, cfg: dict, now: datetime) -> tuple:
    """(rates, pricing meta). Same precedence as `spend`: a non-empty budget.rates_usd_per_mtok overrides the
    pricing file (--pricing-file or the shipped default; an explicit file must exist, the default may be absent)."""
    config_rates = validate_rates(cfg_get(cfg, "budget.rates_usd_per_mtok", {}))
    if config_rates:
        return config_rates, {"as_of": None, "stale": None, "source": None, "source_file": "config"}
    custom = bool(getattr(args, "pricing_file", None))
    path = Path(args.pricing_file) if custom else default_pricing_path(config_root_of(args))
    stale_days = cfg_get(cfg, "economy.pricing_stale_days", 90)
    if not custom and not path.is_file():
        return {}, {"as_of": None, "stale": None, "source": None, "source_file": "default"}
    data = load_pricing(path)
    age = (now.astimezone(timezone.utc).date() - datetime.strptime(data["as_of"], "%Y-%m-%d").date()).days
    return data["models"], {"as_of": data["as_of"], "stale": age > stale_days, "source": data["source"],
                            "source_file": "custom" if custom else "default", "_age_days": age}


# --- window and scope ------------------------------------------------------------------------------------

def positive_int(text, label: str, cap=None) -> int:
    try:
        v = int(str(text))
    except ValueError:
        raise InputError(f"{label} must be an integer")
    if v < 1 or (cap is not None and v > cap):
        raise InputError(f"{label} must be between 1 and {cap}" if cap else f"{label} must be >= 1")
    return v


def window_of(args, cfg: dict, now: datetime) -> tuple:
    if args.since is not None:
        since = parse_iso(args.since)
        if since is None:
            raise InputError("--since must be ISO-8601")
    else:
        days = positive_int(args.days, "--days", MAX_DAYS) if args.days is not None \
            else cfg_get(cfg, "economy.default_days", 7)
        since = now - timedelta(days=days)
    until = now
    if getattr(args, "until", None) is not None:
        until = parse_iso(args.until)
        if until is None:
            raise InputError("--until must be ISO-8601")
    if since >= until:
        raise InputError("the window is empty: --since must be before --until")
    return since, until


def scope_of(args) -> tuple:
    if args.all_repos:
        return [], True
    return list(args.repo_path or [os.getcwd()]), False


def branch_regex(template):
    """Anchored regex for git.branch_template ({type}, {issue}, {slug}); None when it cannot name an issue."""
    if not isinstance(template, str) or template.count("{issue}") != 1:
        return None
    pat = ""
    for part in re.split(r"(\{type\}|\{issue\}|\{slug\})", template):
        if part == "{type}":
            pat += r"[A-Za-z0-9_.-]+"
        elif part == "{issue}":
            pat += r"(?P<issue>[1-9]\d*)"
        elif part == "{slug}":
            pat += r".+"
        else:
            pat += re.escape(part)
    try:
        return re.compile(pat)
    except re.error:
        return None


class Attribution:
    def __init__(self, cfg: dict):
        self.issue_re = branch_regex(cfg_get(cfg, "git.branch_template", "{type}/{issue}-{slug}"))
        self.protected = frozenset(cfg_get(cfg, "git.protected_branches", []) or [])
        self.builtins = frozenset(HARNESS_COMMANDS)

    def issue(self, branch) -> str:
        if not branch or branch in self.protected or self.issue_re is None:
            return NONE_LABEL
        m = self.issue_re.fullmatch(branch)
        return f"#{m.group('issue')}" if m else NONE_LABEL

    def label(self, name):
        """A skill label for a raw signal name, or None when the signal never starts a label."""
        if not isinstance(name, str) or name in self.builtins:
            return None
        return name if LABEL_RE.fullmatch(name) else OTHER_LABEL


def signal_names(rtype, msg: dict) -> list:
    """Raw skill-signal names carried by one record. Message content is read for these three signals only."""
    out = []
    content = msg.get("content")
    if rtype == "user":
        for text in block_texts(content):
            out.extend(CMD_RE.findall(text))
    elif rtype == "assistant" and isinstance(content, list):
        for b in content:
            if not isinstance(b, dict) or b.get("type") != "tool_use" or not isinstance(b.get("input"), dict):
                continue
            if b.get("name") == "Skill" and isinstance(b["input"].get("skill"), str):
                out.append(b["input"]["skill"])
            elif b.get("name") == "Read" and isinstance(b["input"].get("file_path"), str):
                m = SKILL_PATH_RE.search(b["input"]["file_path"])
                if m:
                    out.append(m.group(2))
    return out


# --- transcript scanning ---------------------------------------------------------------------------------

def scan_file(path: Path, subagent: bool, since, until, repo_paths: list, all_repos: bool, attr: Attribution) -> dict:
    """One pass over one transcript. Returns cwd_hit, the in-window counted messages (tokens, model, timestamp,
    skill and branch at that moment), the per-record state timeline (for subagents to inherit), the first
    timestamp, and the oldest/newest counted-shape record. Only counts, labels and model names leave this."""
    cwd_hit = all_repos
    cwd_seen = {}
    msgs, timeline = [], []
    first_ts, oldest, newest = None, None, None
    skill, branch = NONE_LABEL, None
    with path.open(encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f):
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            cwd = rec.get("cwd")
            if not cwd_hit and isinstance(cwd, str):
                if cwd not in cwd_seen:
                    cwd_seen[cwd] = any(under(cwd, rp) for rp in repo_paths)
                cwd_hit = cwd_seen[cwd]
            ts = parse_iso(rec["timestamp"]) if isinstance(rec.get("timestamp"), str) else None
            gb = rec.get("gitBranch")
            if isinstance(gb, str) and gb:
                branch = gb
            rtype, msg = rec.get("type"), rec.get("message")
            names = []
            if isinstance(msg, dict):
                if not subagent:
                    names = signal_names(rtype, msg)
                usage, model = msg.get("usage"), msg.get("model")
                if rtype == "assistant" and isinstance(usage, dict) and ts is not None \
                        and isinstance(model, str) and not model.startswith("<"):
                    oldest = ts if oldest is None or ts < oldest else oldest
                    newest = ts if newest is None or ts > newest else newest
                    if since <= ts < until:
                        mid = msg.get("id")
                        key = ("id", mid) if isinstance(mid, str) and mid else ("line", str(path), n)
                        msgs.append({"key": key, "ts": ts, "model": model, "line": n, "skill": skill, "branch": branch,
                                     "usage": {name: tok(usage.get(src)) for name, src in USAGE_FIELDS}})
            for name in names:
                label = attr.label(name)
                if label is not None:
                    skill = label
            if ts is not None:
                timeline.append((ts, skill, branch))
                first_ts = ts if first_ts is None or ts < first_ts else first_ts
    return {"cwd_hit": cwd_hit, "msgs": msgs, "timeline": timeline, "first_ts": first_ts,
            "oldest": oldest, "newest": newest}


def state_at(scan, ts) -> tuple:
    """(skill, branch) of a parent transcript after its last record at or before `ts` (file order)."""
    skill, branch = NONE_LABEL, None
    for t, sk, br in scan["timeline"]:
        if t <= ts:
            skill, branch = sk, br
    return skill, branch


def transcript_files(root: Path) -> set:
    return {p for p in [*root.glob("*.jsonl"), *root.glob("*/*.jsonl"), *root.glob("*/*/subagents/*.jsonl")]
            if p.is_file()}


def collect(root: Path, since, until, repo_paths: list, all_repos: bool, attr: Attribution, max_bytes: int,
            max_files: int, issue_filter) -> dict:
    """Merge the counted messages of every in-scope transcript. Returns the merged map and run facts."""
    out = {"sessions": 0, "merged": {}, "notes": [], "oldest": None, "newest": None}
    if not root.is_dir():
        out["notes"].append("transcripts root not found; nothing measured")
        return out
    files = []
    for p in sorted(transcript_files(root)):
        st = p.stat()
        mtime = datetime.fromtimestamp(st.st_mtime, timezone.utc)
        if mtime < since:
            continue
        files.append((mtime, p))
    if len(files) > max_files:
        files.sort(key=lambda t: t[0], reverse=True)
        out["notes"].append(f"{len(files) - max_files} older transcript files omitted (cap {max_files})")
        files = files[:max_files]
    cache = {}

    def get(path: Path, subagent: bool):
        if path in cache:
            return cache[path]
        result = None
        try:
            if path.stat().st_size > max_bytes:
                out["notes"].append(f"skipped {path.name}: over the {max_bytes}-byte cap")
            else:
                result = scan_file(path, subagent, since, until, repo_paths, all_repos, attr)
        except OSError as e:
            out["notes"].append(f"skipped {path.name}: {e.__class__.__name__}")
        cache[path] = result
        return result

    merged = out["merged"]
    for _, p in sorted(files, key=lambda t: str(t[1])):
        subagent = p.parent.name == "subagents"
        scan = get(p, subagent)
        if scan is None or not scan["cwd_hit"]:
            continue
        for k in ("oldest", "newest"):
            if scan[k] is not None:
                cur = out[k]
                out[k] = scan[k] if cur is None or (scan[k] < cur if k == "oldest" else scan[k] > cur) else cur
        if not scan["msgs"]:
            continue
        parent_skill, parent_branch = NONE_LABEL, None
        if subagent and scan["first_ts"] is not None:
            parent = p.parent.parent.parent / (p.parent.parent.name + ".jsonl")
            pscan = get(parent, False) if parent.is_file() else None
            if pscan is not None:
                parent_skill, parent_branch = state_at(pscan, scan["first_ts"])
        out["sessions"] += 1
        for m in scan["msgs"]:
            skill = parent_skill if subagent else m["skill"]
            issue = attr.issue(parent_branch if subagent else m["branch"])
            where = (m["ts"], str(p), m["line"])
            entry = merged.get(m["key"])
            if entry is None:
                merged[m["key"]] = {"usage": dict(m["usage"]), "where": where, "model": m["model"],
                                    "skill": skill, "issue": issue, "files": {p}}
                continue
            entry["usage"] = {k: max(entry["usage"][k], m["usage"][k]) for k in entry["usage"]}
            entry["files"].add(p)
            if where < entry["where"]:
                entry.update(where=where, model=m["model"], skill=skill, issue=issue)
    if issue_filter is not None:
        want = f"#{issue_filter}"
        merged = {k: v for k, v in merged.items() if v["issue"] == want}
        out["merged"] = merged
        out["sessions"] = len({p for v in merged.values() for p in v["files"]})
    return out


# --- aggregation -----------------------------------------------------------------------------------------

class Agg:
    __slots__ = ("tokens", "micro", "unpriced")

    def __init__(self):
        self.tokens = {k: 0 for k in RATE_FIELDS}
        self.micro = Decimal(0)
        self.unpriced = 0

    def add(self, usage: dict, micro) -> None:
        for k in RATE_FIELDS:
            self.tokens[k] += usage[k]
        if micro is None:
            self.unpriced += 1
        else:
            self.micro += micro

    def merge(self, other: "Agg") -> None:
        for k in RATE_FIELDS:
            self.tokens[k] += other.tokens[k]
        self.micro += other.micro
        self.unpriced += other.unpriced

    def total_tokens(self) -> int:
        return sum(self.tokens.values())


def message_micro(usage: dict, rate):
    """Exact cost of one message in micro-USD (tokens x USD per million tokens), or None when unpriced."""
    if rate is None:
        return None
    return sum(Decimal(usage[k]) * Decimal(str(rate[k])) for k in RATE_FIELDS)


def round_micro(x: Decimal) -> int:
    return int(x.quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


def usd(micro) -> float:
    return float(Decimal(micro).scaleb(-6))


def apportion(exact: dict, target: int) -> dict:
    """Round exact micro-USD values to integers that sum to `target` (largest-remainder), deterministic."""
    if not exact:
        return {}
    floors = {k: int(v.to_integral_value(ROUND_FLOOR)) for k, v in exact.items()}
    rem = {k: exact[k] - floors[k] for k in exact}
    diff = target - sum(floors.values())
    if diff > 0:
        order = sorted(exact, key=lambda k: (-rem[k], k))
        for i in range(diff):
            floors[order[i % len(order)]] += 1
    elif diff < 0:
        order = sorted(exact, key=lambda k: (rem[k], k))
        while diff < 0 and any(floors[k] > 0 for k in order):
            for k in order:
                if diff < 0 and floors[k] > 0:
                    floors[k] -= 1
                    diff += 1
    return floors


def fold_top(buckets: dict, top: int) -> dict:
    """Keep the top N labelled buckets by priced USD (ties: tokens, then name); fold the rest into (other)."""
    special = {NONE_LABEL, OTHER_LABEL}
    named = [k for k in buckets if k not in special]
    named.sort(key=lambda k: (-buckets[k].micro, -buckets[k].total_tokens(), k))
    keep, drop = set(named[:top]), named[top:]
    if not drop:
        return buckets
    out = {k: v for k, v in buckets.items() if k in keep or k == NONE_LABEL}
    other = out.setdefault(OTHER_LABEL, Agg())
    if OTHER_LABEL in buckets:
        other.merge(buckets[OTHER_LABEL])
    for k in drop:
        other.merge(buckets[k])
    return out


def render_bucket(agg: Agg, micro_int: int) -> dict:
    return {**agg.tokens, "usd": None if agg.unpriced else usd(micro_int), "usd_priced": usd(micro_int)}


def render_dim(buckets: dict, target: int, sort_by_usd: bool) -> dict:
    ints = apportion({k: v.micro for k, v in buckets.items()}, target)
    keys = sorted(buckets, key=(lambda k: (-ints[k], -buckets[k].total_tokens(), k)) if sort_by_usd else (lambda k: k))
    return {k: render_bucket(buckets[k], ints[k]) for k in keys}


def build_report(args, cfg: dict) -> tuple:
    """(report dict, exit code). Raises InputError for bad input."""
    now = now_from(args.now)
    since, until = window_of(args, cfg, now)
    issue_filter = positive_int(args.issue, "--issue") if args.issue is not None else None
    top = positive_int(args.top, "--top")
    rates, pmeta = load_rates(args, cfg, now)
    repo_paths, all_repos = scope_of(args)
    run = collect(resolve_root(args.root), since, until, repo_paths, all_repos, Attribution(cfg),
                  args.max_bytes, args.max_files, issue_filter)
    models, days, skills, issues, total = {}, {}, {}, {}, Agg()
    priced_models = {}
    with_skill = with_issue = 0
    for e in run["merged"].values():
        rate = priced_models.setdefault(e["model"], match_rate(e["model"], rates))
        micro = message_micro(e["usage"], rate)
        day = e["where"][0].astimezone(timezone.utc).date().isoformat()
        for dim, key in ((models, safe_model(e["model"])), (days, day), (skills, e["skill"]), (issues, e["issue"]), (None, None)):
            agg = total if dim is None else dim.setdefault(key, Agg())
            agg.add(e["usage"], micro)
        with_skill += e["skill"] != NONE_LABEL
        with_issue += e["issue"] != NONE_LABEL
    messages = len(run["merged"])
    notes = list(run["notes"])
    unpriced = sorted(m for m, a in models.items() if a.unpriced)
    measured = run["sessions"] > 0
    if not measured:
        notes.append("no matching transcripts; spend cannot be measured")
    elif unpriced:
        notes.append("unpriced model(s): " + ", ".join(unpriced))
    if run["oldest"] is not None and run["oldest"] > since:
        notes.append("the oldest scanned record is later than the window start; earlier time is unmeasured, not zero")
    # by_model rounds per model (as `spend` does) and fixes the total; the other dimensions apportion to it
    model_ints = {m: round_micro(a.micro) for m, a in models.items()}
    target = sum(model_ints.values())
    by_model = {m: render_bucket(models[m], model_ints[m]) for m in sorted(models)}
    skills, issues = fold_top(skills, top), fold_top(issues, top)
    totals = {**total.tokens, "usd": usd(target) if measured and not unpriced else None,
              "usd_priced": usd(target) if measured else None}
    alerts = [{"kind": "unpriced-model", "model": m, "tokens": models[m].total_tokens(),
               "action": f"add a price for {m} to .claude/context/pricing.json (the King edits it from the vendor's "
                         "public pricing page)"} for m in unpriced]
    pricing = {k: v for k, v in pmeta.items() if not k.startswith("_")}
    report = {
        "schema": SCHEMA,
        "window": {"since": zulu(since), "until": zulu(until)},
        "scope": {"all_repos": all_repos, "repo_paths": len(repo_paths)},
        "sessions": run["sessions"],
        "messages": messages,
        "coverage": {"oldest_record_at": zulu(run["oldest"]) if run["oldest"] else None,
                     "newest_record_at": zulu(run["newest"]) if run["newest"] else None},
        "pricing": pricing,
        "totals": totals,
        "by_model": by_model,
        "by_day": render_dim(days, target, False),
        "by_skill": render_dim(skills, target, True),
        "by_issue": render_dim(issues, target, True),
        "attribution": {"messages_with_skill": with_skill, "messages_with_issue": with_issue,
                        "messages_total": messages},
        "unpriced": unpriced,
        "alerts": alerts,
        "unverified": list(UNVERIFIED),
        "notes": [redact(n) for n in notes],
    }
    return report, EXIT_ALERT if (args.strict and alerts) else EXIT_OK


def fmt_usd(v) -> str:
    return "unknown" if v is None else f"{v:.6f}"


def render_md(r: dict) -> str:
    L = ["# Economy report (estimated USD, from local transcripts, not an invoice)", ""]
    if r["alerts"]:
        L += ["## Alerts", ""]
        L += [f"> **Alert: unpriced model** `{a['model']}` (`{a['tokens']}` tokens). Dollar totals that include it "
              f"are unknown, not low. Action: {a['action']}." for a in r["alerts"]]
        L.append("")
    w, t = r["window"], r["totals"]
    L += [f"Window: {w['since']} to {w['until']} (UTC, end exclusive)",
          f"Sessions: {r['sessions']}  Messages: {r['messages']}",
          f"Coverage: oldest record {r['coverage']['oldest_record_at'] or 'none'}, "
          f"newest {r['coverage']['newest_record_at'] or 'none'}",
          f"Pricing: as of {r['pricing']['as_of'] or 'none'}, stale {r['pricing']['stale']}, "
          f"file {r['pricing']['source_file']}", "",
          "## Totals", "",
          "| Input | Output | Cache write | Cache read | Estimated USD | Priced USD |", "|---|---|---|---|---|---|",
          f"| {t['input']} | {t['output']} | {t['cache_write']} | {t['cache_read']} | {fmt_usd(t['usd'])} | "
          f"{fmt_usd(t['usd_priced'])} |", ""]
    for title, key, col in (("By model", "by_model", "model"), ("By day", "by_day", "day"),
                            ("By skill", "by_skill", "skill"), ("By issue", "by_issue", "issue")):
        L += [f"## {title}", "", f"| {col} | Input | Output | Cache write | Cache read | Estimated USD | Priced USD |",
              "|---|---|---|---|---|---|---|"]
        for name, b in r[key].items():
            L.append(f"| {name} | {b['input']} | {b['output']} | {b['cache_write']} | {b['cache_read']} | "
                     f"{fmt_usd(b['usd'])} | {fmt_usd(b['usd_priced'])} |")
        L.append("")
    a = r["attribution"]
    L += [f"Attribution: skill on {a['messages_with_skill']} of {a['messages_total']} messages, "
          f"issue on {a['messages_with_issue']} of {a['messages_total']} ((none) means not attributed, not no spend)", ""]
    if r["notes"]:
        L += ["## Notes", ""] + [f"- {n}" for n in r["notes"]] + [""]
    L += ["## Unverified", ""] + [f"- {u}" for u in r["unverified"]]
    return "\n".join(L) + "\n"


def cmd_report(args, cfg) -> int:
    try:
        report, code = build_report(args, cfg)
    except (InputError, OSError, ValueError) as e:
        return fail(str(e), EXIT_BAD)
    if args.format == "md":
        sys.stdout.write(render_md(report))
    else:
        emit(report)
    return code


# --- pricing-check ---------------------------------------------------------------------------------------

def cmd_pricing_check(args, cfg) -> int:
    args.until = None
    try:
        now = now_from(args.now)
        since, until = window_of(args, cfg, now)
        stale_days = positive_int(args.max_age_days, "--max-age-days", 3650) if args.max_age_days is not None \
            else cfg_get(cfg, "economy.pricing_stale_days", 90)
        custom = bool(args.pricing_file)
        path = Path(args.pricing_file) if custom else default_pricing_path(config_root_of(args))
        notes, rates, as_of, age = [], {}, None, None
        config_rates = validate_rates(cfg_get(cfg, "budget.rates_usd_per_mtok", {}))
        if config_rates:
            rates = config_rates
            notes.append("budget.rates_usd_per_mtok is set and overrides the pricing file (as spend does)")
        elif path.is_file() or custom:
            data = load_pricing(path)
            rates, as_of = data["models"], data["as_of"]
            age = (now.astimezone(timezone.utc).date() - datetime.strptime(as_of, "%Y-%m-%d").date()).days
        else:
            notes.append("no pricing file found; every model is unpriced")
        repo_paths, all_repos = scope_of(args)
        run = collect(resolve_root(args.root), since, until, repo_paths, all_repos, Attribution(cfg),
                      args.max_bytes, args.max_files, None)
    except (InputError, OSError, ValueError) as e:
        return fail(f"pricing file or input invalid: {e}", EXIT_BAD)
    tokens = {}
    for e in run["merged"].values():
        if match_rate(e["model"], rates) is None:
            label = safe_model(e["model"])
            tokens[label] = tokens.get(label, 0) + sum(e["usage"].values())
    unpriced = [{"model": m, "tokens": tokens[m]} for m in sorted(tokens)]
    stale = age is not None and age > stale_days
    if stale:
        notes.append(f"the price table is {age} days old (limit {stale_days})")
    notes.extend(run["notes"])
    if run["sessions"] == 0:
        notes.append("no matching transcripts in the window; unpriced models cannot be listed")
    emit({"valid": True, "as_of": as_of, "age_days": age, "stale": stale, "entries": len(rates),
          "unpriced": unpriced, "notes": [redact(n) for n in notes]})
    return EXIT_ALERT if unpriced or stale else EXIT_OK


# --- context ---------------------------------------------------------------------------------------------

def context_scan(path: Path, repo_paths: list, all_repos: bool) -> dict:
    """cwd hit, session id and the last non-sidechain assistant message of one main transcript."""
    cwd_hit, sid, last, branch = all_repos, None, None, None
    cwd_seen = {}
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            cwd = rec.get("cwd")
            if not cwd_hit and isinstance(cwd, str):
                if cwd not in cwd_seen:
                    cwd_seen[cwd] = any(under(cwd, rp) for rp in repo_paths)
                cwd_hit = cwd_seen[cwd]
            if sid is None and isinstance(rec.get("sessionId"), str):
                sid = rec["sessionId"]
            gb = rec.get("gitBranch")
            if isinstance(gb, str) and gb:
                branch = gb
            msg = rec.get("message")
            if rec.get("type") != "assistant" or rec.get("isSidechain") or not isinstance(msg, dict) \
                    or not isinstance(msg.get("usage"), dict):
                continue
            ts = parse_iso(rec["timestamp"]) if isinstance(rec.get("timestamp"), str) else None
            model = msg.get("model")
            if ts is None or not isinstance(model, str) or model.startswith("<"):
                continue
            u = msg["usage"]
            last = {"ts": ts, "model": model, "branch": branch,
                    "tokens": tok(u.get("input_tokens")) + tok(u.get("cache_creation_input_tokens"))
                    + tok(u.get("cache_read_input_tokens"))}
    return {"cwd_hit": cwd_hit, "sid": sid, "last": last}


def cmd_context(args, cfg) -> int:
    try:
        now = now_from(args.now)
        max_age = positive_int(args.max_age_minutes, "--max-age-minutes", 100000)
        window = cfg_get(cfg, "hygiene.window_tokens", 200000)
        propose = cfg_get(cfg, "hygiene.propose_pct", 60)
        urgent = cfg_get(cfg, "hygiene.urgent_pct", 85)
        if not all(is_number(v) for v in (window, propose, urgent)) or window <= 0:
            raise InputError("hygiene.window_tokens, propose_pct and urgent_pct must be numbers")
        repo_paths, all_repos = scope_of(args)
        root = resolve_root(args.root)
        wanted = args.session_id if args.session_id is not None else os.environ.get("CLAUDE_CODE_SESSION_ID")
        if wanted is not None and not wanted.strip():
            wanted = None
    except (InputError, OSError, ValueError) as e:
        return fail(str(e), EXIT_BAD)
    out = {"session": None, "last_turn_at": None, "model": None, "context_tokens": None, "window_tokens": window,
           "pct": None, "level": "unknown", "issue": None, "note": ""}
    notes = []
    found, by_id = None, False
    if root.is_dir():
        cands = []
        for p in {*root.glob("*.jsonl"), *root.glob("*/*.jsonl")}:
            if p.is_file():
                st = p.stat()
                cands.append((st.st_mtime, str(p), p, st.st_size))
        cands.sort(reverse=True)
        cands = cands[:args.max_files]
        scans = {}
        for _, key, p, size in cands:
            if size > args.max_bytes:
                notes.append(f"skipped {p.name}: over the {args.max_bytes}-byte cap")
                continue
            try:
                scans[key] = context_scan(p, repo_paths, all_repos)
            except OSError as e:
                notes.append(f"skipped {p.name}: {e.__class__.__name__}")
                continue
            s = scans[key]
            if wanted is not None and s["sid"] == wanted:
                found, by_id = s, True
                break
            if wanted is None and s["cwd_hit"]:
                found = s
                break
        if found is None and wanted is not None:
            found = next((scans[k] for _, k, _, _ in cands if k in scans and scans[k]["cwd_hit"]), None)
            if found is not None:
                notes.append("session id not found in the transcripts; used the newest transcript with a matching cwd")
    else:
        notes.append("transcripts root not found")
    if found is None:
        notes.append("no matching transcript; the context size is unknown")
    elif found["last"] is None:
        out["session"] = (found["sid"] or "")[:8] or None
        notes.append("the transcript has no assistant message yet; the context size is unknown")
    else:
        last = found["last"]
        out["session"] = (found["sid"] or "")[:8] or None
        out.update(last_turn_at=zulu(last["ts"]), model=safe_model(last["model"]), context_tokens=last["tokens"])
        pct = last["tokens"] * 100 / window
        out["pct"] = int(pct * 100) / 100
        branch_issue = Attribution(cfg).issue(last["branch"])
        out["issue"] = int(branch_issue[1:]) if branch_issue != NONE_LABEL else None
        age_min = (now - last["ts"]).total_seconds() / 60
        if age_min > max_age:
            notes.append(f"the last turn is {int(age_min)} minutes old (cap {max_age}); the live context size is unknown")
        elif last["tokens"] * 100 >= urgent * window:
            out["level"] = "urgent"
        elif last["tokens"] * 100 >= propose * window:
            out["level"] = "propose"
        else:
            out["level"] = "ok"
        if not by_id:
            notes.append("the newest matching transcript may not be this session when sessions run in parallel")
    out["note"] = redact("; ".join(notes))
    emit(out)
    return EXIT_OK


# --- cli -------------------------------------------------------------------------------------------------

def add_scope(p, pricing: bool, window: bool, until: bool) -> None:
    p.add_argument("--root")
    p.add_argument("--repo-path", action="append", help="repo root; repeat for each worktree path")
    p.add_argument("--all-repos", action="store_true", help="ignore the cwd gate; output never holds a path")
    p.add_argument("--max-bytes", type=int, default=DEFAULT_MAX_BYTES)
    p.add_argument("--max-files", type=int, default=DEFAULT_MAX_FILES)
    p.add_argument("--now", help="ISO-8601 'now' (test hook)")
    if pricing:
        p.add_argument("--pricing-file")
    if window:
        g = p.add_mutually_exclusive_group()
        g.add_argument("--days")
        g.add_argument("--since")
    if until:
        p.add_argument("--until", help="exclusive end of the window (default: now)")


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-root", help="directory holding kingdom.config.json (default: auto-detect)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("report")
    add_scope(p, pricing=True, window=True, until=True)
    p.add_argument("--issue")
    p.add_argument("--top", default="15")
    p.add_argument("--strict", action="store_true", help="exit 6 when any alert is raised")
    p.add_argument("--format", choices=("json", "md"), default="json")
    p.set_defaults(fn=cmd_report)
    p = sub.add_parser("pricing-check")
    add_scope(p, pricing=True, window=True, until=False)
    p.add_argument("--max-age-days")
    p.set_defaults(fn=cmd_pricing_check)
    p = sub.add_parser("context")
    add_scope(p, pricing=False, window=False, until=False)
    p.add_argument("--session-id")
    p.add_argument("--max-age-minutes", default="30")
    p.set_defaults(fn=cmd_context)
    return ap


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    if _IMPORT_ERROR is not None:
        print(f"cannot import retro_tools, conclave_tools or validate: {_IMPORT_ERROR}", file=sys.stderr)
        return EXIT_BAD
    args = build_parser().parse_args(argv)
    try:
        cfg = load_config(args.config_root)
    except (OSError, ValueError) as e:
        return fail(f"config error: {e}", EXIT_BAD)
    return args.fn(args, cfg)


if __name__ == "__main__":
    sys.exit(main())
