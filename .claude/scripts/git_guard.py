#!/usr/bin/env python3
"""Gatekeeper: PreToolUse hook that blocks destructive git/gh commands and identity mismatches.

Input  : hook JSON on stdin ({"tool_name": ..., "tool_input": {"command": ...}, "cwd": ...}).
Output : exit 0 = allow; exit 2 = block (reason on stderr, shown to the model).
Policy : see `check_git` / `check_gh`. iex / Invoke-Expression is a word deny-list
         (`EVAL_CMDS`): any token containing the word is blocked, so even `echo iex` is.
         Blocked, because they hide a command:
         - a PowerShell script block (`& { ... }`, `%{ ... }`) or a bash `{ ...; }` group, `Invoke-Command`/`icm`
           and `Start-Process`/`saps`/`start`, when the segment mentions git or gh;
         - `pwsh`/`powershell` `-EncodedCommand` (and its prefixes `-e`, `-ec`, `-enc`), always: base64 is not decoded;
         - bash `eval`: its arguments are re-evaluated as a command, and it is blocked when an argument holds
           `$name`, `${`, `$'...'` or a backtick, or starts with an option, or holds a `$(...)` whose program is not
           `ssh-agent` (so `eval "$(ssh-agent -s)"` is the only allowed substitution form); an unquoted
           `eval $(...)` is always blocked (quote it);
         - a `sh -c` / `bash -c` payload that runs a `$(...)` or backtick substitution in command position;
         - the body of every `$(...)` and backtick substitution, evaluated as a command (joined across tokens);
           its OUTPUT is never analysed.
         A script-block opener is a `{` left unclosed in a token (not `${`, not a bare `{}`), or any `{` in the
         program word (brace expansion, e.g. `{git,push}`).
         Known over-blocks: `echo '$(git reset --hard)'` in single quotes (shlex drops the quote information),
         PowerShell hash literals `@{...}` next to a git/gh word, and a backtick escaped by a backslash inside quotes
         (`echo "\\`git push --force\\`"`): its body is still analysed (fail closed). Balanced braces in
         arguments (`rg git -g '*.{py,md}'`, `jq '{git: .a}'`, `xargs -I{} git status {}`) are allowed.
         Also over-blocked: inline `-m`/`--body` text whose backtick or `$(` body has an unbalanced quote (an
         apostrophe; use a heredoc or -F/--body-file), `pwsh script.ps1 -e foo` (the script's own `-e` is read as
         -EncodedCommand), the backtick form inside single quotes (like the `$(...)` one), and legitimate nesting
         deeper than 3 levels (fail closed).
         Evadable (not analysed): variable indirection (`$a="iex"; & $a ...`, `& $var`), `& (gcm Invoke-Exp*)`, `[scriptblock]::Create(...)`,
         `$ExecutionContext.InvokeCommand.InvokeScript(...)`, base64 payloads, wrappers such as `timeout`, `nice`,
         `xargs` in front of git, the output of a substitution (`$(echo git) push --force origin main`,
         `echo git` in backticks, `git push $(echo --force) origin main`, `git reset $(echo --hard)`,
         `bash <(echo git push -f origin main)`, and `bash -c "x=$(curl ...); $x"` outside command position),
         a closed single-token script block such as `& {git" reset --hard"}`, a whole block in one quoted
         string such as `echo '{ git push -f; }' | bash`, combined shell flags
         (`bash -xc "git push -f"`; only -c, -lc, -ic are recognised) and `git -c alias.x='!git push -f' x`.
         The destructive-command rules are not scoped to the project repo, so a scratch repo is blocked too.
         There is deliberately no bypass switch: if you need a blocked command, run it yourself in your own terminal.
"""
import codecs
import json
import os
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

