#!/usr/bin/env python3
"""Env guard: PreToolUse hook that keeps `.env` files out of the model's reach while leaving templates readable.

Input  : hook JSON on stdin ({"tool_name": "Read", "tool_input": {"file_path": ...}}; Grep uses "path").
Output : exit 0 = allow; exit 2 = block (reason on stderr, shown to the model). Unparseable input fails closed.
Policy : see `decide`. The basename (any directory, `/` or `\\`, case-insensitive, after lexically resolving `.`/`..`/empty
         segments, dropping a drive prefix, an NTFS `:stream` suffix and trailing dots/spaces) is blocked when it is `.env` or starts with `.env.`,
         unless it is one of ALLOWED_TEMPLATES. A Grep `glob` string is first split on every separator character
         (whitespace, Cc/Cf/Zs/Zl/Zp) and on commas outside braces, deliberately broader than the Grep tool's described
         split (exact tool behaviour UNVERIFIED). A chunk starting with `!` only excludes files and is skipped only
         when the whole glob has no `[` or `]`, no separator other than ASCII space, tab or comma, and the chunk has
         no backslash; otherwise it is blocked. Every other chunk is brace-expanded (fail closed on
         unbalanced braces, more than MAX_EXPANSIONS, nesting deeper than MAX_BRACE_DEPTH or longer than MAX_GLOB_LEN)
         and blocked when the last segment of any expansion could match an env name: a literal segment by name; a
         segment starting with a literal by a prefix walk against `.env` (so `.env.sec*` and `.env.exam*` are blocked
         and only exact templates pass); a segment starting with a wildcard against PROBES, a list of common names.
         Over-blocking of broad globs such as `*`, `.*`, `*.local` is intentional. Residual risks: Windows 8.3 short names (`ENV~1`) are not resolved; a leading-wildcard
         glob with an unusual suffix (e.g. `*.foo` matching `.env.foo`) is not blocked. Any error in `main`, including
         stdin, decoding and parsing (e.g. RecursionError on deep JSON), fails closed (exit 2).
         There is deliberately no bypass switch.

Why a hook and not only deny rules: in Claude Code a deny rule always beats an allow rule, so a glob such as
`Read(./.env.*)` cannot carry an exception for `.env.example`, and a deny list of names can only enumerate
names (`.env.prod`, `.env.bak` and others would stay open). The explicit `Read(./...)` denies in
.claude/settings.json stay as defence in depth: they work even when this hook cannot run. This hook closes the
open-ended remainder with an allow-list of templates. Limits: like any command hook it fails open if Python
itself cannot start (the same as the Gatekeeper); `.envrc` does not start with `.env.` and is allowed; Bash
(`cat .env`) is not covered, which is a pre-existing gap and out of scope here. A Grep over a directory with no
glob or env-like path relies on ripgrep skipping hidden/ignored files by default and on the explicit denies.
"""
import codecs
import fnmatch
import json
import re
import sys
import unicodedata
from typing import Optional

ALLOWED_TEMPLATES = frozenset({".env.example", ".env.sample", ".env.template", ".env.dist"})
PATH_KEYS = {"Read": "file_path", "Grep": "path"}
PROBES = (".env", ".env.local", ".env.development.local", ".env.test.local", ".env.production.local",
          ".env.production", ".env.prod", ".env.development", ".env.dev", ".env.test", ".env.staging", ".env.ci",
          ".env.secrets", ".env.bak", ".env.backup", ".env.old", ".env.x")
MAX_EXPANSIONS = 256
MAX_GLOB_LEN = 1024
MAX_BRACE_DEPTH = 8
MAX_ECHO = 200
MESSAGE = ("'{}' looks like an environment file that can hold secrets. Only .env.example, .env.sample, "
           ".env.template and .env.dist may be read. If you need a value from it, ask the King.")
GLOB_HINT = " For a broad glob such as `*` or `src/**`, use an extension glob such as `*.ts` instead."


def decode_hook_input(raw: bytes) -> str:
    if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return raw.decode("utf-32", errors="replace")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


def normalise_name(path: str) -> str:
    """Lexically resolve `path` (`.`, `..`, empty and dots-only segments) and return its lowercase basename."""
    segments = re.split(r"[\\/]", path.strip())
    if segments:
        segments[0] = re.sub(r"^[A-Za-z]:", "", segments[0])
    kept = []
    for raw in segments:
        raw = raw.strip()
        if raw == "..":
            if kept:
                kept.pop()
            continue
        name = raw.split(":", 1)[0].rstrip(". ")
        if name:
            kept.append(name.lower())
    return kept[-1] if kept else ""


def blocked_name(path: str) -> bool:
    name = normalise_name(path)
    if name in ALLOWED_TEMPLATES:
        return False
    return name == ".env" or name.startswith(".env.")


class BraceError(ValueError):
    pass


def expand_braces(text: str) -> list:
    """Expand `{a,b}` groups (nested, `\\`-escapes kept as literals). Raises BraceError on unbalanced braces or > MAX_EXPANSIONS."""
    start = -1
    i = 0
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "}":
            raise BraceError("unbalanced")
        if c == "{":
            start = i
            break
        i += 1
    if start < 0:
        return [text]
    depth, j, last, alts = 0, start, start + 1, []
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                alts.append(text[last:j])
                break
        elif c == "," and depth == 1:
            alts.append(text[last:j])
            last = j + 1
        j += 1
    else:
        raise BraceError("unbalanced")
    inner = []
    for alt in alts:
        inner.extend(expand_braces(alt))
        if len(inner) > MAX_EXPANSIONS:
            raise BraceError("too many expansions")
    tails = expand_braces(text[j + 1:])
    if len(inner) * len(tails) > MAX_EXPANSIONS:
        raise BraceError("too many expansions")
    prefix = text[:start]
    return [prefix + a + b for a in inner for b in tails]


