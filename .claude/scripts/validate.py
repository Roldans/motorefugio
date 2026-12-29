#!/usr/bin/env python3
"""Validate Kingdom Code's instruction files (stdlib only).

Checks:
  1. kingdom.config.json matches the schema (types, unknown keys, templates, tiers).
  2. Agent/command/skill frontmatter is well formed; skills stay under the size limit.
  3. Each agent's `model:` equals the model its tier maps to in the config.
  4. Names referenced in commands/agents/CLAUDE.md/README resolve to an implemented or `planned` item;
     an item may not be both implemented and planned.
  5. Every script referenced by a hook in settings.json exists.
  5b. The git-manager.md index TABLE rows (name | file) point at existing op files, every op file has a
      row, op file paths appear only in table rows, and every lowercase `**op**` name used after
      `git-manager` (commands, skills, agents) or anywhere in an op file is an index row name;
      every `Agent(...)` tools grant names an existing agent.
  5c. Every backticked `.claude/(context|scripts|skills|agents|commands)/...` file path in commands,
      skills and agents exists (paths containing `<` or `*` are placeholders and ignored).
  5d. Conclave contract (checked only when the artifacts exist): the three advisors sit on the
      orchestrator tier with read-only tools; alias commands match their target's frontmatter and carry no
      numbered steps; every file under .claude/context/conclave/ is referenced by the conclave skill; every
      `conclave_tools.py <sub>` span names a registered subcommand; inspect allows the helper.
  5e. Captain contract (checked only when the artifacts exist): alias files exist whenever their target does;
      every file under .claude/context/captain/ is referenced by the captain skill; every `queue_tools.py <sub>`
      span names a registered subcommand; inspect allows the helper; the git-manager op index and the
      semi-unattended.md classification table cover exactly the same ops, each allowed or prohibited.
  5f. Legion contract (checked only when the artifacts exist): every file under .claude/context/legion/ is
      referenced by the legion skill; every `legion_plan.py <sub>` span names a registered subcommand; inspect
      allows the helper; git-manager.md and worktree.md carry the worktree-targeted rule anchor.
  5g. Pricing (.claude/context/pricing.json): exact key set, version 1, USD, per_million_tokens, a real as_of
      date, a non-empty source, model keys [a-z0-9][a-z0-9._-]*, entries exactly input/output/cache_write/
      cache_read as numbers >= 0 (booleans rejected), no duplicate keys.
  5h. Economy contract (checked only when the artifacts exist): every file under .claude/context/economy/ is
      referenced by the economy skill; every `economy_tools.py <sub>` span names a registered subcommand;
      inspect allows the helper.
  5i. Onboard contract (checked only when the artifacts exist): every file under .claude/context/onboard/ is
      referenced by the onboard skill; every `onboard_tools.py <sub>` span names a registered subcommand;
      inspect allows the helper, carries the confined local-config write sentence and the
      `mode: semi-unattended` refusal.
  5j. Pack contract (runs unconditionally): the config `packs` keys equal the PACKS registry; each pack's skill,
      command and helper exist; the packs skill registry table equals PACKS and carries the refusal template;
      every pack skill has a `## Pack gate`; every pack command's first numbered step carries the pack gate and
      the `mode: semi-unattended` refusal and its allowed-tools exclude Bash, Write, Edit and PowerShell; the
      tracked settings.json and inspect.md never name tts_tools.py; the dev-flow section 16 carries the shepherd
      pointer; inspect names each existing pack helper; cited `<helper> <sub>` spans are registered
      subcommands; context dirs of the pack skills have no orphan file.
  5k. Config key references: every `config_resolver.py --get <key>` span in commands, skills, agents and
      context docs names a key (or an object prefix) that resolves in the TRACKED kingdom.config.json;
      placeholders containing < or > are skipped.
  5l. Agent report trailer: every agent file holds, outside code fences, a line with the backticked text
      `## Agent report`.
  5m. Depth-gate values: every line-leading `depth-gate:` value in any .claude/**/*.md, docs/**/*.md or CLAUDE.md is one of
      available, version-gated, observed-unavailable (or the template of all three); implementer.md and
      dev-flow/SKILL.md keep the template line, and implementer.md keeps the one-value rule phrase.

Exit code 1 on any failure.
"""
import json
import math
import os
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CLAUDE = ROOT / ".claude"
AGENTS, COMMANDS, SKILLS = CLAUDE / "agents", CLAUDE / "commands", CLAUDE / "skills"
HEX6 = re.compile(r"[0-9a-fA-F]{6}")
HANDLE = re.compile(r"[A-Za-z0-9-]{1,39}")
sys.path.insert(0, str(HERE))
import config_resolver  # noqa: E402

REQUIRED = {"agents": {"name", "description", "model", "tools"}, "commands": {"description"}, "skills": {"name", "description"}}
SKIP_DIRS = {".git", "__pycache__", "node_modules"}
TEXT_SUFFIXES = {".md", ".json", ".yml", ".yaml", ".py", ".txt", ".sh"}
AGENT_SUFFIXES = ("-manager", "-writer", "-engineer", "-advisor", "implementer", "planner", "reviewer", "investigator")
NUM = (int, float)
RATE_ENTRY = {"input": NUM, "output": NUM, "cache_write": NUM, "cache_read": NUM}
CONCLAVE_ADVISORS = ("scribe", "budget-advisor", "readiness-advisor")
ADVISOR_TOOLS = {"Read", "Grep", "Glob"}
ALIASES = {"deliberate": "conclave", "queue": "captain"}
HARNESS_COMMANDS = {"loop", "compact", "schedule"}

PACK_RANGES = (("migration.max_steps", 1, 30), ("digest.default_hours", 1, 168), ("digest.stale_days", 1, 365),
               ("shepherd.max_cycles", 1, 3), ("tts.max_chars", 100, 1500))
TTS_ENGINE_VALUES = ("auto", "say", "espeak-ng", "sapi")

SCHEMA = {
    "version": int,
    "github": {"account": str},
    "release": {"label": str},
    "deploy": {"workflow": str, "default_environment": str},
    "execution_log": {"label": str},
    "repo": {"slug": str, "base_branch": str, "integration_branch": str},
    "git": {
        "identity": {"name": str, "email": str},
        "protected_branches": [str],
        "worktree_root": str,
        "branch_template": str,
        "commit_template": str,
        "commit_types": [str],
        "attribution": {"ai_tag": str, "co_author": str},
    },
    "labels": {
        "priority": {"P0": str, "P1": str, "P2": str, "P3": str},
        "types": [str],
        "conclave": str,
        "colours": {"types": str, "conclave": str, "release": str, "execution_log": str},
    },
    "models": {"orchestrator": str, "standard": str, "lightweight": str},
    "agent_tiers": {str: str},
    "legion": {"mechanism": str, "wave_size": int, "max_issues": int, "child_cap_usd": (int, float, type(None)),
               "wave_cap_usd": (int, float, type(None))},
    "budget": {"allowance_usd": (int, float, type(None)), "ceiling_pct": NUM, "rates_usd_per_mtok": {str: RATE_ENTRY}},
    "conclave": {"default_scope": str, "max_scope_days": int, "max_rounds": int, "max_objection_cycles": int,
                 "max_tasks": int},
    "retro": {"transcripts_root": str},
    "economy": {"default_days": int, "pricing_stale_days": int},
    "hygiene": {"window_tokens": int, "propose_pct": NUM, "urgent_pct": NUM},
    "queue": {"skip_labels": [str], "max_enumerate": int, "claim_ttl_hours": int},
    "captain": {"max_issues": int, "repoll_minutes": int, "max_repolls": int, "approvers": [str], "notify_handle": str},
    "limits": {"skill_max_kb": int},
    "language": str,
    "migration": {"max_steps": int},
    "digest": {"default_hours": int, "stale_days": int},
    "shepherd": {"max_cycles": int},
    "tts": {"engine": str, "max_chars": int},
    "packs": {"repo_recon": bool, "multi_repo_migration": bool, "daily_digest": bool, "tts": bool,
              "agents_shepherd": bool},
    "planned": {"agents": [str], "commands": [str], "skills": [str]},
}