DEFAULT_PROTECTED = ["main", "master", "develop"]
SHELLS = {"bash", "sh", "zsh", "dash", "pwsh", "powershell", "cmd"}
EVAL_CMDS = {"iex", "invoke-expression"}
WRAPPERS = {"sudo", "env", "command", "nohup", "time", "exec", "builtin"}
ENV_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
EVAL_MSG = "iex / Invoke-Expression runs a string the Gatekeeper cannot analyse and is blocked. Run the command directly, or run it yourself in your terminal."
ENC_MSG = "-EncodedCommand (-e, -ec, -enc) hides a base64 command the Gatekeeper cannot analyse and is blocked. Pass the command as text, or run it yourself in your terminal."
BLOCK_MSG = "A script block, Invoke-Command or Start-Process that mentions git or gh hides a command the Gatekeeper cannot analyse and is blocked. Run the git/gh command directly."
SUBST_MSG = "eval of an unresolved expansion ($name, ${...}, $'...' ANSI-C quoting or a backtick) runs a string the Gatekeeper cannot analyse and is blocked. Run the command directly."
EVAL_SUBST_MSG = "eval of a $(...) substitution runs the output of a command the Gatekeeper cannot analyse and is blocked (only ssh-agent is allowed). Run the command directly."
SHELL_SUBST_MSG = "A shell -c payload that runs a $(...) or backtick substitution in command position runs that command's output, which the Gatekeeper cannot analyse, and is blocked. Run the command directly."
EVAL_SUBST_OK = {"ssh-agent"}
EVAL_OPT_MSG = "eval with an option argument cannot be analysed and is blocked. Run the command directly."
RUNNERS = {"invoke-command", "icm", "start-process", "saps", "start"}
OPAQUE_RE = re.compile(r"\$(?!\()|`")
SHELL_SUBST_RE = re.compile(r"(?:^|[;&|(\n{])\s*(?:\$\(|`)")
BRACE_RE = re.compile(r"(?<!\$)\{|\}")
OPENER_RE = re.compile(r"(?<!\$)\{(?!\})")
WORD_SPLIT_RE = re.compile(r"[^\w.\\/-]+")
DASHES = "-/\u2013\u2014\u2015"
COMMIT_MAKERS = {"commit", "merge", "rebase", "cherry-pick", "revert", "am"}


@dataclass
class Ctx:
    cwd: str = "."
    protected: list = field(default_factory=lambda: list(DEFAULT_PROTECTED))
    expected_email: str = ""
    expected_name: str = ""
    branch_fn: Callable[[str], str] = lambda cwd: ""
    identity_fn: Callable[[str], tuple] = lambda cwd: ("", "")
    # Tokenization variant (see VARIANTS). Nested shells (bash -c, pwsh -c) keep the variant of the
    # outer command; evaluate_all tries every variant at the top level, so a nested shell is also
    # analysed under the other shell's rules.
    variant: str = "bash"


def base(tok: str) -> str:
    name = re.split(r"[\\/]", tok)[-1].lower()
    return name[:-4] if name.endswith(".exe") else name


def has_eval(tokens: list, substitution_only: bool = False) -> bool:
    # Word deny-list: each token is split on non-name characters so `$r=iex`, `{iex`, `|%{iex` match.
    # For git/gh only an eval word after `$(` or a backtick counts; plain words (`--grep iex`) stay allowed.
    for t in tokens:
        if substitution_only:
            cuts = [t.index(m) for m in ("$(", "`") if m in t]
            if not cuts:
                continue
            t = t[min(cuts) + 1:]
        if any(p and base(p) in EVAL_CMDS for p in WORD_SPLIT_RE.split(t)):
            return True
    return False


def mentions_git_gh(tokens: list) -> bool:
    return any(p and base(p) in ("git", "gh") for t in tokens for p in WORD_SPLIT_RE.split(t))


