#!/usr/bin/env python3
"""Deterministic helpers for the retrospective skill (stdlib only, read-only).

Subcommands (all print JSON or a violation list; nothing here writes outside stdout):
  pending --comments <file|-> [--author L ...]
                                   latest retro comment's Pending items (input: `gh issue view --json comments`);
                                   --author counts only comments written by that login
  lint --body-file F|- [--max-chars N] [--conclave] [--footer-tag TAG]
                                   check a drafted retro comment against the contract (--footer-tag: the AI footer)
  transcripts --issue N [...]      redacted digests of local session transcripts (never message text);
                                   a session must sit under a --repo-path (repeatable) or match --branch
  order --children F|-               merge order for a Conclave's child PRs

Exit codes: 0 ok, 1 lint violations, 2 bad input, 3 retro marker found but Pending block malformed,
4 dependency cycle among children.
"""
import argparse
import heapq
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

MARKER_PREFIX = "<!-- kingdom-retro v1 "
MARKER_RE = re.compile(
    r"^<!-- kingdom-retro v1 run=(\d+) issue=(\d+) status=(open|clean) at=(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z) -->$")
PENDING_OPEN = "<!-- kingdom-retro:pending -->"
PENDING_CLOSE = "<!-- /kingdom-retro:pending -->"
ITEM_RE = re.compile(r"^- \[( |x)\] (HARD|SOFT) ([a-z]\d+) (\S+) \| (.+)$")

HARD_KINDS = ("pr-merged", "threads-resolved", "checks-green", "criteria-done", "child-merged", "manual")
SOFT_KINDS = ("follow-up", "lesson", "cleanup")
KINDS = HARD_KINDS + SOFT_KINDS
ARG_KINDS = ("pr-merged", "threads-resolved", "checks-green", "child-merged")
SOFT_ID_LETTER = {"follow-up": "f", "lesson": "l", "cleanup": "c"}

HEADINGS = ["Executive Summary", "What went well", "What was painful", "What was surprising",
            "Session notes", "Conclave roll-up", "Follow-up actions", "Pending"]
CONCLAVE_HEADING = "Conclave roll-up"
DEFAULT_MAX_CHARS = 20000
SUMMARY_MAX_LINES = 4
SECTION_MAX_BULLETS = 5

# url-credentials and email patterns: anchored at the start of a character run (lookbehind) so a failed search is
# linear instead of quadratic. The lookaheads in *_BODY reproduce the former word-boundary start condition and
# _sub_runs/_keep_prefix redact from the position the former pattern began. No bounded quantifiers: a long local
# part or scheme must still be redacted.
_URL_ANCHOR = r"(?<![A-Za-z0-9+.-])"
_URL_BODY = (r"(?=(?<!\w)[A-Za-z]|[A-Za-z0-9+.-]*?[+.-][A-Za-z])"
             r"([A-Za-z0-9+.-]+)(://[^\s/:@]+:[^\s/@]+@)")
_EMAIL_ANCHOR = r"(?<![A-Za-z0-9._%+-])"
_EMAIL_BODY = (r"(?!(?<=\w)[A-Za-z0-9_]*(?![A-Za-z0-9._%+-])|(?<!\w)[.%+-]*(?![A-Za-z0-9._%+-]))"
               r"([A-Za-z0-9._%+-]+)(@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+\b)")

SECRET_PATTERNS = [
    ("token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})")),
    ("token", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}")),
    ("token", re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{8,}")),
    ("token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{8,}")),
    ("token", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{12,}\b")),
    ("token", re.compile(r"\bAIza[0-9A-Za-z_-]{20,}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+")),
    ("bearer credential", re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]{8,}", re.I)),
    ("password assignment", re.compile(
        r"""(?<![A-Za-z0-9_])[A-Za-z0-9_]*(?:token|secret|passw(?:or)?d|api_?key)["']?\s*[=:]\s*["']?\S+""", re.I)),
    ("authorization header", re.compile(r"\bAuthorization\s*:\s*(?:Basic|Bearer)\s+\S+", re.I)),
    ("url credentials", re.compile(_URL_ANCHOR + _URL_BODY)),
    ("token", re.compile(r"\bnpm_[A-Za-z0-9]{30,}")),
    ("token", re.compile(r"\bglpat-[A-Za-z0-9_-]{16,}")),
    ("private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?:.*?-----END [A-Z ]*PRIVATE KEY-----|.*)", re.S)),
    ("email address", re.compile(_EMAIL_ANCHOR + _EMAIL_BODY)),
]
# A home-directory path only counts at a token start (start of text, whitespace, quote, bracket, '=' or ',');
# `app/Users/x.py` and `https://host/home/x` have a path character before the match and are ignored.
# A TRAILING run of closing brackets (`)`, `]`, `>`, `}`), plus any sentence punctuation after it, is kept out of the
# redaction (`(see /home/x/a.py)` keeps its `)`), while a bracket inside the path (`/home/me/proj(1)/f`) does not end it.
_TOKEN_START = r"(?<![^\s\"'`(\[<=,])"
HOME_PATTERNS = [
    re.compile(_TOKEN_START + r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s\"'`)\]>}][^\s\"'`]*", re.I),
    re.compile(_TOKEN_START + r"/(?:home|Users)/[^/\s\"'`)\]>}][^\s\"'`]*"),
]
_CLOSERS = ")]>}"
_TAIL_PUNCT = ",.;:!?"