errors: list = []


def set_root(root: Path) -> None:
    """Point every check at another tree (tests run on temp copies only)."""
    global ROOT, CLAUDE, AGENTS, COMMANDS, SKILLS, HERE
    ROOT = Path(root)
    CLAUDE = ROOT / ".claude"
    AGENTS, COMMANDS, SKILLS = CLAUDE / "agents", CLAUDE / "commands", CLAUDE / "skills"
    HERE = CLAUDE / "scripts"


def rel(p: Path) -> str:
    return str(p.relative_to(ROOT))


def check_schema(schema, value, path: str) -> None:
    if isinstance(schema, dict):
        if not isinstance(value, dict):
            errors.append(f"config {path or '<root>'}: expected object")
            return
        if list(schema.keys()) == [str]:
            for k, v in value.items():
                check_schema(schema[str], v, f"{path}.{k}")
            return
        for k, sub in schema.items():
            if k not in value:
                errors.append(f"config {path + '.' if path else ''}{k}: missing")
            else:
                check_schema(sub, value[k], f"{path}.{k}" if path else k)
        for k in value.keys() - schema.keys():
            errors.append(f"config {path + '.' if path else ''}{k}: unknown key")
    elif isinstance(schema, list):
        if not isinstance(value, list) or not all(isinstance(x, schema[0]) for x in value):
            errors.append(f"config {path}: expected list of {schema[0].__name__}")
    elif schema is bool:
        if not isinstance(value, bool):
            errors.append(f"config {path}: expected bool, got {type(value).__name__}")
    else:
        types = schema if isinstance(schema, tuple) else (schema,)
        if isinstance(value, bool) or not isinstance(value, types):
            errors.append(f"config {path}: expected {'/'.join(t.__name__ for t in types)}, got {type(value).__name__}")


CLOSING_REF = re.compile(
    r"(?:\{type\}|\{summary\}|\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\b)"
    r"(?:[^\w#]*\bissue\b)?[^\w#]*(?:[\w.-]+/[\w.-]+)?#\{issue\}", re.I)


def check_git_templates(git, prefix: str = "config") -> None:
    if not isinstance(git, dict):
        errors.append(f"{prefix} git: expected object")
        return
    for key in ("branch_template", "commit_template"):
        tpl = git.get(key)
        if not isinstance(tpl, str):
            errors.append(f"{prefix} git.{key}: expected str")
            continue
        for ph in ("{type}", "{issue}"):
            if ph not in tpl:
                errors.append(f"{prefix} git.{key}: missing placeholder {ph}")
        if key == "commit_template" and CLOSING_REF.search(tpl):
            errors.append(f"{prefix} git.commit_template: '#{{issue}}' must not directly follow a closing keyword, {{type}} or {{summary}} (GitHub may close the issue)")


def check_config(cfg: dict) -> None:
    check_schema(SCHEMA, cfg, "")
    if errors:
        return
    check_git_templates(cfg["git"])
    if cfg["legion"]["mechanism"] not in ("agent", "headless"):
        errors.append("config legion.mechanism: must be 'agent' or 'headless'")
    leg = cfg["legion"]
    if not 1 <= leg["wave_size"] <= 5:
        errors.append("config legion.wave_size: must be between 1 and 5")
    if not 1 <= leg["max_issues"] <= 12:
        errors.append("config legion.max_issues: must be between 1 and 12")
    for key in ("child_cap_usd", "wave_cap_usd"):
        if leg[key] is not None and leg[key] <= 0:
            errors.append(f"config legion.{key}: must be null or greater than 0")
    if not 0 < cfg["budget"]["ceiling_pct"] <= 100:
        errors.append("config budget.ceiling_pct: must be in (0, 100]")
    allowance = cfg["budget"]["allowance_usd"]
    if allowance is not None and allowance <= 0:
        errors.append("config budget.allowance_usd: must be null or greater than 0")
    for model, entry in cfg["budget"]["rates_usd_per_mtok"].items():
        for field, rate in entry.items():
            if rate < 0:
                errors.append(f"config budget.rates_usd_per_mtok.{model}.{field}: must be >= 0")
    con = cfg["conclave"]
    if not re.fullmatch(r"[1-9]\d*[dwm]", con["default_scope"]):
        errors.append("config conclave.default_scope: must look like <N>d, <N>w or <N>m")
    if con["max_scope_days"] < 1 or con["max_rounds"] < 1:
        errors.append("config conclave: max_scope_days and max_rounds must be >= 1")
    if con["max_objection_cycles"] < 0:
        errors.append("config conclave.max_objection_cycles: must be >= 0")
    if not 1 <= con["max_tasks"] <= 50:
        errors.append("config conclave.max_tasks: must be between 1 and 50")
    eco, hyg = cfg["economy"], cfg["hygiene"]
    if not 1 <= eco["default_days"] <= 90:
        errors.append("config economy.default_days: must be between 1 and 90")
    if not 1 <= eco["pricing_stale_days"] <= 730:
        errors.append("config economy.pricing_stale_days: must be between 1 and 730")
    if not 10000 <= hyg["window_tokens"] <= 2000000:
        errors.append("config hygiene.window_tokens: must be between 10000 and 2000000")
    if not 0 < hyg["propose_pct"] < hyg["urgent_pct"]:
        errors.append("config hygiene.propose_pct: must be greater than 0 and less than hygiene.urgent_pct")
    if not hyg["propose_pct"] < hyg["urgent_pct"] <= 100:
        errors.append("config hygiene.urgent_pct: must be greater than hygiene.propose_pct and at most 100")
    que, cap = cfg["queue"], cfg["captain"]
    if not 1 <= que["max_enumerate"] <= 200:
        errors.append("config queue.max_enumerate: must be between 1 and 200")
    if que["claim_ttl_hours"] < 1:
        errors.append("config queue.claim_ttl_hours: must be >= 1")
    if not 1 <= cap["max_issues"] <= 25:
        errors.append("config captain.max_issues: must be between 1 and 25")
    if not 1 <= cap["repoll_minutes"] <= 60:
        errors.append("config captain.repoll_minutes: must be between 1 and 60")
    if not 0 <= cap["max_repolls"] <= 24:
        errors.append("config captain.max_repolls: must be between 0 and 24")
    for handle in cap["approvers"]:
        if not HANDLE.fullmatch(handle):
            errors.append("config captain.approvers: each entry must be a GitHub login ([A-Za-z0-9-], 1-39 chars)")
            break
    if cap["notify_handle"] and not HANDLE.fullmatch(cap["notify_handle"]):
        errors.append("config captain.notify_handle: must be empty or a GitHub login ([A-Za-z0-9-], 1-39 chars)")
    for key, lo, hi in PACK_RANGES:
        section, name = key.split(".")
        if not lo <= cfg[section][name] <= hi:
            errors.append(f"config {key}: must be between {lo} and {hi}")
    if cfg["tts"]["engine"] not in TTS_ENGINE_VALUES:
        errors.append(f"config tts.engine: must be one of {', '.join(TTS_ENGINE_VALUES)}")
    colours = {**cfg["labels"]["priority"], **{f"colours.{k}": v for k, v in cfg["labels"]["colours"].items()}}
    for name, hexval in colours.items():
        if not HEX6.fullmatch(hexval):
            errors.append(f"config labels.{name}: '{hexval}' is not a 6-digit hex colour")
    for agent, tier in cfg["agent_tiers"].items():
        if tier not in cfg["models"]:
            errors.append(f"config agent_tiers.{agent}: unknown tier '{tier}'")


BLOCK_SCALARS = {">", ">-", ">+", "|", "|-", "|+"}


