#!/usr/bin/env python3
"""Generate an experimental Claude Code plugin tree from this repo (stdlib only).

UNVERIFIED: the generated layout has not been installed or validated by Claude Code. Copy-in stays the
supported install. See the README for the status.

Usage:
  build_plugin.py [--root DIR] [--out DIR]

Reads <root>/.claude-plugin/plugin.json and copies, byte-identical, the commands and skills and (except two) the
agents under <root>/.claude/ into <out> (default <root>/dist/kingdom-code-plugin), plus the manifest, a
hooks/hooks.json carrying the Gatekeeper hook, and the scripts needed by the hook and commit helper under
scripts/. The two read-only agents (reviewer, investigator) are not byte-identical: their frontmatter hook path
$CLAUDE_PROJECT_DIR/.claude/scripts/readonly_guard.py is rewritten to ${CLAUDE_PLUGIN_ROOT}/scripts/readonly_guard.py (the
build fails if it is missing), and readonly_guard.py is shipped. Whether the harness honours or expands agent frontmatter
hooks in a plugin is UNVERIFIED. If <root>/LICENSE exists it is copied byte-identical to <out>/LICENSE. Local and private files are never copied: kingdom.config.local.json,
settings.local.json, .claude/state/, __pycache__ and *.pyc.

Idempotent: a rebuild replaces the previous output. The output directory carries a marker file; a directory
that exists, is not empty and has no marker is never touched (exit 2).
Exit codes: 0 ok, 2 refused or invalid input.
"""
import argparse
import json
import re
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEFAULT_ROOT = HERE.parents[1]
MANIFEST_REL = Path(".claude-plugin") / "plugin.json"
DEFAULT_OUT_REL = Path("dist") / "kingdom-code-plugin"
MARKER = ".kingdom-plugin-build"
COPY_DIRS = ("agents", "commands", "skills")
HOOK_SCRIPTS = ("git_guard.py", "config_resolver.py", "readonly_guard.py")
REWRITTEN_AGENTS = ("agents/reviewer.md", "agents/investigator.md")
GUARD_SRC_PATH = b"$CLAUDE_PROJECT_DIR/.claude/scripts/readonly_guard.py"
GUARD_PLUGIN_PATH = b"${CLAUDE_PLUGIN_ROOT}/scripts/readonly_guard.py"
SUPPORT_SCRIPTS = ("commit_exact.py",)
EXCLUDED_NAMES = {"kingdom.config.local.json", "settings.local.json"}
EXCLUDED_DIRS = {"state", "__pycache__"}
KEBAB = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
SEMVER = re.compile(r"\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?")
HOOKS = {
    "hooks": {
        "PreToolUse": [{
            "matcher": "Bash|PowerShell",
            "hooks": [{"type": "command", "command": "python \"${CLAUDE_PLUGIN_ROOT}/scripts/git_guard.py\"",
                       "timeout": 10}],
        }]
    }
}


class BuildError(Exception):
    pass


def excluded(path: Path) -> bool:
    return path.name in EXCLUDED_NAMES or path.suffix == ".pyc" or any(p in EXCLUDED_DIRS for p in path.parts)


def load_manifest(root: Path) -> dict:
    f = root / MANIFEST_REL
    try:
        data = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise BuildError(f"{MANIFEST_REL.as_posix()}: unreadable ({e})")
    problems = manifest_problems(data)
    if problems:
        raise BuildError(f"{MANIFEST_REL.as_posix()}: " + "; ".join(problems))
    return data


def manifest_problems(data) -> list:
    if not isinstance(data, dict):
        return ["top level must be an object"]
    out = []
    if not isinstance(data.get("name"), str) or not KEBAB.fullmatch(data["name"]):
        out.append("name must be kebab-case")
    if not isinstance(data.get("version"), str) or not SEMVER.fullmatch(data["version"]):
        out.append("version must be semver")
    if not isinstance(data.get("description"), str) or not data["description"].strip():
        out.append("description must be a non-empty string")
    author = data.get("author")
    if not isinstance(author, dict) or not isinstance(author.get("name"), str) or not author["name"].strip():
        out.append("author must be an object with a name")
    if "license" in data and data["license"] != "MIT":
        out.append("license, when present, must be \"MIT\" (the chosen licence)")
    return out


def source_files(root: Path):
    """[(source Path, relative output Path)] for every copied file, sorted."""
    claude = root / ".claude"
    pairs = []
    for d in COPY_DIRS:
        base = claude / d
        if not base.is_dir():
            raise BuildError(f".claude/{d}: missing")
        for f in sorted(base.rglob("*")):
            rel = f.relative_to(claude)
            if f.is_symlink() or not f.is_file() or excluded(rel):
                continue
            pairs.append((f, rel))
    for name in (*HOOK_SCRIPTS, *SUPPORT_SCRIPTS):
        f = claude / "scripts" / name
        if not f.is_file():
            raise BuildError(f".claude/scripts/{name}: missing")
        pairs.append((f, Path("scripts") / name))
    return pairs


def agent_bytes(src: Path, rel: Path) -> bytes:
    """File bytes; the two read-only agents get their guard hook path pointed at the plugin root."""
    data = src.read_bytes()
    if rel.as_posix() in REWRITTEN_AGENTS:
        if GUARD_SRC_PATH not in data:
            raise BuildError(f".claude/{rel.as_posix()}: hook path {GUARD_SRC_PATH.decode()} not found")
        data = data.replace(GUARD_SRC_PATH, GUARD_PLUGIN_PATH)
    return data


def prepare_out(out: Path) -> None:
    if out.exists():
        if not out.is_dir():
            raise BuildError(f"{out}: exists and is not a directory")
        if (out / MARKER).is_file():
            shutil.rmtree(out)
        elif any(out.iterdir()):
            raise BuildError(f"{out}: exists, is not empty and was not created by this tool (no {MARKER}); not touching it")
    out.mkdir(parents=True, exist_ok=True)


def build(root: Path, out: Path) -> list:
    """Build the plugin tree; returns the sorted relative posix paths written."""
    root, out = Path(root).resolve(), Path(out).resolve()
    manifest = load_manifest(root)
    claude = root / ".claude"
    if out == root or out in root.parents or out == claude or claude in out.parents:
        raise BuildError("the output directory must not be the repo root, one of its parents, or inside .claude/")
    pairs = source_files(root)
    contents = {rel: agent_bytes(src, rel) for src, rel in pairs}
    prepare_out(out)
    written = []
    for src, rel in pairs:
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(contents[rel])
        written.append(rel.as_posix())
    lic = root / "LICENSE"
    if lic.is_file():
        shutil.copyfile(lic, out / "LICENSE")
        written.append("LICENSE")
    pm = out / ".claude-plugin" / "plugin.json"
    pm.parent.mkdir(parents=True, exist_ok=True)
    pm.write_bytes((json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
    hk = out / "hooks" / "hooks.json"
    hk.parent.mkdir(parents=True, exist_ok=True)
    hk.write_bytes((json.dumps(HOOKS, indent=2) + "\n").encode("utf-8"))
    (out / MARKER).write_bytes(b"generated by .claude/scripts/build_plugin.py; safe to delete and rebuild\n")
    written += [".claude-plugin/plugin.json", "hooks/hooks.json", MARKER]
    return sorted(written)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    ap.add_argument("--out", type=Path)
    args = ap.parse_args(argv)
    out = args.out or (args.root / DEFAULT_OUT_REL)
    try:
        written = build(args.root, out)
    except BuildError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    print(f"built {len(written)} files into {out} (experimental, unverified)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