def subst_bodies(tok: str) -> list:
    """Bodies of `$(...)` (balanced; an unbalanced one takes the rest of the token) and of backtick pairs."""
    bodies, i = [], 0
    while True:
        i = tok.find("$(", i)
        if i < 0:
            break
        depth, j = 1, i + 2
        while j < len(tok) and depth:
            depth += {"(": 1, ")": -1}.get(tok[j], 0)
            j += 1
        bodies.append(tok[i + 2:j - 1 if depth == 0 else j])
        i = j
    return bodies + [b.rstrip("\\") for b in tok.split("`")[1::2]]


def unbalanced_brace(tok: str) -> bool:
    depth = 0
    for m in BRACE_RE.finditer(tok):
        depth = depth + 1 if m.group() == "{" else max(depth - 1, 0)
    return depth > 0


def is_encoded_flag(a: str) -> bool:
    s = a.lower().split(":")[0]
    return s[:1] in DASHES and len(s) > 1 and ("encodedcommand".startswith(s[1:]) or s[1:] == "ec")


def hides_encoded_pwsh(tokens: list) -> bool:
    # Runners and script blocks carry the powershell call as one string or a comma list, so every later
    # token is split on spaces and commas (quotes and brackets stripped) and tested for an encoded flag.
    for k, t in enumerate(tokens):
        if any(p and base(p) in ("pwsh", "powershell") for p in WORD_SPLIT_RE.split(t)):
            for u in tokens[k:]:
                if any(is_encoded_flag(x.strip("'\"(){};")) for x in re.split(r"[\s,]+", u)):
                    return True
    return False


def is_pwsh_command_flag(a: str) -> bool:
    s = a.lower().partition(":")[0]
    return s[:1] in DASHES and len(s) > 1 and "command".startswith(s[1:])


def has_encoded_command(args: list) -> bool:
    for a in args:
        if a.lower() in ("-f", "-file") or is_pwsh_command_flag(a):
            return False
        if is_encoded_flag(a):
            return True
    return False


