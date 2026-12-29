#!/usr/bin/env python3
"""Resolve Kingdom Code configuration (stdlib only).

Reads `kingdom.config.json` (tracked defaults) and deep-merges `kingdom.config.local.json`
(gitignored overrides) on top.

CLI:
  config_resolver.py --get git.identity.email     print one value (JSON for non-strings)
  config_resolver.py --dump                       print the merged config
  config_resolver.py --root <dir> ...             project root (default: auto-detect)
Exit codes: 0 ok, 1 key not found, 2 config unreadable.
"""
import argparse
import json
import os
import sys
from pathlib import Path

CONFIG_NAME = "kingdom.config.json"
LOCAL_NAME = "kingdom.config.local.json"


def find_root(start: Path | None = None) -> Path:
    env = os.environ.get("CLAUDE_PROJECT_DIR")
    candidates = [Path(env)] if env else []
    here = (start or Path(__file__).resolve()).resolve()
    candidates += [here, *here.parents]
    for d in candidates:
        if (d / CONFIG_NAME).is_file():
            return d
    return Path(env) if env else here.parents[2]


def deep_merge(base: dict, override: dict) -> dict:
    out = dict(base)
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _read(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: top level must be an object")
    return data


def load(root: Path | None = None, local: bool = True) -> dict:
    root = root or find_root()
    cfg = _read(root / CONFIG_NAME)
    local_path = root / LOCAL_NAME
    if local and local_path.is_file():
        cfg = deep_merge(cfg, _read(local_path))
    return cfg


def get(cfg: dict, dotted: str, default=None):
    cur = cfg
    for part in dotted.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return cur


def pack_enabled(cfg, key: str) -> bool:
    """Fail-closed pack gate: only a literal JSON true enables a pack (missing, null, 1, "true" and a legacy list do not)."""
    packs = cfg.get("packs") if isinstance(cfg, dict) else None
    return isinstance(packs, dict) and packs.get(key) is True


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(newline="\n")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--get", metavar="KEY")
    ap.add_argument("--dump", action="store_true")
    ap.add_argument("--root", type=Path)
    args = ap.parse_args()
    try:
        cfg = load(args.root)
    except (OSError, ValueError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    if args.dump:
        print(json.dumps(cfg, indent=2, ensure_ascii=False))
        return 0
    if args.get:
        sentinel = object()
        val = get(cfg, args.get, sentinel)
        if val is sentinel:
            print(f"key not found: {args.get}", file=sys.stderr)
            return 1
        print(val if isinstance(val, str) else json.dumps(val, ensure_ascii=False))
        return 0
    ap.print_usage(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