def _home_repl(m):
    """Replace a home path with `~`, keeping a trailing run of closing brackets (and following punctuation)."""
    body = m.group(0)
    end = len(body)
    while end and body[end - 1] in _TAIL_PUNCT:
        end -= 1
    close = end
    while close and body[close - 1] in _CLOSERS:
        close -= 1
    return "~" + (body[close:] if close < end else "")


_BOUNDARY = re.compile(r"\b")


def _keep_prefix(letter_start: bool):
    """Replacement for the run-anchored (linear-time) url/email patterns: redact from the first word boundary of the
    leading run, exactly where the former word-boundary-prefixed pattern began, so the text before it is kept."""
    def repl(m):
        text = m.string
        for i in range(m.start(1), m.end(1)):
            if _BOUNDARY.match(text, i) and (not letter_start or text[i].isascii() and text[i].isalpha()):
                return text[m.start():i] + "[redacted]"
        return m.group(0)
    return repl


_RUN_PATTERNS = {"url credentials": (re.compile(_URL_BODY), _keep_prefix(True)),
                 "email address": (re.compile(_EMAIL_BODY), _keep_prefix(False))}


def _sub_runs(anchored, cont, repl, text: str) -> str:
    """Substitute like the former unanchored pattern: after a match the rest of its character run is tried as one
    run start (cont, no lookbehind), then the next run-anchored match is searched."""
    out, last, pos, after_match = [], 0, 0, False
    while True:
        m = cont.match(text, pos) if after_match else None
        if m is None:
            m = anchored.search(text, pos)
            if m is None:
                break
        out.append(text[last:m.start()])
        out.append(repl(m))
        last = pos = m.end()
        after_match = True
    out.append(text[last:])
    return "".join(out)


def redact(text: str) -> str:
    home = str(Path.home())
    for variant in {home, home.replace("\\", "/")}:
        if len(variant) > 3:
            text = text.replace(variant, "~")
    for label, pat in SECRET_PATTERNS:
        if label in _RUN_PATTERNS:
            cont, repl = _RUN_PATTERNS[label]
            text = _sub_runs(pat, cont, repl, text)
        else:
            text = pat.sub("[redacted]", text)
    for pat in HOME_PATTERNS:
        text = pat.sub(_home_repl, text)
    return text


