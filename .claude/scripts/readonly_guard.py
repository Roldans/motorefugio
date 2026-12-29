#!/usr/bin/env python3
"""Read-only guard: PreToolUse hook that filters the Bash tool for the read-only agents (reviewer, investigator).

Input  : hook JSON on stdin ({"tool_name": ..., "tool_input": {"command": ...}, "cwd": ...}).
Output : exit 0 = allow; exit 2 = block (reason on stderr, shown to the model). Anything malformed fails closed.
Policy : an ALLOWLIST. Every segment of the command (split on `|`, `&&`, `||`, `;`, `&`, newline and parentheses)
         must be one allowlisted program, so a pipeline or chain is allowed only when every part is:
         - git read-only subcommands (diff, log, show, status, ...), with no global option other than --no-pager,
           no `--output` (or an abbreviation of it), `branch` and `config` only in their list/get forms and
           `stash` only as `list` or `show`;
         - inspection programs (cat, ls, head, tail, wc, grep, rg, find without -delete/-exec/-fprint*, sort without
           -o, ...);
         - python only as the repo validator `python[3] [-B] .claude/scripts/validate.py`; with the `--no-python`
           argument (the investigator's hook) every python or python3 invocation is blocked. Any other argument
           fails closed. `gh` is not allowed at all.
         Always blocked: output redirects (only `>/dev/null` and `2>&1` style forms pass), input redirects and
         heredocs, a backslash followed by a newline, command and process substitution, backticks, variable expansion, brace expansion with a comma or
         `..`, a leading `VAR=value`, and any program that is not on the list (cp, mv, rm, tee, sed, bash -c, eval,
         xargs, ...).
Limits : this is defence in depth, NOT a sandbox. It narrows what the Bash tool can do for an agent whose contract
         already forbids writes. Scripts it allows may themselves write (the repo checks run branch code, and
         `git status` may refresh `.git/index`). It does not police the Read, Grep or Glob tools. Known over-blocks:
         a quoted `>`, `;`, `|` or `&` argument on its own (`grep ">" f`; `rg 'a|b'` passes), quoted brace patterns with a comma (`rg -g '*.{py,md}'`),
         `$name` inside double quotes, `uniq` with any non-option argument or `-`/`--` (`uniq file`, `uniq -f 1`;
         only option-only forms such as `uniq -c` on stdin pass), any program given by a path (`./cat`), `git -C <dir>` and every other git
         global option (only --no-pager, -P and --no-optional-locks pass), and `git log --output-indicator-*`
         (caught by the `--output` prefix check), `git config --type=/--default=/--includes=` (only the bare
         forms are accepted), `git branch --color=...`, and `git config` with a value or key named like a subcommand
         (`git config --get set`; set, unset, edit, get, list, rename, remove, ... are blocked to fail closed
         against git 2.46+ subcommand syntax). Only the Bash tool is analysed; the hook is not wired to
         PowerShell. Applying a hook declared in an agent's frontmatter: observed working once (2026-12-28); still
         defence in depth, not a sandbox; plugin support UNVERIFIED (build_plugin.py ships this script and rewrites
         the agents' hook path, but whether the harness expands frontmatter hooks in a plugin is not confirmed).
         The hook has `timeout: 10`; on a timeout the harness does not block (fail open), a residual risk. If
         `python` cannot launch, the hook may not block at all (a property of the hook system,
         a fail-open residual). A syntax error in this file makes Python exit 1, which the hook treats as allow
         (fail-open); the self-test and CI catch it. Residuals: `git diff --ext-diff`/`--textconv` may run configured external
         programs, and `rg -z`/`--search-zip` spawns decompressors; neither is blocked. `git log --show-signature` and `%G?` formats may run gpg
         (gpg.program), and `tail -f` can hang the agent. `cat`, `grep`, `rg`, `head` and `tail` pass on `.env` files
         because the env guard hook covers only the Read and Grep tools, not Bash (behaviour unchanged).
"""
import json
import re
import sys
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from git_guard import decode_hook_input, is_masked_only, split_segments, strip_heredocs, tokenize  # noqa: E402
except BaseException as _e:  # noqa: BLE001 - an exit 1 would be read as allow, so block with exit 2
    try:
        print(f"Blocked by Kingdom Code read-only guard: could not load git_guard ({type(_e).__name__}: {_e}).",
              file=sys.stderr)
    except BaseException:  # noqa: BLE001
        pass
    sys.exit(2)

PUNCT = set("();<>|&")
SIMPLE = {"cat", "ls", "head", "tail", "wc", "grep", "rg", "pwd", "echo", "printf", "cut", "diff", "sha256sum",
          "stat", "true"}
GIT_SUBS = {"diff", "log", "show", "status", "merge-base", "blame", "grep", "rev-parse", "ls-files", "ls-tree",
            "cat-file", "rev-list", "describe", "for-each-ref", "shortlog", "show-ref", "diff-tree", "name-rev"}