def strip_heredocs(cmd: str) -> str:
    cmd = re.sub(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", r"\3", cmd, flags=re.S)
    return re.sub(r"@(['\"])[ \t]*\n.*?\n\1@", "", cmd, flags=re.S)


VARIANTS = ("bash", "pwsh", "pwsh-stripped")


_PUNCT_MASKED = "();|&<>"
_MASK_RE = {chr(0xE000 + i): c for i, c in enumerate(_PUNCT_MASKED)}
_MASK_OF = {c: m for m, c in _MASK_RE.items()}


def _unmask(tok: str) -> str:
    return "".join(_MASK_RE.get(c, c) for c in tok)


def is_masked_only(tok: str) -> bool:
    """True for a token that was only quoted separator or redirect characters (see tokenize mark_quoted)."""
    return bool(tok) and all(c in _MASK_RE for c in tok)


def _literalize_hashes(cmd: str, esc: str) -> str:
    # A "#" starts a comment only at the start or after unescaped whitespace or one of ;&|()<>; every other
    # "#" is literal (turned into NUL, restored later). In doubt, literal (fail closed).
    out = []
    for i, c in enumerate(cmd):
        if c != "#" or i == 0:
            out.append(c)
            continue
        prev = cmd[i - 1]
        escaped = False
        if esc:
            n, j = 0, i - 2
            while j >= 0 and cmd[j] == esc:
                n += 1
                j -= 1
            escaped = n % 2 == 1
        starts = (prev.isspace() or prev in ";&|()<>") and not escaped
        out.append(c if starts else "\x00")
    return "".join(out)


def _mask_quoted_punct(cmd: str, esc: str) -> str:
    # Replace ();|&<> inside quotes with private-use placeholders so a quoted separator is not a separator.
    out, state, i, n = [], None, 0, len(cmd)
    while i < n:
        c = cmd[i]
        if state == "'":
            if c == "'":
                state = None
                out.append(c)
            else:
                out.append(_MASK_OF.get(c, c))
        elif esc and c == esc and i + 1 < n:
            out.append(c)
            out.append(cmd[i + 1])
            i += 1
        elif state == '"':
            if c == '"':
                state = None
                out.append(c)
            else:
                out.append(_MASK_OF.get(c, c))
        elif c in "'\"":
            state = c
            out.append(c)
        else:
            out.append(c)
        i += 1
    return "".join(out)


def tokenize(cmd: str, variant: str = "bash", mark_quoted: bool = False) -> list:
    # Line continuations must be joined before newlines become " ; ", or a split command escapes analysis.
    # An unterminated quote raises ValueError here; the caller blocks on purpose (fail closed), even for
    # input a real shell might accept.
    cmd = strip_heredocs(cmd).replace("\r\n", "\n")
    pwsh = variant != "bash"
    joiner = "" if variant in ("bash", "pwsh-stripped") else " "
    cmd = re.sub("`\n" if pwsh else "\\\\\n", joiner, cmd)
    if variant == "pwsh-stripped":
        # PowerShell drops a backtick inside double quotes before the program sees the argument.
        cmd = re.sub("`(?=[^\n])", "", cmd)
    # Keep a real newline after the separator so a shlex "#" comment ends at the line break.
    cmd = cmd.replace("\n", " \n; \n")
    # PowerShell block-comment markers become separators, so the body and what follows are analysed as commands.
    cmd = cmd.replace("<#", " ; ").replace("#>", " ; ")
    # A "#" inside a word is literal in a shell, but shlex would treat it as a comment start.
    esc = {"bash": "\\", "pwsh": "`", "pwsh-stripped": ""}[variant]
    cmd = _literalize_hashes(cmd, esc)
    if mark_quoted:
        cmd = _mask_quoted_punct(cmd, esc)
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.escape = esc
    out = []
    for t in lex:
        t = t.replace("\x00", "#")
        if mark_quoted and any(c in _MASK_RE for c in t) and not all(c in _MASK_RE for c in t):
            t = _unmask(t)
        out.append(t)
    return out


def split_segments(tokens: list) -> list:
    segs, cur = [], []
    for t in tokens:
        if t and all(c in "();|&" for c in t):
            if cur:
                segs.append(cur)
            cur = []
        else:
            cur.append(t)
    if cur:
        segs.append(cur)
    return segs


def short_flags(args: list) -> str:
    return "".join(a[1:] for a in args if a.startswith("-") and not a.startswith("--"))


def eq(a: str, b: str) -> bool:
    return a.strip().lower() == b.strip().lower()


def push_targets(rest: list, ctx: Ctx, cwd: str) -> list:
    positional = [a for a in rest if not a.startswith("-")]
    refspecs = positional[1:]
    targets = []
    for r in refspecs:
        dst = r.lstrip("+").split(":")[-1]
        dst = dst.removeprefix("refs/heads/")
        if dst == "HEAD":
            dst = ctx.branch_fn(cwd)
        if dst:
            targets.append(dst)
    if not refspecs:
        cur = ctx.branch_fn(cwd)
        if cur:
            targets.append(cur)
    return targets


def check_identity(sub: str, rest: list, env: dict, dash_c: dict, ctx: Ctx, cwd: str) -> Optional[str]:
    if not (ctx.expected_email or ctx.expected_name):
        return None
    name, email = ctx.identity_fn(cwd)
    email = dash_c.get("user.email", email)
    name = dash_c.get("user.name", name)
    for var in ("GIT_AUTHOR_EMAIL", "GIT_COMMITTER_EMAIL"):
        email = env.get(var, email)
    for var in ("GIT_AUTHOR_NAME", "GIT_COMMITTER_NAME"):
        name = env.get(var, name)
    author_email = None
    for i, a in enumerate(rest):
        val = a.split("=", 1)[1] if a.startswith("--author=") else (rest[i + 1] if a == "--author" and i + 1 < len(rest) else None)
        if val:
            m = re.search(r"<([^>]+)>", val)
            if m:
                author_email = m.group(1)
    if ctx.expected_email and not eq(email, ctx.expected_email):
        return f"git {sub}: configured identity email is '{ctx.expected_email}' but this repo would use '{email}'. Fix with: git config --local user.email '{ctx.expected_email}'"
    if ctx.expected_name and not eq(name, ctx.expected_name):
        return f"git {sub}: configured identity name is '{ctx.expected_name}' but this repo would use '{name}'. Fix with: git config --local user.name '{ctx.expected_name}'"
    if ctx.expected_email and author_email and not eq(author_email, ctx.expected_email):
        return f"git {sub}: --author email '{author_email}' differs from the configured identity '{ctx.expected_email}'."
    return None


VALUE_OPTS = ("--git-dir", "--work-tree", "--namespace", "--super-prefix", "--config-env", "--attr-source")


def check_git(args: list, env: dict, ctx: Ctx) -> Optional[str]:
    cwd, dash_c, i = ctx.cwd, {}, 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-C" and i + 1 < len(args):
            cwd = os.path.normpath(os.path.join(cwd, args[i + 1]))
            i += 2
        elif args[i] in VALUE_OPTS and i + 1 < len(args):
            i += 2
        elif args[i] == "-c" and i + 1 < len(args):
            k, _, v = args[i + 1].partition("=")
            dash_c[k.lower()] = v
            i += 2
        else:
            i += 1
    if i >= len(args):
        return None
    sub, rest = args[i], args[i + 1:]
    flags = [a for a in rest if a.startswith("-")]
    flag_set = set(flags)
    sf = short_flags(rest)

    if sub in COMMIT_MAKERS:
        reason = check_identity(sub, rest, env, dash_c, ctx, cwd)
        if reason:
            return reason

    if sub == "config":
        words = [a for a in rest if not a.startswith("-")]
        if len(words) >= 2 and words[0] in ("user.email", "user.name"):
            want = ctx.expected_email if words[0] == "user.email" else ctx.expected_name
            if want and not eq(words[1], want):
                return f"git config {words[0]}: value '{words[1]}' differs from the configured identity '{want}'."
        return None

    if sub == "push":
        plain_force = bool({"-f", "--force"} & flag_set) or "f" in sf
        lease = any(a.startswith("--force-with-lease") or a == "--force-if-includes" for a in flags)
        plus_ref = any(a.startswith("+") for a in rest if not a.startswith("-"))
        deleting = bool({"-d", "--delete"} & flag_set) or any(
            a.startswith(":") for a in rest if not a.startswith("-")
        )
        targets = push_targets(rest, ctx, cwd)
        protected = [t for t in targets if t in ctx.protected]
        if plain_force or (plus_ref and not lease):
            return "A force push (--force, -f or a +refspec) is blocked. After a clean rebase of a feature branch use --force-with-lease."
        if (lease or plus_ref) and protected:
            return f"Forced push to protected branch '{protected[0]}' is blocked."
        if deleting and protected:
            return f"Deleting protected branch '{protected[0]}' on the remote is blocked."
        return None

    if sub == "reset" and "--hard" in flag_set:
        return "git reset --hard discards work irrecoverably. Commit it (on a new branch) or use a worktree instead."

    if sub == "clean":
        forced = "--force" in flag_set or "f" in sf
        dry = "--dry-run" in flag_set or "n" in sf
        if forced and not dry:
            return "git clean -f deletes untracked files irrecoverably. Preview with -n and delete specific paths yourself."

    if sub == "checkout":
        creating = bool({"-b", "-B", "--orphan"} & flag_set)
        discarding = ("--" in rest and rest.index("--") + 1 < len(rest)) or "." in rest or bool({"-f", "--force"} & flag_set)
        if discarding and not creating:
            return "git checkout <path> / . discards uncommitted changes irrecoverably. Use git switch for branches, commit first (on a new branch if needed) or use a worktree, or git restore --staged."

    if sub == "restore":
        staged_only = "--staged" in flag_set and not ({"--worktree", "-W"} & flag_set)
        if not staged_only:
            return "git restore on the working tree discards uncommitted changes irrecoverably. Only git restore --staged is allowed."

    if sub == "branch":
        force_delete = "-D" in rest or ("--delete" in flag_set or "d" in sf) and ("--force" in flag_set or "f" in sf)
        if force_delete:
            return "git branch -D force-deletes a branch that may be unmerged. Use -d, or delete it yourself."

    if sub == "stash" and rest[:1] not in (["list"], ["show"]):
        return "git stash hides work and is blocked. Commit it (on a new branch) or use a worktree. Only git stash list and git stash show are allowed."

    if sub == "filter-branch" or (sub == "reflog" and rest[:1] == ["expire"]) or (sub == "gc" and any(a.startswith("--prune") for a in flags)):
        return f"git {sub} rewrites or purges history and is blocked."

    return None


GH_VALUE_FLAGS = {"-r", "--repo", "--hostname"}
GRAPHQL_DESTRUCTIVE = re.compile(
    r"mergepullrequest|enablepullrequestautomerge|deleteref|closepullrequest|deleteissue|deletebranchprotectionrule"
)


def gh_words(args: list) -> list:
    """Non-flag words with the values of -R/--repo/--hostname (space, '=' and attached forms) removed."""
    words, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        low = a.lower()
        if low in GH_VALUE_FLAGS:
            skip = True
        elif low.startswith(("--repo=", "--hostname=")) or (a.startswith("-R") and len(a) > 2 and not a.startswith("--")):
            continue
        elif not a.startswith("-"):
            words.append(a)
    return words


def check_gh(args: list) -> Optional[str]:
    words = gh_words(args)
    joined = " ".join(args).lower()
    if words[:2] == ["pr", "merge"]:
        return "gh pr merge is blocked: a human merges. Never auto-merge."
    if words[:2] == ["repo", "delete"]:
        return "gh repo delete is blocked."
    if words[:2] == ["repo", "archive"]:
        return "gh repo archive is blocked."
    if words[:2] == ["issue", "delete"]:
        return "gh issue delete is blocked."
    if words[:2] == ["release", "delete"]:
        return "gh release delete is blocked."
    if words[:1] == ["auth"] and (
        words[1:2] in (["switch"], ["logout"], ["login"], ["refresh"], ["token"], ["setup-git"])
        or "--show-token" in args
        or (words[1:2] == ["status"] and "-t" in args)
    ):
        return f"gh auth {(words[1:2] or [''])[0]} touches credentials or the active account. Run it yourself in your terminal."
    if words[:1] == ["api"]:
        if re.search(r"-x\s*delete|--method[ =]delete", joined):
            return "gh api DELETE is blocked."
        if re.search(r"pulls/\d+/merge", joined):
            return "Merging a PR through gh api is blocked: a human merges."
        if words[1:2] and words[1].lstrip("/").lower() == "graphql" and GRAPHQL_DESTRUCTIVE.search(joined):
            return "A destructive gh api graphql mutation (merge/auto-merge/delete/close) is blocked."
    return None


def eval_subst_unsafe(args: list, ctx: Ctx) -> bool:
    for a in args:
        if "$(" not in a:
            continue
        for body in subst_bodies(a):
            for seg in split_segments(tokenize(body, ctx.variant)):
                k = 0
                while k < len(seg) and (ENV_RE.match(seg[k]) or seg[k].lower() in WRAPPERS):
                    k += 1
                if k >= len(seg) or base(seg[k]) not in EVAL_SUBST_OK:
                    return True
    return False


def check_hidden(seg: list, i: int, prog: str, args: list, ctx: Ctx, depth: int) -> Optional[str]:
    for t in seg:
        for body in subst_bodies(t):
            reason = evaluate(body, ctx, depth + 1)
            if reason:
                return reason
    if prog in ("pwsh", "powershell") and has_encoded_command(args):
        return ENC_MSG
    opener = prog not in ("git", "gh") and (bool(OPENER_RE.search(seg[i])) or any(unbalanced_brace(t) for t in seg[i:]))
    if (prog in RUNNERS or opener) and hides_encoded_pwsh(seg[i:]):
        return ENC_MSG
    if prog == "eval":
        if args[:1] == ["--"]:
            args = args[1:]
        if args[:1] and args[0].startswith("-"):
            return EVAL_OPT_MSG
        if any(a.endswith("$") for a in args):
            return EVAL_SUBST_MSG
        if any(OPAQUE_RE.search(a) for a in args):
            return SUBST_MSG
        if eval_subst_unsafe(args, ctx):
            return EVAL_SUBST_MSG
        return evaluate(" ".join(args), ctx, depth + 1)
    if mentions_git_gh(seg[i:]) and (prog in RUNNERS or opener):
        return BLOCK_MSG
    return None


def check_segment(seg: list, ctx: Ctx, depth: int) -> Optional[str]:
    i, env = 0, {}
    while i < len(seg) and (ENV_RE.match(seg[i]) or seg[i].lower() in WRAPPERS):
        if ENV_RE.match(seg[i]):
            k, _, v = seg[i].partition("=")
            env[k] = v
        i += 1
    env_eval = has_eval([t for t in seg[:i] if ENV_RE.match(t)], substitution_only=True)
    for body in subst_bodies(" ".join(seg)):
        reason = evaluate(body, ctx, depth + 1)
        if reason:
            return reason
    if i >= len(seg):
        return EVAL_MSG if env_eval else None
    prog, args = base(seg[i]), seg[i + 1:]
    if env_eval or has_eval(seg[i:], substitution_only=prog in ("git", "gh")):
        return EVAL_MSG
    reason = check_hidden(seg, i, prog, args, ctx, depth)
    if reason:
        return reason
    if prog in SHELLS:
        for j, a in enumerate(args):
            is_cmd = a.lower() in ("-c", "-lc", "-ic", "-command", "/c") or (prog in ("pwsh", "powershell") and is_pwsh_command_flag(a))
            if is_cmd and prog in ("pwsh", "powershell") and ":" in a:
                inner = " ".join([a.partition(":")[2]] + args[j + 1:])
                if SHELL_SUBST_RE.search(inner):
                    return SHELL_SUBST_MSG
                return evaluate(inner, ctx, depth + 1)
            if is_cmd and j + 1 < len(args):
                inner = " ".join(args[j + 1:]) if prog in ("pwsh", "powershell", "cmd") else args[j + 1]
                if SHELL_SUBST_RE.search(inner):
                    return SHELL_SUBST_MSG
                return evaluate(inner, ctx, depth + 1)
        return None
    if prog == "git":
        return check_git(args, env, ctx)
    if prog == "gh":
        return check_gh(args)
    return None


def evaluate(command: str, ctx: Ctx, depth: int = 0) -> Optional[str]:
    if depth > 3:
        return "shell nesting too deep to analyse."
    for seg in split_segments(tokenize(command, ctx.variant)):
        reason = check_segment(seg, ctx, depth)
        if reason:
            return reason
    return None


def evaluate_all(command: str, ctx: Ctx, primary: tuple = VARIANTS) -> Optional[str]:
    """Block if any tokenization variant blocks; an error in a primary variant also blocks.

    Commands unparseable under the tool's own shell syntax are blocked, even ones that would
    merely be a shell syntax error (e.g. `echo it's`): that is the price of failing closed.
    """
    error = None
    for v in VARIANTS:
        try:
            reason = evaluate(command, replace(ctx, variant=v))
        except Exception as e:  # noqa: BLE001
            if v in primary:
                error = error or e
            continue
        if reason:
            return reason
    if error:
        raise error
    return None


def _git(cwd: str, *a: str) -> str:
    try:
        r = subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def build_ctx(cwd: str) -> Ctx:
    import config_resolver

    try:
        cfg = config_resolver.load()
    except (OSError, ValueError):
        cfg = {}
    ident = config_resolver.get(cfg, "git.identity", {}) or {}
    return Ctx(
        cwd=cwd,
        protected=config_resolver.get(cfg, "git.protected_branches", DEFAULT_PROTECTED) or DEFAULT_PROTECTED,
        expected_email=ident.get("email", ""),
        expected_name=ident.get("name", ""),
        branch_fn=lambda d: _git(d, "rev-parse", "--abbrev-ref", "HEAD"),
        identity_fn=lambda d: (_git(d, "config", "user.name"), _git(d, "config", "user.email")),
    )


def decode_hook_input(raw: bytes) -> str:
    if raw.startswith((codecs.BOM_UTF32_LE, codecs.BOM_UTF32_BE)):
        return raw.decode("utf-32", errors="replace")
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


def _main() -> int:
    try:
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    try:
        raw = sys.stdin.buffer.read()
    except (AttributeError, OSError) as e:
        print(f"Blocked by Kingdom Code Gatekeeper: could not read hook input ({e}).", file=sys.stderr)
        return 2
    raw_text = decode_hook_input(raw)
    try:
        data = json.loads(raw_text)
    except ValueError as e:
        print(f"Blocked by Kingdom Code Gatekeeper: invalid hook JSON ({e}).", file=sys.stderr)
        return 2
    if not isinstance(data, dict):
        print("Blocked by Kingdom Code Gatekeeper: hook input must be a JSON object.", file=sys.stderr)
        return 2
    tool_input = data.get("tool_input")
    if not isinstance(tool_input, dict):
        print("Blocked by Kingdom Code Gatekeeper: tool_input must be a JSON object.", file=sys.stderr)
        return 2
    # If the hook matcher is ever widened beyond Bash|PowerShell, tools without a "command" would all be
    # blocked by this check.
    command = tool_input.get("command")
    if not isinstance(command, str) or not command.strip():
        print("Blocked by Kingdom Code Gatekeeper: tool_input.command must be a non-empty string.", file=sys.stderr)
        return 2
    if "\x00" in command:
        print("Blocked by Kingdom Code Gatekeeper: command contains a NUL character.", file=sys.stderr)
        return 2
    cwd = data.get("cwd")
    if cwd is not None and not isinstance(cwd, str):
        print("Blocked by Kingdom Code Gatekeeper: cwd must be a string.", file=sys.stderr)
        return 2
    cwd = cwd or os.getcwd()
    try:
        tool = str(data.get("tool_name") or "").lower()
        primary = {"powershell": ("pwsh",), "bash": ("bash",)}.get(tool, VARIANTS)
        reason = evaluate_all(command, build_ctx(cwd), primary)
    except Exception as e:  # noqa: BLE001 - a guard bug must not silently allow the worst cases
        print(f"Blocked by Kingdom Code Gatekeeper: command analysis failed ({e}).", file=sys.stderr)
        return 2
    if reason:
        print(f"Blocked by Kingdom Code Gatekeeper: {reason}", file=sys.stderr)
        return 2
    return 0


def main() -> int:
    """Fail closed on anything, including RecursionError and KeyboardInterrupt; only exit 2 blocks."""
    try:
        return _main()
    except BaseException as e:  # noqa: BLE001
        try:
            print(f"Blocked by Kingdom Code Gatekeeper: internal error ({type(e).__name__}: {e}).", file=sys.stderr)
        except BaseException:  # noqa: BLE001
            pass
        return 2


if __name__ == "__main__":
    sys.exit(main())