def emit(obj) -> None:
    sys.stdout.write(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def fail(msg: str, code: int) -> int:
    print(msg, file=sys.stderr)
    return code


def read_text(spec: str) -> str:
    if spec == "-":
        return sys.stdin.buffer.read().decode("utf-8-sig")
    return Path(spec).read_text(encoding="utf-8-sig")


# --- pending ---------------------------------------------------------------------------------------

class PendingError(ValueError):
    pass


def split_kind(token: str):
    name, _, arg = token.partition(":")
    if name not in KINDS:
        raise ValueError(f"invalid kind '{token}'")
    if name in ARG_KINDS and not (arg.isdigit() and arg):
        raise ValueError(f"kind '{name}' needs a numeric argument ('{token}')")
    if name not in ARG_KINDS and arg:
        raise ValueError(f"kind '{name}' takes no argument ('{token}')")
    return name, arg


def parse_pending(body: str):
    """Return (items, problems) for the Pending block of a retro body."""
    lines = body.splitlines()
    problems, items = [], []
    starts = [i for i, ln in enumerate(lines) if ln.strip() == PENDING_OPEN]
    ends = [i for i, ln in enumerate(lines) if ln.strip() == PENDING_CLOSE]
    if len(starts) != 1:
        return items, [f"expected exactly one '{PENDING_OPEN}' line, found {len(starts)}"]
    if len(ends) != 1 or ends[0] < starts[0]:
        return items, [f"missing or misplaced terminator '{PENDING_CLOSE}'"]
    seen = set()
    for ln in lines[starts[0] + 1: ends[0]]:
        if not ln.strip():
            continue
        m = ITEM_RE.match(ln.rstrip())
        if not m:
            problems.append(f"item does not match the grammar: {ln.strip()[:70]}")
            continue
        done, sev, iid, kind_tok, text = m.groups()
        try:
            kind, arg = split_kind(kind_tok)
        except ValueError as e:
            problems.append(f"{iid}: {e}")
            continue
        if iid in seen:
            problems.append(f"duplicate id {iid}")
        seen.add(iid)
        if sev == "HARD":
            if kind in SOFT_KINDS:
                problems.append(f"{iid}: HARD item uses SOFT-only kind '{kind}'")
            if not iid.startswith("p"):
                problems.append(f"{iid}: HARD ids must start with 'p'")
        else:
            if kind in HARD_KINDS:
                problems.append(f"{iid}: SOFT item uses HARD-capable kind '{kind}'")
            if iid[0] not in SOFT_ID_LETTER.values():
                problems.append(f"{iid}: SOFT ids must start with f, l or c")
            elif kind in SOFT_ID_LETTER and iid[0] != SOFT_ID_LETTER[kind]:
                problems.append(f"{iid}: id letter does not match kind '{kind}'")
        items.append({"id": iid, "severity": sev, "done": done == "x", "kind": kind, "arg": arg, "text": text})
    return items, problems


def comment_login(c: dict) -> str:
    """Lower-cased author login of a comment (gh `author.login` or REST `user.login`), or "" when absent."""
    for key in ("author", "user"):
        who = c.get(key)
        if isinstance(who, dict) and isinstance(who.get("login"), str):
            return who["login"].lower()
    return ""


def cmd_pending(args) -> int:
    try:
        data = json.loads(read_text(args.comments))
    except (OSError, ValueError) as e:
        return fail(f"cannot read comments: {e}", 2)
    comments = data.get("comments") if isinstance(data, dict) else data
    if not isinstance(comments, list):
        return fail("input must be a list of comments or an object with a 'comments' list", 2)
    authors = {a.lower() for a in (args.author or [])}
    best = None
    for idx, c in enumerate(comments):
        body = c.get("body") if isinstance(c, dict) else None
        if not isinstance(body, str) or not body.lstrip().startswith(MARKER_PREFIX):
            continue
        if authors and comment_login(c) not in authors:
            continue
        key = (str(c.get("createdAt") or ""), idx)
        if best is None or key >= best[0]:
            best = (key, c)
    if best is None:
        emit({"found": False})
        return 0
    c = best[1]
    body = c["body"].lstrip()
    m = MARKER_RE.match(body.splitlines()[0].strip())
    items, problems = parse_pending(body)
    if not m:
        problems.insert(0, "marker line is malformed")
    if problems:
        return fail("retro comment %s is unparsable: %s" % (c.get("url", "<no url>"), "; ".join(problems)), 3)
    emit({"found": True, "run": int(m.group(1)), "issue": int(m.group(2)), "status": m.group(3),
          "url": c.get("url"), "at": m.group(4), "items": items})
    return 0


# --- lint ------------------------------------------------------------------------------------------

FOOTER_SENTENCE = "authored with Claude; reviewed by the King before posting"


def lint_body(body: str, max_chars: int = DEFAULT_MAX_CHARS, conclave: bool = False,
              footer_tag: str | None = None) -> list:
    v = []
    lines = body.splitlines()
    if len(body) > max_chars:
        v.append(f"body is {len(body)} chars, over the {max_chars} cap")
    first = lines[0] if lines else ""
    m = MARKER_RE.match(first)
    marker_issue = status = None
    if not first.startswith(MARKER_PREFIX):
        v.append("the marker must be the FIRST line of the body")
    elif not m:
        v.append("marker line is malformed (needs v1, run=<n>, issue=<n>, status=open|clean, at=<UTC ISO-8601 Z>)")
    else:
        if int(m.group(1)) < 1:
            v.append("marker run must be >= 1")
        marker_issue, status = m.group(2), m.group(3)
    if any(ln.strip().startswith(("```", "~~~")) for ln in lines):
        v.append("fenced blocks are not allowed (no log or transcript blocks)")
    for label, pat in SECRET_PATTERNS:
        if pat.search(body):
            v.append(f"secret-shaped string found ({label})")
    if any(p.search(body) for p in HOME_PATTERNS):
        v.append("home-directory path found")
    title = [ln for ln in lines if ln.startswith("## ")]
    if len(title) != 1 or not re.match(r"^## Retrospective: #\d+ \S", title[0]):
        v.append("expected exactly one '## Retrospective: #<n> <title>' heading")
    elif marker_issue and not title[0].startswith(f"## Retrospective: #{marker_issue} "):
        v.append("title issue number differs from the marker issue")
    heads = [(i, ln[4:].strip()) for i, ln in enumerate(lines) if ln.startswith("### ")]
    names = [h for _, h in heads]
    expected = [h for h in HEADINGS if conclave or h != CONCLAVE_HEADING]
    if CONCLAVE_HEADING in names and not conclave:
        v.append(f"'{CONCLAVE_HEADING}' section present but this is not Conclave mode")
    if conclave and CONCLAVE_HEADING not in names:
        v.append(f"'{CONCLAVE_HEADING}' section missing in Conclave mode")
    for h in expected:
        if h not in names:
            v.append(f"missing heading '### {h}'")
    for h in names:
        if h not in HEADINGS:
            v.append(f"unexpected heading '### {h}'")
    present = [h for h in names if h in expected]
    if [h for h in expected if h in names] != present:
        v.append("headings are out of order (expected: " + ", ".join(expected) + ")")
    if len(set(names)) != len(names):
        v.append("duplicate headings")

    def section(name):
        for n, (i, h) in enumerate(heads):
            if h == name:
                end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
                return [ln for ln in lines[i + 1: end]]
        return None

    summary = section("Executive Summary")
    if summary is not None:
        count = len([ln for ln in summary if ln.strip()])
        if count > SUMMARY_MAX_LINES:
            v.append(f"Executive Summary has {count} non-empty lines (max {SUMMARY_MAX_LINES})")
    for h in HEADINGS:
        if h in ("Executive Summary", "Pending", CONCLAVE_HEADING):
            continue
        sec = section(h)
        if sec is not None:
            bullets = len([ln for ln in sec if re.match(r"^\s*(?:[-*]|\d+\.)\s", ln)])
            if bullets > SECTION_MAX_BULLETS:
                v.append(f"'{h}' has {bullets} bullets (max {SECTION_MAX_BULLETS})")
    if PENDING_OPEN in body or PENDING_CLOSE in body or "Pending" in names:
        items, problems = parse_pending(body)
        v.extend(problems)
        if not problems:
            unchecked = any(i["severity"] == "HARD" and not i["done"] for i in items)
            if status == "clean" and unchecked:
                v.append("status=clean but an unchecked HARD item remains")
            if status == "open" and not unchecked:
                v.append("status=open but no unchecked HARD item remains")
        pend = section("Pending")
        if pend is not None and not any(ln.strip() == PENDING_OPEN for ln in pend):
            v.append("the pending block must sit directly under '### Pending'")
    else:
        v.append("pending block is missing")
    if footer_tag is not None:
        tail = [ln.strip() for ln in lines if ln.strip()]
        want = f"{footer_tag} {FOOTER_SENTENCE}".strip()
        if not tail or tail[-1] != want:
            v.append(f"the last line must be the AI footer: {want}")
    return v


def cmd_lint(args) -> int:
    try:
        body = read_text(args.body_file)
    except (OSError, ValueError) as e:
        return fail(f"cannot read body: {e}", 2)
    violations = lint_body(body, args.max_chars, args.conclave, args.footer_tag)
    if violations:
        print("FAIL")
        for x in violations:
            print(" -", x)
        return 1
    print("OK: retro body conforms")
    return 0


# --- transcripts -----------------------------------------------------------------------------------

def resolve_root(explicit: str | None) -> Path:
    if explicit:
        return Path(explicit)
    try:
        import config_resolver
        val = config_resolver.get(config_resolver.load(), "retro.transcripts_root", "")
        if isinstance(val, str) and val.strip():
            return Path(val).expanduser()
    except (OSError, ValueError, ImportError):
        pass
    env = os.environ.get("CLAUDE_CONFIG_DIR")
    if env:
        return Path(env) / "projects"
    return Path.home() / ".claude" / "projects"


def parse_iso(text: str):
    try:
        dt = datetime.fromisoformat(text.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


PROTECTED_BRANCHES = ("main", "master", "develop")
HARNESS_PREFIXES = ("<system-reminder>", "<command-", "<local-command", "<tool_use_error>", "<tool_result")


def norm_path(p: str) -> str:
    return os.path.normcase(os.path.abspath(p)).rstrip("\\/")


def under(child: str, parent: str) -> bool:
    c, p = norm_path(child), norm_path(parent)
    return c == p or c.startswith(p + os.sep)


def block_texts(content):
    """Yield user-visible text pieces of a message `content` (string or block list); tool blocks yield nothing."""
    if isinstance(content, str):
        yield content
    elif isinstance(content, list):
        for b in content:
            if isinstance(b, str):
                yield b
            elif isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                yield b["text"]


def digest_session(path: Path, issue: int, branch: str | None, repo_paths: list) -> dict | None:
    sid, stamps, branches, cwd_hit = None, [], set(), False
    tools, errors, count = {}, 0, 0
    prompts, mentions = [], False
    num = re.compile(rf"#{issue}(?!\d)")
    if branch in PROTECTED_BRANCHES:
        branch = None
    with path.open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if not isinstance(rec, dict):
                continue
            sid = sid or (rec.get("sessionId") if isinstance(rec.get("sessionId"), str) else None)
            ts = rec.get("timestamp")
            if isinstance(ts, str):
                stamps.append(ts)
            if isinstance(rec.get("gitBranch"), str) and rec["gitBranch"]:
                branches.add(rec["gitBranch"])
            if isinstance(rec.get("cwd"), str) and any(under(rec["cwd"], rp) for rp in repo_paths):
                cwd_hit = True
            msg = rec.get("message")
            if rec.get("type") not in ("user", "assistant") or not isinstance(msg, dict):
                continue
            count += 1
            content = msg.get("content")
            texts = list(block_texts(content))
            if any(num.search(t) or (branch and branch in t) for t in texts):
                mentions = True
            if isinstance(content, list):
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get("type") == "tool_use" and isinstance(b.get("name"), str):
                        tools[b["name"]] = tools.get(b["name"], 0) + 1
                    elif b.get("type") == "tool_result" and b.get("is_error") is True:
                        errors += 1
            if rec["type"] == "user" and msg.get("role") == "user" and not rec.get("isSidechain") and len(prompts) < 5:
                joined = " ".join(" ".join(texts).split())
                if joined and not joined.startswith(HARNESS_PREFIXES):
                    prompts.append(redact(joined)[:160])
    matched = []
    if cwd_hit:
        matched.append("cwd")
    if branch and branch in branches:
        matched.append("branch")
    if not matched:
        return None
    if mentions:
        matched.append("mention")
    return {"session": (sid or path.stem)[:8], "start": min(stamps) if stamps else None,
            "end": max(stamps) if stamps else None, "messages": count, "tool_calls": dict(sorted(tools.items())),
            "tool_errors": errors, "branches": sorted(branches), "matched_on": matched, "first_prompts": prompts}


def cmd_transcripts(args) -> int:
    root = resolve_root(args.root)
    if not root.is_dir():
        emit({"sessions": [], "note": "transcripts root not found; nothing swept"})
        return 0
    since = parse_iso(args.since) if args.since else None
    if args.since and since is None:
        return fail("--since must be ISO-8601", 2)
    repo_paths = args.repo_path or [os.getcwd()]
    files = {p for p in [*root.glob("*.jsonl"), *root.glob("*/*.jsonl")] if p.is_file()}
    notes, found = [], []
    for p in sorted(files):
        st = p.stat()
        if since and datetime.fromtimestamp(st.st_mtime, timezone.utc) < since:
            continue
        if st.st_size > args.max_bytes:
            notes.append(f"skipped {p.name}: over the {args.max_bytes}-byte cap")
            continue
        try:
            d = digest_session(p, args.issue, args.branch, repo_paths)
        except OSError as e:
            notes.append(f"skipped {p.name}: {e.__class__.__name__}")
            continue
        if d:
            found.append((st.st_mtime, d))
    found.sort(key=lambda t: t[0], reverse=True)
    if len(found) > args.max_sessions:
        notes.append(f"{len(found) - args.max_sessions} older matching sessions omitted (cap {args.max_sessions})")
    out = {"sessions": [d for _, d in found[: args.max_sessions]]}
    if notes:
        out["note"] = "; ".join(notes)
    emit(out)
    return 0


# --- order -----------------------------------------------------------------------------------------

def cmd_order(args) -> int:
    try:
        data = json.loads(read_text(args.children))
    except (OSError, ValueError) as e:
        return fail(f"cannot read children: {e}", 2)
    children = data.get("children") if isinstance(data, dict) else data
    if not isinstance(children, list) or not all(isinstance(c, dict) for c in children):
        return fail("children must be a list of objects", 2)
    warnings, nodes = [], {}
    by_issue = {c.get("issue"): c for c in children}
    for c in children:
        pr, state = c.get("pr"), str(c.get("state") or "").lower()
        if pr is None:
            warnings.append(f"issue #{c.get('issue')} has no PR; not ordered")
        elif state == "closed":
            warnings.append(f"PR #{pr} (issue #{c.get('issue')}) is closed without merging; not ordered")
        elif state != "merged":
            nodes[pr] = c
    heads = {c.get("head"): pr for pr, c in nodes.items() if c.get("head")}
    deps = {pr: {} for pr in nodes}
    for pr, c in nodes.items():
        base = c.get("base")
        if base in heads and heads[base] != pr:
            deps[pr][heads[base]] = f"stacked on PR #{heads[base]}"
        for m in c.get("blocked_by") or []:
            dep = by_issue.get(m)
            if dep is None or str(dep.get("state") or "").lower() == "merged":
                continue
            if dep.get("pr") in nodes and dep["pr"] != pr:
                deps[pr].setdefault(dep["pr"], f"blocked by #{m}")
            else:
                warnings.append(f"PR #{pr} is blocked by #{m}, which has no mergeable PR")
    prios = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}

    def key(pr):
        return (prios.get(str(nodes[pr].get("priority")), 9), pr)

    pending = {pr: set(d) for pr, d in deps.items()}
    heap = [key(pr) + (pr,) for pr, d in pending.items() if not d]
    heapq.heapify(heap)
    order = []
    while heap:
        pr = heapq.heappop(heap)[2]
        c = nodes[pr]
        why = "; ".join(deps[pr].values()) or f"no dependencies, priority {c.get('priority') or 'unset'}"
        order.append({"pr": pr, "issue": c.get("issue"), "why": why})
        for other, d in pending.items():
            if pr in d:
                d.discard(pr)
                if not d and other not in {o["pr"] for o in order}:
                    heapq.heappush(heap, key(other) + (other,))
    if len(order) != len(nodes):
        stuck = sorted(set(nodes) - {o["pr"] for o in order})
        return fail("dependency cycle among PRs: " + ", ".join(f"#{p}" for p in stuck), 4)
    prs = sorted(nodes)
    for i, a in enumerate(prs):
        for b in prs[i + 1:]:
            both = sorted(set(nodes[a].get("files") or []) & set(nodes[b].get("files") or []))
            if both:
                warnings.append(f"PR #{a} and PR #{b} both touch {', '.join(both[:3])}"
                                + (f" (+{len(both) - 3} more)" if len(both) > 3 else ""))
    emit({"order": order, "warnings": warnings})
    return 0


# --- cli -------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pending")
    p.add_argument("--comments", required=True)
    p.add_argument("--author", action="append",
                   help="only count retro comments written by this login (repeatable; default: any author)")
    p.set_defaults(fn=cmd_pending)
    p = sub.add_parser("lint")
    p.add_argument("--body-file", required=True, help="path, or - for stdin")
    p.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    p.add_argument("--conclave", action="store_true")
    p.add_argument("--footer-tag", help="require the AI footer: this tag (git.attribution.ai_tag) plus the fixed sentence, as the last line")
    p.set_defaults(fn=cmd_lint)
    p = sub.add_parser("transcripts")
    p.add_argument("--issue", type=int, required=True)
    p.add_argument("--branch")
    p.add_argument("--since")
    p.add_argument("--repo-path", action="append",
                   help="repo root; repeat for each worktree path")
    p.add_argument("--root")
    p.add_argument("--max-sessions", type=int, default=10)
    p.add_argument("--max-bytes", type=int, default=20_000_000)
    p.set_defaults(fn=cmd_transcripts)
    p = sub.add_parser("order")
    p.add_argument("--children", required=True, help="path, or - for stdin")
    p.set_defaults(fn=cmd_order)
    return ap


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