def parse_frontmatter(block: str) -> dict:
    """Minimal YAML subset: scalars, folded/block scalars (>-, |), `- item` lists and [a, b] lists."""
    lines = block.splitlines()
    keys, i = {}, 0
    while i < len(lines):
        km = re.match(r"^([A-Za-z][\w-]*):\s*(.*)$", lines[i])
        i += 1
        if not km:
            continue
        key, val = km.group(1), km.group(2).strip()
        if val in BLOCK_SCALARS:
            body = []
            while i < len(lines) and (lines[i][:1] in (" ", "\t") or not lines[i].strip()):
                body.append(lines[i].strip())
                i += 1
            val = ("\n" if val[0] == "|" else " ").join(x for x in body if x).strip()
        elif val == "":
            items = []
            while i < len(lines) and re.match(r"^\s*-\s+", lines[i]):
                items.append(re.sub(r"^\s*-\s+", "", lines[i]).strip())
                i += 1
            val = ", ".join(items)
        elif val.startswith("[") and val.endswith("]"):
            val = val[1:-1].strip()
        keys[key] = val
    return keys


def frontmatter(path: Path):
    text = path.read_text(encoding="utf-8")
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    return parse_frontmatter(m.group(1)) if m else None


def check_frontmatter(directory: Path, kind: str, cfg: dict) -> set:
    names = set()
    if not directory.is_dir():
        return names
    files = sorted(directory.glob("*.md")) if kind != "skills" else sorted(directory.glob("*/SKILL.md"))
    for f in files:
        fm = frontmatter(f)
        stem = f.stem if kind != "skills" else f.parent.name
        names.add(stem)
        if fm is None:
            errors.append(f"{rel(f)}: missing or malformed frontmatter")
            continue
        missing = REQUIRED[kind] - fm.keys()
        if missing:
            errors.append(f"{rel(f)}: missing keys {sorted(missing)}")
        for key in sorted((REQUIRED[kind] & fm.keys()) - {"model"}):
            if not fm[key].strip():
                errors.append(f"{rel(f)}: empty '{key}'")
        if kind in ("agents", "skills") and fm.get("name") != stem:
            errors.append(f"{rel(f)}: name '{fm.get('name')}' != '{stem}'")
        if kind == "skills" and f.stat().st_size > cfg["limits"]["skill_max_kb"] * 1024:
            errors.append(f"{rel(f)}: exceeds skill size limit ({cfg['limits']['skill_max_kb']} KB); split it")
        if kind == "agents":
            tier = cfg["agent_tiers"].get(stem)
            if tier is None:
                errors.append(f"{rel(f)}: no entry in config agent_tiers")
            elif fm.get("model") != cfg["models"].get(tier):
                errors.append(f"{rel(f)}: model '{fm.get('model')}' != tier '{tier}' -> '{cfg['models'].get(tier)}'")
    return names


def check_planned(cfg: dict, agents: set, commands: set, skills: set) -> None:
    for kind, implemented in (("agents", agents), ("commands", commands), ("skills", skills)):
        for name in cfg["planned"][kind]:
            if name in implemented:
                errors.append(f"config planned.{kind}: '{name}' is implemented; remove it from planned")
    for agent in cfg["agent_tiers"]:
        if agent not in agents:
            errors.append(f"config agent_tiers.{agent}: no matching agent file")


def check_references(cfg: dict, agents: set, commands: set) -> None:
    known_agents = agents | set(cfg["planned"]["agents"])
    known_cmds = commands | set(cfg["planned"]["commands"])
    sources = list(COMMANDS.glob("*.md")) + list(AGENTS.glob("*.md")) + [ROOT / "CLAUDE.md", ROOT / "README.md"]
    for f in sources:
        if not f.exists():
            continue
        text = f.read_text(encoding="utf-8")
        for ref in set(re.findall(r"`([a-z][a-z-]+)`", text)):
            if ref.endswith(AGENT_SUFFIXES) and ref not in known_agents:
                errors.append(f"{rel(f)}: references unknown agent `{ref}`")
        for ref in set(re.findall(r"`/([a-z][a-z-]*)(?:\s[^`]*)?`", text)):
            if ref not in known_cmds and ref not in HARNESS_COMMANDS:
                errors.append(f"{rel(f)}: references unknown command /{ref}")


def check_hooks() -> None:
    settings = CLAUDE / "settings.json"
    if not settings.exists():
        return
    try:
        data = json.loads(settings.read_text(encoding="utf-8"))
    except ValueError as e:
        errors.append(f"{rel(settings)}: invalid JSON ({e})")
        return
    for event, groups in (data.get("hooks") or {}).items():
        for group in groups:
            for hook in group.get("hooks", []):
                for script in re.findall(r"\.claude/scripts/([\w.-]+)", hook.get("command", "")):
                    if not (HERE / script).is_file():
                        errors.append(f"{rel(settings)}: hook {event} references missing script {script}")


OPS_DIR_REL = ".claude/context/git-manager-ops"
OPS_PATH = re.compile(re.escape(OPS_DIR_REL) + r"/([\w.-]+\.md)")
BOLD_OP = re.compile(r"\*\*([a-z][a-z-]*)\*\*")


def parse_ops_index(agent_file: Path):
    """Return ([(name, file)], errors) from the index TABLE rows only (`| name ... | `path` |`)."""
    rows, out = [], []
    for line in agent_file.read_text(encoding="utf-8").splitlines():
        if not line.lstrip().startswith("|"):
            if OPS_PATH.search(line):
                out.append(f"{agent_file.name}: op file path mentioned outside the index table: {line.strip()[:60]}")
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 2 or set(cells[0]) <= set("-: ") or cells[0].lower() == "operation":
            continue
        nm = re.match(r"[a-z][a-z-]*", cells[0])
        pm = re.fullmatch("`" + re.escape(OPS_DIR_REL) + r"/([\w.-]+\.md)`", cells[1])
        if not nm or not pm:
            out.append(f"{agent_file.name}: malformed index row: {line.strip()[:60]}")
            continue
        rows.append((nm.group(0), pm.group(1)))
    return rows, out


def ops_index_errors(agent_file: Path, ops_dir: Path, root: Path) -> list:
    """Each index row names an existing op file, names and files are unique, every op file has a row."""
    if not agent_file.is_file():
        return []
    rows, out = parse_ops_index(agent_file)
    seen_names, seen_files = set(), set()
    for name, file in rows:
        if not (ops_dir / file).is_file():
            out.append(f"{agent_file.name}: index row '{name}' references missing op file {OPS_DIR_REL}/{file}")
        if name in seen_names:
            out.append(f"{agent_file.name}: duplicate index row name '{name}'")
        if file in seen_files:
            out.append(f"{agent_file.name}: op file {file} appears in more than one index row")
        seen_names.add(name)
        seen_files.add(file)
    present = {f.name for f in ops_dir.glob("*.md")} if ops_dir.is_dir() else set()
    for name in sorted(present - seen_files):
        out.append(f"{OPS_DIR_REL}/{name}: op file is not in the git-manager index table")
    return out


def op_name_errors(root: Path) -> list:
    """Every lowercase `**op**` used after `git-manager` (or anywhere in an op file) is an index row name."""
    agent_file = root / ".claude" / "agents" / "git-manager.md"
    if not agent_file.is_file():
        return []
    names = {n for n, _ in parse_ops_index(agent_file)[0]}
    out = []

    def scan(f: Path, spans) -> None:
        for chunk in spans:
            for ref in BOLD_OP.findall(chunk):
                if ref not in names:
                    out.append(f"{f.relative_to(root).as_posix()}: unknown git-manager operation **{ref}**")

    claude = root / ".claude"
    for f in [*sorted((claude / "commands").glob("*.md")), *sorted((claude / "skills").glob("*/SKILL.md")),
              *sorted((claude / "agents").glob("*.md"))]:
        if f == agent_file:
            continue
        text = f.read_text(encoding="utf-8")
        spans = []
        for m in re.finditer(r"git-manager", text):
            seg = text[m.end(): m.end() + 200]
            cut = re.search(r"\.\s|;|\n\s*\n", seg)
            spans.append(seg[: cut.start()] if cut else seg)
        scan(f, spans)
    for f in [agent_file, *sorted((root / OPS_DIR_REL).glob("*.md"))]:
        scan(f, [f.read_text(encoding="utf-8")])
    return out