WILDCARDS = "*?["
TARGET = ".env"


def brace_depth(text: str) -> int:
    depth = best = i = 0
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if c == "{":
            depth += 1
            best = max(best, depth)
        elif c == "}" and depth:
            depth -= 1
        i += 1
    return best


def tokenise(segment: str) -> list:
    tokens, i, n = [], 0, len(segment)
    while i < n:
        c = segment[i]
        if c == "*":
            tokens.append(("w", "*"))
        elif c == "?":
            tokens.append(("w", "?"))
        elif c == "[":
            j = i + 1
            if j < n and segment[j] in "!^":
                j += 1
            if j < n and segment[j] == "]":
                j += 1
            while j < n and segment[j] != "]":
                j += 1
            if j < n:
                tokens.append(("w", "["))
                i = j + 1
                continue
            tokens.append(("w", "["))
        else:
            tokens.append(("l", c))
        i += 1
    return tokens


def prefix_could_match_env(segment: str) -> bool:
    """True when `segment` (starting with a literal) could match `.env` or `.env.<anything>`."""
    tokens = tokenise(segment)
    for k, ch in enumerate(TARGET):
        if k >= len(tokens):
            return False
        kind, tok = tokens[k]
        if kind == "w" and tok == "*":
            return True
        if kind == "l" and tok != ch:
            return False
    if len(tokens) == len(TARGET):
        return True
    kind, tok = tokens[len(TARGET)]
    return kind == "w" or tok == "."


def blocked_segment(segment: str) -> bool:
    segment = segment.strip()
    if not segment:
        return True
    if not any(c in segment for c in WILDCARDS):
        return blocked_name(segment)
    if segment[0] in WILDCARDS:
        return any(fnmatch.fnmatchcase(probe, segment) for probe in PROBES)
    return prefix_could_match_env(segment)


def is_separator(c: str) -> bool:
    return c.isspace() or unicodedata.category(c) in ("Cc", "Cf", "Zs", "Zl", "Zp")


def split_globs(text: str) -> list:
    """Split on every separator character and on commas outside braces.

    Deliberately broader than the Grep tool's described split ("spaces, and commas outside braces"; the
    exact tool behaviour is UNVERIFIED), with no escape handling. Because the two splits can differ, a `!`
    chunk is skipped only under the conditions in `blocked_glob`.
    """
    chunks, cur, depth = [], [], 0
    for c in text:
        if c == "{":
            depth += 1
        elif c == "}" and depth:
            depth -= 1
        if is_separator(c) or (c == "," and depth == 0):
            if cur:
                chunks.append("".join(cur))
            cur = []
        else:
            cur.append(c)
    if cur:
        chunks.append("".join(cur))
    return chunks


SAFE_SEPARATORS = " \t,"


def exclusion_exempt(text: str) -> bool:
    """True when a `!` chunk of `text` may be skipped: no `[` or `]` anywhere and no separator other than
    ASCII space, tab or comma, so the guard's split cannot differ from a tool that splits on those only."""
    for c in text:
        if c in "[]" or (is_separator(c) and c not in SAFE_SEPARATORS):
            return False
    return True


def blocked_glob(glob: str) -> bool:
    """A `!` chunk only excludes files, so it is skipped only when the whole glob passes `exclusion_exempt`
    and the chunk has no backslash; otherwise that chunk is blocked."""
    text = glob.strip().lower()
    exempt = exclusion_exempt(text)
    if len(text) > MAX_GLOB_LEN or brace_depth(text) > MAX_BRACE_DEPTH:
        return True
    try:
        expand_braces(text)
    except BraceError:
        return True
    for chunk in split_globs(text):
        if chunk.startswith("!"):
            if not exempt or "\\" in chunk:
                return True
            continue
        try:
            expansions = expand_braces(chunk)
        except BraceError:
            return True
        for full in expansions:
            for variant in (full, full.replace("\\", "")):
                segment = variant.rstrip("/\\").split("/")[-1]
                if blocked_segment(segment):
                    return True
    return False


def shorten(value: str, limit: int = MAX_ECHO) -> str:
    return value if len(value) <= limit else value[:limit] + "..."


def decide(tool_name: str, tool_input: object) -> Optional[str]:
    key = PATH_KEYS.get(tool_name)
    if not key or not isinstance(tool_input, dict):
        return None
    path = tool_input.get(key)
    if isinstance(path, str) and path and blocked_name(path):
        return MESSAGE.format(shorten(path))
    if tool_name == "Grep":
        glob = tool_input.get("glob")
        if isinstance(glob, str) and glob and blocked_glob(glob):
            return MESSAGE.format(shorten(glob)) + GLOB_HINT
    return None


def main() -> int:
    try:
        return _main()
    except (Exception, KeyboardInterrupt):
        try:
            print("Blocked by Kingdom Code env guard: internal error while checking the request (failing closed).",
                  file=sys.stderr)
        except Exception:
            pass
        return 2


def _main() -> int:
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    try:
        raw = sys.stdin.buffer.read()
    except OSError:
        raw = b""
    try:
        data = json.loads(decode_hook_input(raw))
    except ValueError:
        data = None
    if not isinstance(data, dict):
        print("Blocked by Kingdom Code env guard: unparseable hook input (failing closed).", file=sys.stderr)
        return 2
    reason = decide(data.get("tool_name") or "", data.get("tool_input"))
    if reason:
        print(f"Blocked by Kingdom Code env guard: {reason}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