GIT_GLOBAL_OK = {"--no-pager", "-P", "--no-optional-locks"}
BRANCH_LIST_FLAGS = {"--list", "-l", "-a", "--all", "-r", "--remotes", "-v", "-vv", "--verbose", "--show-current",
                     "--contains", "--no-contains", "--merged", "--no-merged", "--points-at", "--no-color",
                     "--color", "--column", "--no-column", "-i", "--ignore-case"}
BRANCH_VALUE_FLAGS = ("--sort=", "--format=", "--abbrev=", "--contains=", "--merged=", "--no-merged=",
                      "--points-at=")
CONFIG_READ = {"--get", "--get-all", "--get-regexp", "--list", "-l"}
CONFIG_OK_FLAGS = CONFIG_READ | {"--local", "--global", "--system", "--worktree", "--show-origin", "--show-scope",
                                 "--name-only", "-z", "--null", "--default", "--type", "--includes",
                                 "--no-includes", "--bool", "--int", "--path"}
CONFIG_SUBCOMMANDS = {"set", "unset", "edit", "rename-section", "remove-section", "get", "list", "rename", "remove"}
FIND_BAD ={"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprint0", "-fprintf", "-fls"}
PY_RE = re.compile(r"^\.claude/scripts/validate\.py$")
ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
BRACE_EXPANSION = re.compile(r"\{[^{}]*(?:,|\.\.)[^{}]*\}")
NAME_START = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_{(0123456789@*#?!$-'\"")


def has_expansion(cmd: str) -> bool:
    """True for command or process substitution, a backtick or a `$` expansion outside single quotes.
    An unterminated quote is also reported (fail closed)."""
    single = double = False
    i, n = 0, len(cmd)
    while i < n:
        c = cmd[i]
        if single:
            single = c != "'"
        elif c == "\\":
            i += 1
        elif c == "'" and not double:
            single = True
        elif c == '"':
            double = not double
        elif c == "`":
            return True
        elif c == "$" and i + 1 < n and cmd[i + 1] in NAME_START and not (double and cmd[i + 1] in "'\""):
            return True
        elif not double and c in "<>" and i + 1 < n and cmd[i + 1] == "(":
            return True
        i += 1
    return single or double


def strip_redirects(seg: list) -> Optional[list]:
    """Remove allowed redirects (to /dev/null, `>&N`); None when any other redirect is present."""
    out, i = [], 0
    while i < len(seg):
        t = seg[i]
        if not (t and all(c in PUNCT for c in t) and ("<" in t or ">" in t)):
            out.append(t)
            i += 1
            continue
        nxt = seg[i + 1] if i + 1 < len(seg) else ""
        if t == ">&" and (nxt.isdigit() or nxt == "-"):
            i += 2
        elif t in (">", ">>", "&>", "&>>") and nxt == "/dev/null":
            i += 2
        else:
            return None
    return out


def is_output_flag(arg: str, extra: tuple = ()) -> bool:
    name = arg.split("=", 1)[0]
    if not name.startswith("--"):
        return False
    return (name.startswith("--output") or (len(name) >= 3 and "--output".startswith(name))
            or any(name.startswith(e) or (len(name) >= 4 and e.startswith(name)) for e in extra))


def is_compile_flag(arg: str) -> bool:
    name = arg.split("=", 1)[0]
    return name.startswith("--") and len(name) >= 3 and "--compile".startswith(name)


def git_error(args: list) -> Optional[str]:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] not in GIT_GLOBAL_OK:
            return f"git global option {args[i]} is not allowed"
        i += 1
    if i >= len(args):
        return "git needs a read-only subcommand"
    sub, rest = args[i], args[i + 1:]
    if any(is_output_flag(a) for a in rest):
        return "git --output writes a file"
    if sub == "grep" and any(re.match(r"^-[A-Za-z0-9]*O", a) or a.startswith("--op") for a in rest):
        return "git grep -O (or --open-files-in-pager, abbreviated or not) runs a pager program"
    if sub in GIT_SUBS:
        return None
    if sub == "stash":
        return None if rest[:1] in (["list"], ["show"]) else "only git stash list and git stash show are allowed"
    if sub == "branch":
        flags = [a for a in rest if a.startswith("-")]
        if not all(a in BRANCH_LIST_FLAGS or a.startswith(BRANCH_VALUE_FLAGS) for a in flags):
            return "git branch is allowed only in its list forms"
        listing = any(a in ("--list", "-l", "--contains", "--no-contains", "--merged", "--no-merged", "--points-at")
                      or a.startswith(("--contains=", "--merged=", "--no-merged=", "--points-at=")) for a in flags)
        if [a for a in rest if not a.startswith("-")] and not listing:
            return "git branch with a name creates a branch"
        return None
    if sub == "config":
        words = [a for a in rest if a.startswith("-")]
        plain = [a for a in rest if not a.startswith("-")]
        if not (set(words) & CONFIG_READ) or not all(a in CONFIG_OK_FLAGS for a in words):
            return "git config is allowed only as --get, --get-all, --get-regexp or --list"
        if set(plain) & CONFIG_SUBCOMMANDS:
            return "git config subcommand words (set, unset, edit, get, list, ...) are not allowed"
        if set(words) & {"--list", "-l"} and plain:
            return "git config --list takes no positional argument"
        return None
    return f"git {sub} is not a read-only subcommand"


def python_error(args: list, no_python: bool) -> Optional[str]:
    if no_python:
        return "python is not allowed for this agent"
    rest = args[1:] if args[:1] == ["-B"] else args
    if len(rest) == 1 and PY_RE.match(rest[0]):
        return None
    return "python is allowed only as `python [-B] .claude/scripts/validate.py`"


def program_error(prog: str, args: list, no_python: bool) -> Optional[str]:
    if prog == "git":
        return git_error(args)
    if prog in ("python", "python3"):
        return python_error(args, no_python)
    if prog == "find":
        return "find option writes or executes" if any(a in FIND_BAD for a in args) else None
    if prog == "sort":
        bad = any(is_output_flag(a, ("--compress-program",)) or re.match(r"^-[A-Za-z0-9]*o", a) for a in args)
        return "sort -o writes a file" if bad else None
    if prog == "uniq":
        bad = any(a in ("-", "--") or not a.startswith("-") for a in args)
        return "uniq with an input or output file argument can write a file" if bad else None
    if prog == "file":
        bad = any(re.match(r"^-[A-Za-z]*C", a) or is_compile_flag(a) for a in args)
        return "file -C or --compile writes a file" if bad else None
    if prog == "rg":
        return "rg --pre runs a program" if any(a.startswith(("--pre", "--hostname-bin")) for a in args) else None
    if prog == "printf":
        return "printf -v sets a variable" if args[:1] == ["-v"] else None
    if prog in SIMPLE:
        return None
    return f"{prog} is not on the read-only allowlist"


def segment_error(seg: list, no_python: bool) -> Optional[str]:
    seg = strip_redirects(seg)
    if seg is None:
        return "output and input redirects are not allowed (only >/dev/null and 2>&1)"
    if not seg:
        return None
    if ENV_RE.match(seg[0]):
        return "a leading VAR=value is not allowed"
    prog = seg[0]
    if re.search(r"[\\/{}]", prog):
        return f"program {prog} must be a bare name on the allowlist"
    if any(BRACE_EXPANSION.search(t) for t in seg):
        return "brace expansion can build an option the guard cannot see"
    return program_error(prog, seg[1:], no_python)


def analyse(command: str, no_python: bool = False) -> Optional[str]:
    if "\\\n" in command or "\\\r\n" in command:
        return "a backslash line continuation is not allowed (the tokenizer and the shell would read it differently)"
    if has_expansion(command):
        return "command or process substitution, backticks and variable expansion are not allowed"
    if strip_heredocs(command) != command:
        return "heredocs are not allowed"
    tokens = tokenize(command, mark_quoted=True)
    if any(is_masked_only(t) for t in tokens):
        return "a quoted separator or redirect character as a whole argument is not allowed"
    for seg in split_segments(tokens):
        reason = segment_error(seg, no_python)
        if reason:
            return reason
    return None


def _fail(msg: str) -> int:
    print(f"Blocked by Kingdom Code read-only guard: {msg}", file=sys.stderr)
    return 2


def _main(argv: list) -> int:
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    if any(a != "--no-python" for a in argv):
        return _fail(f"unknown argument {argv!r}; only --no-python is accepted.")
    no_python = "--no-python" in argv
    try:
        raw = sys.stdin.buffer.read()
    except (AttributeError, OSError) as e:
        return _fail(f"could not read hook input ({e}).")
    try:
        data = json.loads(decode_hook_input(raw))
    except ValueError as e:
        return _fail(f"invalid hook JSON ({e}).")
    if not isinstance(data, dict) or not isinstance(data.get("tool_input"), dict):
        return _fail("hook input must be a JSON object with a tool_input object.")
    tool = data.get("tool_name")
    if tool is not None and (not isinstance(tool, str) or tool.lower() != "bash"):
        return _fail("only the Bash tool is analysed.")
    command = data["tool_input"].get("command")
    if not isinstance(command, str) or not command.strip():
        return _fail("tool_input.command must be a non-empty string.")
    if "\x00" in command:
        return _fail("command contains a NUL character.")
    try:
        reason = analyse(command, no_python)
    except Exception as e:  # noqa: BLE001 - a guard bug must not silently allow a write
        return _fail(f"command analysis failed ({e}).")
    if reason:
        return _fail(f"{reason}. Read-only agents may not write; list the check as a suggested check instead.")
    return 0


def main() -> int:
    """Fail closed on anything, including RecursionError and KeyboardInterrupt; only exit 2 blocks."""
    try:
        return _main(sys.argv[1:])
    except BaseException as e:  # noqa: BLE001
        try:
            print(f"Blocked by Kingdom Code read-only guard: internal error ({type(e).__name__}: {e}).",
                  file=sys.stderr)
        except BaseException:  # noqa: BLE001
            pass
        return 2


if __name__ == "__main__":
    sys.exit(main())