def agent_grant_errors(agents_dir: Path) -> list:
    """Every Agent(a, b) grant in an agent's tools line names an existing agent."""
    known = {f.stem for f in agents_dir.glob("*.md")}
    out = []
    for f in sorted(agents_dir.glob("*.md")):
        fm = frontmatter(f) or {}
        for grant in re.findall(r"Agent\(([^)]*)\)", fm.get("tools", "")):
            for name in (n.strip() for n in grant.split(",") if n.strip()):
                if name not in known:
                    out.append(f"{f.name}: tools grant Agent({name}) names no existing agent")
    return out


READONLY_AGENTS = ("reviewer", "investigator")  # agents the validator checks for no write tools and a contract section (prose, not a sandbox)
WRITE_TOOLS = ("Edit", "Write", "NotebookEdit", "MultiEdit")
READONLY_PHRASES = ("Suggested checks", "uncertain", "not mechanically restricted")


def _outside_fences(text: str) -> str:
    """Blank fence lines and the content between them, keeping the line structure."""
    out, inside = [], False
    for line in text.splitlines():
        if re.match(r"^\s*(```|~~~)", line):
            inside = not inside
            out.append("")
        else:
            out.append("" if inside else line)
    return "\n".join(out)


def _strip_parens(s: str):
    """Drop every parenthesised span, nesting included; None when the parentheses are unbalanced."""
    depth, out = 0, []
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            if depth == 0:
                return None
            depth -= 1
        elif depth == 0:
            out.append(ch)
    return None if depth else "".join(out)


READONLY_GUARD = "readonly_guard.py"


READONLY_GUARD_COMMANDS = {
    "reviewer": 'python "$CLAUDE_PROJECT_DIR/.claude/scripts/readonly_guard.py"',
    "investigator": 'python "$CLAUDE_PROJECT_DIR/.claude/scripts/readonly_guard.py" --no-python',
}


def _guard_command_ok(line: str, expected: str) -> bool:
    m = re.match(r"^\s*(?:-\s+)?command:\s*(.*?)\s*$", line)
    return bool(m) and m.group(1) == expected


def _guard_hook_declared(header: str, expected: str) -> bool:
    """Line-based parse: under `hooks:` > `PreToolUse:` (the scan stops at a sibling key), one list item with `matcher: Bash` must hold a
    `type: command` line and a non-comment `command:` whose value equals `expected` exactly (the agent's pinned command). Comments are
    ignored."""
    lines = [ln.rstrip() for ln in header.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    try:
        h = next(i for i, ln in enumerate(lines) if re.match(r"^hooks:\s*$", ln))
    except StopIteration:
        return False
    block = []
    for ln in lines[h + 1:]:
        if not ln[0].isspace():
            break
        block.append(ln)
    pre = next((i for i, ln in enumerate(block) if re.match(r"^\s+PreToolUse:\s*$", ln)), None)
    if pre is None:
        return False
    pre_indent = len(block[pre]) - len(block[pre].lstrip())
    items, cur = [], None
    for ln in block[pre + 1:]:
        if len(ln) - len(ln.lstrip()) <= pre_indent:
            break
        if re.match(r"^\s+-\s+matcher:", ln):
            cur = [ln]
            items.append(cur)
        elif cur is not None:
            cur.append(ln)
    for item in items:
        if (re.match(r"^\s+-\s+matcher:\s*['\"]?Bash['\"]?\s*$", item[0])
                and any(re.match(r"^\s+(?:-\s+)?type:\s*['\"]?command['\"]?\s*$", ln) for ln in item[1:])
                and any(_guard_command_ok(ln, expected) for ln in item[1:])):
            return True
    return False


def readonly_hook_errors(f: Path, name: str, scripts_dir: Path) -> list:
    """The agent's raw frontmatter must declare a PreToolUse hook on Bash that runs readonly_guard.py, and the
    script must exist. The nested `hooks:` block is read as raw text (the frontmatter parser is flat)."""
    out = []
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", f.read_text(encoding="utf-8"), re.S)
    header = m.group(1) if m else ""
    expected = READONLY_GUARD_COMMANDS[name]
    if not _guard_hook_declared(header, expected):
        out.append(f"{f.name}: read-only agent {name} lacks a frontmatter hooks entry (PreToolUse, matcher Bash) running {READONLY_GUARD} "
                   f"with exactly `command: {expected}`")
    if not (scripts_dir / READONLY_GUARD).is_file():
        out.append(f"{f.name}: read-only agent {name} hook script .claude/scripts/{READONLY_GUARD} is missing")
    return out


def readonly_agent_errors(agents_dir: Path) -> list:
    """Read-only agents: no write, Agent/Task or wildcard tool, an explicit tools list, and a Read-only contract
    section holding the required phrases. Any text check is heuristic (negation can still contain a phrase)."""
    out = []
    for name in READONLY_AGENTS:
        f = agents_dir / f"{name}.md"
        if not f.is_file():
            out.append(f"{name}.md: read-only agent {name} has no agent file (renamed? update READONLY_AGENTS)")
            continue
        raw = (frontmatter(f) or {}).get("tools", "")
        raw = ", ".join(str(x) for x in raw) if isinstance(raw, (list, tuple)) else str(raw)
        stripped = _strip_parens(raw)
        if stripped is None:
            out.append(f"{f.name}: read-only agent {name} has unbalanced parentheses in tools")
            continue
        tools = {t.strip().strip("'\"").lower() for t in stripped.split(",") if t.strip()}
        if not tools:
            out.append(f"{f.name}: read-only agent {name} must declare an explicit tools list")
        for tool in WRITE_TOOLS:
            if tool.lower() in tools:
                out.append(f"{f.name}: read-only agent {name} must not hold the {tool} tool")
        if tools & {"agent", "task"}:
            out.append(f"{f.name}: read-only agent {name} must not grant sub-agents (Agent or Task)")
        if "*" in tools:
            out.append(f"{f.name}: read-only agent {name} must not use a wildcard tools grant")
        out.extend(readonly_hook_errors(f, name, agents_dir.parent / "scripts"))
        text = _outside_fences(f.read_text(encoding="utf-8"))
        head = re.search(r"^## Read-only contract\s*$", text, re.M)
        if not head:
            out.append(f"{f.name}: read-only agent {name} lacks the '## Read-only contract' section")
            continue
        nxt = re.search(r"^## ", text[head.end():], re.M)
        section = text[head.end():head.end() + nxt.start()] if nxt else text[head.end():]
        section = " ".join(section.split())
        for phrase in READONLY_PHRASES:
            if phrase not in section:
                out.append(f"{f.name}: read-only agent {name} Read-only contract section lacks the phrase '{phrase}'")
    return out


def trailer_contract_errors(agents_dir: Path) -> list:
    """Every agent file must carry the exact backticked `## Agent report` instruction outside code fences."""
    out = []
    for f in sorted(agents_dir.glob("*.md")):
        if "`## Agent report`" not in _outside_fences(f.read_text(encoding="utf-8")):
            out.append(f"{f.name}: lacks the `## Agent report` trailer instruction")
    return out


DEPTH_GATE_VALUES = ("available", "version-gated", "observed-unavailable")
DEPTH_GATE_LINE = "depth-gate: " + " | ".join(DEPTH_GATE_VALUES)
DEPTH_GATE_RULE = "exactly one of `available`, `version-gated`, `observed-unavailable`"
DEPTH_GATE_RE = re.compile(r"^[ \t]*(?:[-*>][ \t]+)?depth-gate[ \t]*:([^\n]*)$", re.I | re.M)


def manifest_value_errors(text: str) -> list:
    """Every line that starts with the key `depth-gate:` (any case, optional list or quote marker, indent
    allowed; mid-line prose is not parsed) has a value, up to end of line or the first backtick, that is one
    of the three states or the three joined by ` | ` (the template). Values are case-sensitive; an empty
    value is invalid and a repeated value is an error."""
    out = []
    for m in DEPTH_GATE_RE.finditer(text):
        raw = m.group(1).split("`")[0].strip()
        seen = set()
        for part in (p.strip() for p in raw.split("|")):
            if part not in DEPTH_GATE_VALUES:
                out.append(f"invalid depth-gate value '{part}' (allowed: {', '.join(DEPTH_GATE_VALUES)})")
            elif part in seen:
                out.append(f"duplicate depth-gate value '{part}'")
            seen.add(part)
    return out


def depth_gate_contract_errors(root: Path) -> list:
    """Instruction files must hold only valid depth-gate values; the template line and the one-value rule
    must stay in implementer.md and dev-flow/SKILL.md."""
    claude = root / ".claude"
    files = sorted(claude.rglob("*.md"))
    if (root / "docs").is_dir():
        files += sorted((root / "docs").rglob("*.md"))
    if (root / "CLAUDE.md").is_file():
        files.append(root / "CLAUDE.md")
    out = []
    for f in files:
        rel_path = f.relative_to(root).as_posix()
        for e in manifest_value_errors(f.read_text(encoding="utf-8")):
            out.append(f"{rel_path}: {e}")
    required = {"agents/implementer.md": True, "skills/dev-flow/SKILL.md": False}
    for rel_name, needs_rule in required.items():
        f = claude / rel_name
        if not f.is_file():
            out.append(f".claude/{rel_name}: missing (depth-gate contract)")
            continue
        text = f.read_text(encoding="utf-8")
        if DEPTH_GATE_LINE not in text.splitlines():
            out.append(f".claude/{rel_name}: lacks the line '{DEPTH_GATE_LINE}'")
        if needs_rule and DEPTH_GATE_RULE not in " ".join(text.split()):
            out.append(f".claude/{rel_name}: lacks the depth-gate rule phrase '{DEPTH_GATE_RULE}'")
    return out


def check_ops_and_grants() -> None:
    errors.extend(ops_index_errors(AGENTS / "git-manager.md", ROOT / OPS_DIR_REL, ROOT))
    errors.extend(op_name_errors(ROOT))
    errors.extend(agent_grant_errors(AGENTS))
    errors.extend(readonly_agent_errors(AGENTS))
    errors.extend(trailer_contract_errors(AGENTS))


SPAN = re.compile(r"`([^`\n]+)`")
PATH_REF = re.compile(
    r"(?:^|\s)(\.claude/(?:context|scripts|skills|agents|commands)/[\w./<>*-]+\.(?:md|py|json|txt|yml|sh|jsonl))(?=$|[\s,;:)])")


def path_ref_errors(root: Path) -> list:
    """Backticked .claude/... file paths (alone or inside a longer span such as a python command) in commands,
    skills, agents and context docs must exist (placeholders skipped)."""
    claude = root / ".claude"
    files = [*sorted((claude / "commands").glob("*.md")), *sorted((claude / "skills").glob("*/SKILL.md")),
             *sorted((claude / "agents").glob("*.md")), *sorted((claude / "context").rglob("*.md"))]
    out = []
    for f in files:
        refs = set()
        for span in SPAN.findall(f.read_text(encoding="utf-8")):
            refs.update(PATH_REF.findall(span))
        for ref in sorted(refs):
            if "<" in ref or ">" in ref or "*" in ref:
                continue
            if not (root / ref).is_file():
                out.append(f"{f.relative_to(root).as_posix()}: references missing path {ref}")
    return out


HELPER_SUB = re.compile(r"conclave_tools\.py\s+([a-z][a-z-]*)")
ADD_PARSER = re.compile(r"""add_parser\(\s*["']([a-z][a-z-]*)["']""")
CONTEXT_FILE_REF = re.compile(r"\.claude/context/conclave/[\w.-]+\.md")


def conclave_contract_errors(root: Path) -> list:
    """Conclave cross-file contracts; every check is skipped while its artifacts do not exist yet."""
    out = []
    claude = root / ".claude"
    try:
        tiers = config_resolver.load(root, local=False).get("agent_tiers", {})
    except (OSError, ValueError):
        tiers = {}
    # advisors: orchestrator tier, read-only tools
    for name in CONCLAVE_ADVISORS:
        f = claude / "agents" / f"{name}.md"
        if not f.is_file():
            continue
        if tiers.get(name) != "orchestrator":
            out.append(f"{rel_to(f, root)}: Conclave advisor must be on the orchestrator tier in agent_tiers")
        tools = {t.strip() for t in (frontmatter(f) or {}).get("tools", "").split(",") if t.strip()}
        extra = sorted(tools - ADVISOR_TOOLS)
        if extra:
            out.append(f"{rel_to(f, root)}: Conclave advisor tools must be a subset of Read, Grep, Glob; found {', '.join(extra)}")
    # aliases: same frontmatter as the target, no numbered steps, points at the target file
    for alias, target in ALIASES.items():
        af = claude / "commands" / f"{alias}.md"
        if not af.is_file():
            continue
        tf = claude / "commands" / f"{target}.md"
        if not tf.is_file():
            out.append(f"{rel_to(af, root)}: alias target command {target}.md does not exist")
            continue
        afm, tfm = frontmatter(af) or {}, frontmatter(tf) or {}
        for key in ("allowed-tools", "argument-hint"):
            if afm.get(key) != tfm.get(key):
                out.append(f"{rel_to(af, root)}: alias {key} differs from /{target}")
        text = af.read_text(encoding="utf-8")
        if f".claude/commands/{target}.md" not in text:
            out.append(f"{rel_to(af, root)}: alias body must reference .claude/commands/{target}.md")
        if re.search(r"(?m)^\d+\.", text):
            out.append(f"{rel_to(af, root)}: alias must not carry numbered steps of its own")
    # orphans: every conclave context file is referenced by the skill
    skill = claude / "skills" / "conclave" / "SKILL.md"
    ctx = claude / "context" / "conclave"
    if skill.is_file() and ctx.is_dir():
        refs = {m for span in SPAN.findall(skill.read_text(encoding="utf-8")) for m in CONTEXT_FILE_REF.findall(span)}
        for f in sorted(ctx.glob("*.md")):
            if f".claude/context/conclave/{f.name}" not in refs:
                out.append(f".claude/context/conclave/{f.name}: not referenced by the conclave skill")
    # helper subcommand references
    helper = claude / "scripts" / "conclave_tools.py"
    registered = set(ADD_PARSER.findall(helper.read_text(encoding="utf-8"))) if helper.is_file() else None
    sources = [*sorted((claude / "commands").glob("*.md")), *sorted((claude / "skills").glob("*/SKILL.md")),
               *sorted((claude / "agents").glob("*.md")), *sorted((claude / "context").rglob("*.md"))]
    for f in sources:
        for span in SPAN.findall(f.read_text(encoding="utf-8")):
            for sub in HELPER_SUB.findall(span):
                if registered is None:
                    out.append(f"{rel_to(f, root)}: cites conclave_tools.py {sub} but the helper does not exist")
                elif sub not in registered:
                    out.append(f"{rel_to(f, root)}: cites unknown conclave_tools.py subcommand '{sub}'")
    # inspect allow-list
    inspect = claude / "context" / "git-manager-ops" / "inspect.md"
    if skill.is_file() and inspect.is_file() and "conclave_tools.py" not in inspect.read_text(encoding="utf-8"):
        out.append(".claude/context/git-manager-ops/inspect.md: Allowed block must name conclave_tools.py")
    return out


def rel_to(p: Path, root: Path) -> str:
    return p.relative_to(root).as_posix()


def alias_presence_errors(root: Path) -> list:
    """Every alias whose target command exists must itself exist (the alias loop above skips a missing file)."""
    cmds = root / ".claude" / "commands"
    out = []
    for alias, target in ALIASES.items():
        if (cmds / f"{target}.md").is_file() and not (cmds / f"{alias}.md").is_file():
            out.append(f".claude/commands/{alias}.md: alias of /{target} is missing")
    return out


QUEUE_SUB = re.compile(r"queue_tools\.py\s+([a-z][a-z-]*)")
CAPTAIN_CTX_REF = re.compile(r"\.claude/context/captain/[\w.-]+\.md")
CLASSIFICATIONS = ("allowed", "prohibited")
SEMI_REL = ".claude/context/captain/semi-unattended.md"


def classification_rows(text: str) -> list:
    """[(op, class)] from the `Operation classification` table: first cell a backticked op, second the class."""
    rows, in_table = [], False
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            in_table = False
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0].lower() == "operation":
            in_table = True
            continue
        if not in_table or len(cells) < 2 or set(cells[0]) <= set("-: "):
            continue
        m = re.fullmatch(r"`([a-z][a-z-]*)`", cells[0])
        if m:
            rows.append((m.group(1), cells[1].strip("`").strip().lower()))
    return rows


def captain_contract_errors(root: Path) -> list:
    """Captain cross-file contracts; every check is skipped while its artifacts do not exist yet."""
    out = []
    claude = root / ".claude"
    skill = claude / "skills" / "captain" / "SKILL.md"
    ctx = claude / "context" / "captain"
    if skill.is_file() and ctx.is_dir():
        refs = {m for span in SPAN.findall(skill.read_text(encoding="utf-8")) for m in CAPTAIN_CTX_REF.findall(span)}
        for f in sorted(ctx.glob("*.md")):
            if f".claude/context/captain/{f.name}" not in refs:
                out.append(f".claude/context/captain/{f.name}: not referenced by the captain skill")
    helper = claude / "scripts" / "queue_tools.py"
    registered = set(ADD_PARSER.findall(helper.read_text(encoding="utf-8"))) if helper.is_file() else None
    sources = [*sorted((claude / "commands").glob("*.md")), *sorted((claude / "skills").glob("*/SKILL.md")),
               *sorted((claude / "agents").glob("*.md")), *sorted((claude / "context").rglob("*.md"))]
    for f in sources:
        for span in SPAN.findall(f.read_text(encoding="utf-8")):
            for sub in QUEUE_SUB.findall(span):
                if registered is None:
                    out.append(f"{rel_to(f, root)}: cites queue_tools.py {sub} but the helper does not exist")
                elif sub not in registered:
                    out.append(f"{rel_to(f, root)}: cites unknown queue_tools.py subcommand '{sub}'")
    inspect = claude / "context" / "git-manager-ops" / "inspect.md"
    if skill.is_file() and inspect.is_file() and "queue_tools.py" not in inspect.read_text(encoding="utf-8"):
        out.append(".claude/context/git-manager-ops/inspect.md: Allowed block must name queue_tools.py")
    semi, agent_file = root / SEMI_REL, claude / "agents" / "git-manager.md"
    if semi.is_file() and agent_file.is_file():
        index = [n for n, _ in parse_ops_index(agent_file)[0]]
        rows = classification_rows(semi.read_text(encoding="utf-8"))
        seen = {}
        for op, cls in rows:
            seen[op] = seen.get(op, 0) + 1
            if cls not in CLASSIFICATIONS:
                out.append(f"{SEMI_REL}: op '{op}' must be classified allowed or prohibited, found '{cls[:20]}'")
        for op, n in sorted(seen.items()):
            if n > 1:
                out.append(f"{SEMI_REL}: op '{op}' is classified twice")
            if op not in index:
                out.append(f"{SEMI_REL}: classified op '{op}' is not in the git-manager index")
        for op in index:
            if op not in seen:
                out.append(f"{SEMI_REL}: op '{op}' is not classified")
    return out


LEGION_SUB = re.compile(r"legion_plan\.py\s+([a-z][a-z-]*)")
LEGION_CTX_REF = re.compile(r"\.claude/context/legion/[\w.-]+\.md")
WORKTREE_RULE_ANCHOR = "worktree: <path>"


def legion_contract_errors(root: Path) -> list:
    """Legion cross-file contracts; every check is skipped while its artifacts do not exist yet."""
    out = []
    claude = root / ".claude"
    skill = claude / "skills" / "legion" / "SKILL.md"
    ctx = claude / "context" / "legion"
    if skill.is_file() and ctx.is_dir():
        refs = {m for span in SPAN.findall(skill.read_text(encoding="utf-8")) for m in LEGION_CTX_REF.findall(span)}
        for f in sorted(ctx.glob("*.md")):
            if f".claude/context/legion/{f.name}" not in refs:
                out.append(f".claude/context/legion/{f.name}: not referenced by the legion skill")
    helper = claude / "scripts" / "legion_plan.py"
    registered = set(ADD_PARSER.findall(helper.read_text(encoding="utf-8"))) if helper.is_file() else None
    sources = [*sorted((claude / "commands").glob("*.md")), *sorted((claude / "skills").glob("*/SKILL.md")),
               *sorted((claude / "agents").glob("*.md")), *sorted((claude / "context").rglob("*.md"))]
    for f in sources:
        for span in SPAN.findall(f.read_text(encoding="utf-8")):
            for sub in LEGION_SUB.findall(span):
                if registered is None:
                    out.append(f"{rel_to(f, root)}: cites legion_plan.py {sub} but the helper does not exist")
                elif sub not in registered:
                    out.append(f"{rel_to(f, root)}: cites unknown legion_plan.py subcommand '{sub}'")
    inspect = claude / "context" / "git-manager-ops" / "inspect.md"
    if skill.is_file() and inspect.is_file() and "legion_plan.py" not in inspect.read_text(encoding="utf-8"):
        out.append(".claude/context/git-manager-ops/inspect.md: Allowed block must name legion_plan.py")
    if skill.is_file():
        ops = claude / "context" / "git-manager-ops"
        for f in (claude / "agents" / "git-manager.md", ops / "worktree.md", ops / "commit.md", ops / "push.md",
                  ops / "pr.md"):
            if f.is_file() and WORKTREE_RULE_ANCHOR not in f.read_text(encoding="utf-8"):
                out.append(f"{rel_to(f, root)}: must carry the worktree-targeted rule ({WORKTREE_RULE_ANCHOR})")
    return out


PRICING_REL = ".claude/context/pricing.json"
PRICING_TOP = {"version", "currency", "unit", "as_of", "source", "models"}
PRICING_KEY = re.compile(r"[a-z0-9][a-z0-9._-]*")


def _no_duplicate_keys(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError(f"duplicate key '{k}'")
        out[k] = v
    return out


def pricing_errors(root: Path) -> list:
    """The tracked pricing file is well formed (an independent implementation of conclave_tools.load_pricing)."""
    f = root / PRICING_REL
    if not f.is_file():
        return [f"{PRICING_REL}: missing"]
    try:
        data = json.loads(f.read_text(encoding="utf-8-sig"), object_pairs_hook=_no_duplicate_keys)
    except ValueError as e:
        return [f"{PRICING_REL}: invalid JSON or {e}"]
    out = []
    if not isinstance(data, dict) or set(data) != PRICING_TOP:
        return [f"{PRICING_REL}: top-level keys must be exactly {', '.join(sorted(PRICING_TOP))}"]
    if isinstance(data["version"], bool) or data["version"] != 1:
        out.append(f"{PRICING_REL}: version must be 1")
    if data["currency"] != "USD":
        out.append(f"{PRICING_REL}: currency must be USD")
    if data["unit"] != "per_million_tokens":
        out.append(f"{PRICING_REL}: unit must be per_million_tokens")
    as_of = data["as_of"]
    try:
        if not isinstance(as_of, str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", as_of):
            raise ValueError
        datetime.strptime(as_of, "%Y-%m-%d")
    except ValueError:
        out.append(f"{PRICING_REL}: as_of must be a real YYYY-MM-DD date")
    if not isinstance(data["source"], str) or not data["source"].strip():
        out.append(f"{PRICING_REL}: source must be a non-empty string")
    models = data["models"]
    if not isinstance(models, dict):
        return out + [f"{PRICING_REL}: models must be an object"]
    for key, entry in models.items():
        if not PRICING_KEY.fullmatch(key):
            out.append(f"{PRICING_REL}: model key '{key[:40]}' must match [a-z0-9][a-z0-9._-]*")
        if not isinstance(entry, dict) or set(entry) != set(RATE_ENTRY):
            out.append(f"{PRICING_REL}: models.{key[:40]} needs exactly {', '.join(RATE_ENTRY)}")
            continue
        for field, rate in entry.items():
            if isinstance(rate, bool) or not isinstance(rate, NUM) or not math.isfinite(rate) or rate < 0:
                out.append(f"{PRICING_REL}: models.{key[:40]}.{field} must be a number >= 0")
    return out


ECONOMY_SUB = re.compile(r"economy_tools\.py\s+([a-z][a-z-]*)")
ONBOARD_SUB = re.compile(r"onboard_tools\.py\s+([a-z][a-z-]*)")
INSPECT_REL = ".claude/context/git-manager-ops/inspect.md"


def _contract_errors(root: Path, name: str, helper_name: str, sub_re) -> list:
    """Shared skeleton of the economy/onboard contracts: orphan context files and cited subcommands."""
    out = []
    claude = root / ".claude"
    skill = claude / "skills" / name / "SKILL.md"
    ctx = claude / "context" / name
    if skill.is_file() and ctx.is_dir():
        ref_re = re.compile(rf"\.claude/context/{name}/[\w.-]+\.md")
        refs = {m for span in SPAN.findall(skill.read_text(encoding="utf-8")) for m in ref_re.findall(span)}
        for f in sorted(ctx.glob("*.md")):
            if f".claude/context/{name}/{f.name}" not in refs:
                out.append(f".claude/context/{name}/{f.name}: not referenced by the {name} skill")
    helper = claude / "scripts" / helper_name
    registered = set(ADD_PARSER.findall(helper.read_text(encoding="utf-8"))) if helper.is_file() else None
    sources = [*sorted((claude / "commands").glob("*.md")), *sorted((claude / "skills").glob("*/SKILL.md")),
               *sorted((claude / "agents").glob("*.md")), *sorted((claude / "context").rglob("*.md"))]
    for f in sources:
        for span in SPAN.findall(f.read_text(encoding="utf-8")):
            for sub in sub_re.findall(span):
                if registered is None:
                    out.append(f"{rel_to(f, root)}: cites {helper_name} {sub} but the helper does not exist")
                elif sub not in registered:
                    out.append(f"{rel_to(f, root)}: cites unknown {helper_name} subcommand '{sub}'")
    return out


def _artifacts_exist(root: Path, name: str, helper_name: str) -> bool:
    claude = root / ".claude"
    return (claude / "skills" / name / "SKILL.md").is_file() or (claude / "context" / name).is_dir() \
        or (claude / "scripts" / helper_name).is_file()


def economy_contract_errors(root: Path) -> list:
    """Economy cross-file contracts; skipped while the economy artifacts do not exist yet."""
    if not _artifacts_exist(root, "economy", "economy_tools.py"):
        return []
    out = _contract_errors(root, "economy", "economy_tools.py", ECONOMY_SUB)
    inspect = root / INSPECT_REL
    skill = root / ".claude" / "skills" / "economy" / "SKILL.md"
    if skill.is_file() and inspect.is_file() and "economy_tools.py" not in inspect.read_text(encoding="utf-8"):
        out.append(f"{INSPECT_REL}: Allowed block must name economy_tools.py")
    return out


def onboard_contract_errors(root: Path) -> list:
    """Onboard cross-file contracts; skipped while the onboard artifacts do not exist yet."""
    if not _artifacts_exist(root, "onboard", "onboard_tools.py"):
        return []
    out = _contract_errors(root, "onboard", "onboard_tools.py", ONBOARD_SUB)
    inspect = root / INSPECT_REL
    skill = root / ".claude" / "skills" / "onboard" / "SKILL.md"
    if skill.is_file() and inspect.is_file():
        text = inspect.read_text(encoding="utf-8")
        if "onboard_tools.py" not in text:
            out.append(f"{INSPECT_REL}: Allowed block must name onboard_tools.py")
        if not ("write-config --apply" in text and "kingdom.config.local.json" in text):
            out.append(f"{INSPECT_REL}: must carry the confined local-config write sentence "
                       "(write-config --apply writes only kingdom.config.local.json)")
        if "mode: semi-unattended" not in text:
            out.append(f"{INSPECT_REL}: must carry the mode: semi-unattended refusal for write-config --apply")
    return out


MIGRATION_SUB = re.compile(r"migration_tools\.py\s+([a-z][a-z-]*)")
DIGEST_SUB = re.compile(r"digest_tools\.py\s+([a-z][a-z-]*)")
SHEPHERD_SUB = re.compile(r"shepherd_tools\.py\s+([a-z][a-z-]*)")
TTS_SUB = re.compile(r"tts_tools\.py\s+([a-z][a-z-]*)")
PACKS = {  # config key -> (skill dir, command | None, helper | None)
    "repo_recon": ("repo-recon", "recon", None),
    "multi_repo_migration": ("multi-repo-migration", "migrate", "migration_tools.py"),
    "daily_digest": ("daily-digest", "standup", "digest_tools.py"),
    "tts": ("tts", None, "tts_tools.py"),
    "agents_shepherd": ("agents-shepherd", None, "shepherd_tools.py"),
}
PACK_SUB_RE = {"migration_tools.py": MIGRATION_SUB, "digest_tools.py": DIGEST_SUB, "shepherd_tools.py": SHEPHERD_SUB,
               "tts_tools.py": TTS_SUB}
PACK_FORBIDDEN_TOOLS = {"Bash", "Write", "Edit", "PowerShell"}
PACKS_SKILL_REL = ".claude/skills/packs/SKILL.md"
REFUSAL_TEMPLATE = re.compile(r"is disabled\. Set `packs\.<key>`")
NONE_CELLS = {"", "-", "none", "n/a", "—", "–"}


def _section(text: str, heading: str, level_re: str = r"## ") -> str | None:
    """Body of `heading` (a whole line) up to the next heading matching level_re (None when the heading is absent)."""
    m = re.search(rf"(?m)^{re.escape(heading)}[ \t]*$", text)
    if not m:
        return None
    rest = text[m.end():]
    nxt = re.search(rf"(?m)^{level_re}", rest)
    return rest[: nxt.start()] if nxt else rest


def _registry_rows(text: str) -> list:
    """[(key, skill, command|None, helper|None)] from the `## Registry` table, backticks and a leading / stripped."""
    body = _section(text, "## Registry")
    rows = []
    for line in (body or "").splitlines():
        if not line.lstrip().startswith("|"):
            continue
        cells = [c.strip().strip("`").strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 4 or set(cells[0]) <= set("-: ") or cells[0].lower() == "key":
            continue
        cmd, helper = cells[2].lstrip("/").strip(), cells[3]
        rows.append((cells[0], cells[1], None if cmd.lower() in NONE_CELLS else cmd,
                     None if helper.lower() in NONE_CELLS else helper))
    return rows


def _first_numbered_step(text: str) -> str | None:
    marks = list(re.finditer(r"(?m)^\d+\.\s", text))
    if not marks:
        return None
    end = marks[1].start() if len(marks) > 1 else len(text)
    return text[marks[0].start():end]


def pack_contract_errors(root: Path) -> list:
    """Optional-pack cross-file contracts (5j). Runs unconditionally: the registry is the PACKS constant."""
    out = []
    claude = root / ".claude"
    try:
        cfg = config_resolver.load(root, local=False)
    except (OSError, ValueError):
        cfg = {}
    packs_cfg = cfg.get("packs")
    have = set(packs_cfg) if isinstance(packs_cfg, dict) else set()
    for k in sorted(have - PACKS.keys()):  # P1
        out.append(f"kingdom.config.json packs: unknown key '{k[:40]}'")
    for k in sorted(PACKS.keys() - have):
        out.append(f"kingdom.config.json packs: missing key '{k}'")
    for key, (skill, cmd, helper) in PACKS.items():  # P2
        if not (claude / "skills" / skill / "SKILL.md").is_file():
            out.append(f"pack {key}: missing skill .claude/skills/{skill}/SKILL.md")
        if cmd and not (claude / "commands" / f"{cmd}.md").is_file():
            out.append(f"pack {key}: missing command .claude/commands/{cmd}.md")
        if helper and not (claude / "scripts" / helper).is_file():
            out.append(f"pack {key}: missing helper .claude/scripts/{helper}")
    registry = root / PACKS_SKILL_REL  # P3
    if not registry.is_file():
        out.append(f"{PACKS_SKILL_REL}: packs skill: missing")
    else:
        text = registry.read_text(encoding="utf-8")
        want = sorted((k, *v) for k, v in PACKS.items())
        got = sorted(_registry_rows(text), key=lambda r: r[0])
        if got != want:
            out.append(f"{PACKS_SKILL_REL}: packs skill: registry row mismatch with validate.PACKS "
                       f"(found {len(got)} rows, expected {len(want)})")
        if not REFUSAL_TEMPLATE.search(text):
            out.append(f"{PACKS_SKILL_REL}: packs skill: refusal template missing "
                       "(needs 'is disabled. Set `packs.<key>`')")
    for key, (skill, cmd, helper) in PACKS.items():
        sk = claude / "skills" / skill / "SKILL.md"  # P4
        if sk.is_file():
            body = _section(sk.read_text(encoding="utf-8"), "## Pack gate")
            if body is None or f"`packs.{key}`" not in body:
                out.append(f"pack skill {skill}: missing ## Pack gate naming `packs.{key}`")
        cf = claude / "commands" / f"{cmd}.md" if cmd else None
        if cf is not None and cf.is_file():
            step = _first_numbered_step(cf.read_text(encoding="utf-8"))  # P5
            if step is None or f"Pack gate: `packs.{key}`" not in step or "mode: semi-unattended" not in step:
                out.append(f"pack command {cmd}: step 1 must carry the pack gate (Pack gate: `packs.{key}` and "
                           "the mode: semi-unattended refusal)")
            tools = (frontmatter(cf) or {}).get("allowed-tools")  # P6
            if tools is None:
                out.append(f"pack command {cmd}: allowed-tools must be declared (read-only tools only)")
            else:
                names = {re.split(r"[(\s]", t.strip(), maxsplit=1)[0] for t in tools.split(",") if t.strip()}
                bad = sorted(names & PACK_FORBIDDEN_TOOLS)
                if bad:
                    out.append(f"pack command {cmd}: allowed-tools must exclude "
                               f"{', '.join(sorted(PACK_FORBIDDEN_TOOLS))}; found {', '.join(bad)}")
    settings = claude / "settings.json"  # P7
    if settings.is_file() and "tts_tools.py" in settings.read_text(encoding="utf-8"):
        out.append(f"{rel_to(settings, root)}: tts must stay off by default; install the hook only in the "
                   "gitignored settings.local.json")
    inspect = root / INSPECT_REL
    itext = inspect.read_text(encoding="utf-8") if inspect.is_file() else ""
    if "tts_tools.py" in itext:  # P8
        out.append(f"{INSPECT_REL}: speech helper must not be allowed in inspect")
    flow = claude / "skills" / "dev-flow" / "SKILL.md"  # P9
    sect = _section(flow.read_text(encoding="utf-8"), "## 16. Agent report trailer", r"## \d+\.") \
        if flow.is_file() else None
    if sect is None or "packs.agents_shepherd" not in sect or "agents-shepherd" not in sect:
        out.append(".claude/skills/dev-flow/SKILL.md: dev-flow section 16: shepherd pointer missing "
                   "(needs packs.agents_shepherd and agents-shepherd)")
    for key, (skill, cmd, helper) in PACKS.items():  # P10
        if not helper:
            continue
        out.extend(_contract_errors(root, skill, helper, PACK_SUB_RE[helper]))
        if helper != "tts_tools.py" and (claude / "skills" / skill / "SKILL.md").is_file() \
                and inspect.is_file() and helper not in itext:
            out.append(f"{INSPECT_REL}: Allowed block must name {helper}")
    return out


CONFIG_KEY_REF = re.compile(r"config_resolver\.py\s+--get\s+([A-Za-z_][\w.]*)")


def config_key_ref_errors(root: Path) -> list:
    """5k: `config_resolver.py --get <key>` spans must cite a key present in the tracked config (placeholders skipped).

    Scans inline backtick spans only; citations inside fenced code blocks are not read. An unreadable tracked
    config is itself an error here (never a silent pass)."""
    claude = root / ".claude"
    try:
        cfg = config_resolver.load(root, local=False)
    except (OSError, ValueError) as e:
        return [f"{config_resolver.CONFIG_NAME}: cannot load the tracked config for the config key check ({e})"]
    sentinel = object()
    files = [*sorted((claude / "commands").glob("*.md")), *sorted((claude / "skills").glob("*/SKILL.md")),
             *sorted((claude / "agents").glob("*.md")), *sorted((claude / "context").rglob("*.md"))]
    out = []
    for f in files:
        for span in SPAN.findall(f.read_text(encoding="utf-8")):
            if "<" in span or ">" in span:
                continue
            for key in CONFIG_KEY_REF.findall(span):
                if config_resolver.get(cfg, key.rstrip("."), sentinel) is sentinel:
                    out.append(f"{rel_to(f, root)}: cites unknown config key '{key}'")
    return out


def main() -> int:
    errors.clear()
    agents = commands = skills = set()
    try:
        cfg = config_resolver.load(ROOT, local=False)
    except (OSError, ValueError) as e:
        print(f"FAIL\n - kingdom.config.json: {e}")
        return 1
    check_config(cfg)
    if not errors and (ROOT / "kingdom.config.local.json").exists():
        try:
            merged = config_resolver.load(ROOT, local=True)
        except (OSError, ValueError) as e:
            print(f"FAIL\n - kingdom.config.local.json: {e}")
            return 1
        check_git_templates(merged.get("git"), "config (merged with kingdom.config.local.json)")
    if not errors:
        agents = check_frontmatter(AGENTS, "agents", cfg)
        commands = check_frontmatter(COMMANDS, "commands", cfg)
        skills = check_frontmatter(SKILLS, "skills", cfg)
        check_planned(cfg, agents, commands, skills)
        check_references(cfg, agents, commands)
        check_hooks()
        check_ops_and_grants()
        errors.extend(path_ref_errors(ROOT))
        errors.extend(conclave_contract_errors(ROOT))
        errors.extend(alias_presence_errors(ROOT))
        errors.extend(captain_contract_errors(ROOT))
        errors.extend(legion_contract_errors(ROOT))
        errors.extend(pricing_errors(ROOT))
        errors.extend(economy_contract_errors(ROOT))
        errors.extend(onboard_contract_errors(ROOT))
        errors.extend(pack_contract_errors(ROOT))
        errors.extend(depth_gate_contract_errors(ROOT))
        errors.extend(config_key_ref_errors(ROOT))
    if errors:
        print("FAIL")
        for e in sorted(set(errors)):
            print(" -", e)
        return 1
    print(f"OK: {len(agents)} agents, {len(commands)} commands, {len(skills)} skills, config valid")
    return 0


if __name__ == "__main__":
    sys.exit(main())
