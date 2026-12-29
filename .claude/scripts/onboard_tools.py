#!/usr/bin/env python3
"""Deterministic helpers for the onboard skill (stdlib only).

Subcommands:
  propose --input F|-                          read-only: turn the inspect outputs (gh auth status, git user, repo)
                                               into at most four questions with fixed option labels
  write-config --patch F|- [--apply --expect-hash H] [--mode normal|semi-unattended]
                                               dry run by default; --apply writes ONLY kingdom.config.local.json
                                               at the config root, atomically, after the hash gate. Only the keys
                                               in ONBOARD_KEYS are accepted. --apply with --mode semi-unattended
                                               is refused (exit 7); a dry run is still allowed.

Global option (before the subcommand): --config-root DIR  the config root (default: auto-detect).
Exit codes: 0 ok, 2 bad input or a merged config that fails validation, 7 refused. Codes 1, 3, 4, 5 and 6 are unused.
No git configuration is ever written, and no file other than kingdom.config.local.json.
"""
import argparse
import copy
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

_IMPORT_ERROR = None
try:
    from retro_tools import SECRET_PATTERNS, emit, fail, read_text, redact
    from queue_tools import atomic_write
    import validate
except ImportError as _e:  # pragma: no cover - exercised by a test that blocks the import
    _IMPORT_ERROR = _e

import config_resolver  # noqa: E402

EXIT_OK, EXIT_BAD, EXIT_REFUSED = 0, 2, 7
MODES = ("normal", "semi-unattended")
SCHEMA = "onboard-proposal/v1"
LOCAL_NAME = config_resolver.LOCAL_NAME

ONBOARD_KEYS = (
    "github.account", "git.identity.name", "git.identity.email", "repo.slug", "repo.base_branch",
    "repo.integration_branch", "budget.allowance_usd", "budget.ceiling_pct", "language", "economy.default_days",
    "hygiene.window_tokens", "hygiene.propose_pct", "hygiene.urgent_pct", "retro.transcripts_root",
)

# Option labels: third person or imperative, never a first-person assistant subject. Shown verbatim.
LABEL_ACCOUNT_PIN = "Pin the detected account <login>"
LABEL_ACCOUNT_UNPIN = "Leave the account unpinned (confirm each run)"
LABEL_IDENTITY_ENFORCE = "Enforce the detected commit identity (enables the Gatekeeper check)"
LABEL_IDENTITY_SKIP = "Do not enforce a commit identity"
LABEL_REPO_PIN = "Pin the detected repo and base branch"
LABEL_REPO_KEEP = "Keep auto-detection"
LABEL_BUDGET_NONE = "No spend allowance (bounded by counts only)"
LABEL_BUDGET_SET = "Set a spend allowance"
OPTION_LABELS = (LABEL_ACCOUNT_PIN, LABEL_ACCOUNT_UNPIN, LABEL_IDENTITY_ENFORCE, LABEL_IDENTITY_SKIP,
                 LABEL_REPO_PIN, LABEL_REPO_KEEP, LABEL_BUDGET_NONE, LABEL_BUDGET_SET)

LOGIN_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
GH_NEW_RE = re.compile(r"Logged in to \S+ account (\S+)")
GH_OLD_RE = re.compile(r"Logged in to \S+ as (\S+)")
ACTIVE_RE = re.compile(r"Active account:\s*(true|false)", re.I)
CREDENTIAL_PATTERNS = [pat for label, pat in SECRET_PATTERNS if label != "email address"] \
    if _IMPORT_ERROR is None else []


class InputError(ValueError):
    pass


class Refused(ValueError):
    pass


# --- helpers ---------------------------------------------------------------------------------------------

def config_root_of(args) -> Path:
    return Path(args.config_root) if args.config_root else config_resolver.find_root()


def read_json(spec: str):
    try:
        return json.loads(read_text(spec))
    except (OSError, ValueError) as e:
        raise InputError(f"cannot read JSON from {spec if spec != '-' else 'stdin'}: {e.__class__.__name__}")


def flat_get(data: dict, dotted: str, default=None):
    return config_resolver.get(data, dotted, default)


def nested_set(data: dict, dotted: str, value) -> None:
    *parents, leaf = dotted.split(".")
    cur = data
    for part in parents:
        if not isinstance(cur.get(part), dict):
            cur[part] = {}
        cur = cur[part]
    cur[leaf] = value


def patch_hash(patch: dict) -> str:
    canon = json.dumps({k: patch[k] for k in sorted(patch)}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


def read_local(root: Path) -> dict:
    """The existing local file as an object ({} when absent). Invalid content is an InputError."""
    path = root / LOCAL_NAME
    if not path.is_file():
        return {}
    try:
        with path.open(encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        raise InputError(f"{LOCAL_NAME} is not valid JSON; fix or remove it first (it was not changed)")
    if not isinstance(data, dict):
        raise InputError(f"{LOCAL_NAME} must hold a JSON object (it was not changed)")
    return data


# --- propose ---------------------------------------------------------------------------------------------

def parse_gh_accounts(raw: str) -> tuple:
    """(active login or None, all logins, parsed_ok). Reads logins only, from redacted text; never echoes it."""
    text = redact(raw)
    logins, active, current = [], [], None
    for line in text.splitlines():
        m = GH_NEW_RE.search(line) or GH_OLD_RE.search(line)
        if m:
            cand = m.group(1)
            if LOGIN_RE.fullmatch(cand):
                current = cand
                if cand not in logins:
                    logins.append(cand)
                if GH_OLD_RE.search(line) and not GH_NEW_RE.search(line) and cand not in active:
                    active.append(cand)
            else:
                current = None
            continue
        a = ACTIVE_RE.search(line)
        if a and current and a.group(1).lower() == "true" and current not in active:
            active.append(current)
    value = active[0] if active else (logins[0] if len(logins) == 1 else None)
    return value, logins, bool(logins)


def current_local_view(root: Path, warnings: list) -> dict:
    try:
        local = read_local(root)
    except InputError as e:
        warnings.append(str(e))
        return {}
    return {k: flat_get(local, k) for k in ONBOARD_KEYS if flat_get(local, k, _MISSING) is not _MISSING}


_MISSING = object()


def build_proposal(data: dict, root: Path) -> dict:
    if not isinstance(data, dict):
        raise InputError("input must be a JSON object")
    gh, name, email, repo = (data.get("gh_auth_status"), data.get("git_user_name"), data.get("git_user_email"),
                             data.get("repo"))
    for label, v in (("gh_auth_status", gh), ("git_user_name", name), ("git_user_email", email)):
        if v is not None and not isinstance(v, str):
            raise InputError(f"{label} must be a string or null")
    if repo is not None and not isinstance(repo, dict):
        raise InputError("repo must be an object or null")
    warnings = []
    current = current_local_view(root, warnings)
    account, logins = None, []
    if isinstance(gh, str) and gh.strip():
        account, logins, ok = parse_gh_accounts(gh)
        if not ok:
            warnings.append("could not read an account from the gh auth status text (the format is unverified "
                            "across gh versions); no account detected")
        elif len(logins) > 1:
            warnings.append(f"several gh accounts are logged in ({len(logins)}); "
                            + ("the active one was picked" if account else "none is marked active, so none was picked"))
    else:
        warnings.append("no gh auth status given; no account detected")
    name = name.strip() if isinstance(name, str) and name.strip() else None
    email = email.strip() if isinstance(email, str) and email.strip() else None
    if name is None:
        warnings.append("git user.name is not set; set it in your own terminal (git config user.name) and re-run /onboard")
    if email is None:
        warnings.append("git user.email is not set; set it in your own terminal (git config user.email) and re-run /onboard")
    if (name is None) != (email is None):
        warnings.append("the commit identity is incomplete (name and email are both needed); the identity "
                        "question is not asked")
    slug = base = None
    if isinstance(repo, dict):
        s, b = repo.get("nameWithOwner"), (repo.get("defaultBranchRef") or {}).get("name") \
            if isinstance(repo.get("defaultBranchRef"), dict) else None
        slug = s if isinstance(s, str) and s.strip() else None
        base = b if isinstance(b, str) and b.strip() else None
    if slug is None or base is None:
        warnings.append("no repo and default branch detected; the repo question is not asked")
        slug = base = None
    detected = {
        "account": {"value": account, "source": "gh auth status", "others": [x for x in logins if x != account]},
        "git_name": {"value": name, "source": "git config user.name", "others": []},
        "git_email": {"value": email, "source": "git config user.email", "others": []},
        "repo": {"value": {"slug": slug, "base_branch": base} if slug else None, "source": "gh repo view",
                 "others": []},
    }
    for label, key, val in (("account", "github.account", account), ("git user.name", "git.identity.name", name),
                            ("git user.email", "git.identity.email", email), ("repo", "repo.slug", slug),
                            ("base branch", "repo.base_branch", base)):
        if val is not None and current.get(key) not in (None, "", val):
            warnings.append(f"detected {label} differs from the existing local config value")
    questions = []
    if account:
        questions.append({"id": "account", "question": "Which GitHub account should this repo pin?", "options": [
            {"label": LABEL_ACCOUNT_PIN.replace("<login>", account), "patch": {"github.account": account}},
            {"label": LABEL_ACCOUNT_UNPIN, "patch": {"github.account": ""}}]})
    if name and email:
        questions.append({"id": "identity", "question": "Should the commit identity be enforced?", "options": [
            {"label": LABEL_IDENTITY_ENFORCE, "patch": {"git.identity.name": name, "git.identity.email": email}},
            {"label": LABEL_IDENTITY_SKIP, "patch": {"git.identity.name": "", "git.identity.email": ""}}]})
    if slug:
        questions.append({"id": "repo", "question": "Should the detected repo and base branch be pinned?", "options": [
            {"label": LABEL_REPO_PIN, "patch": {"repo.slug": slug, "repo.base_branch": base}},
            {"label": LABEL_REPO_KEEP, "patch": {}}]})
    questions.append({"id": "budget", "question": "Should a spend allowance be set?", "options": [
        {"label": LABEL_BUDGET_NONE, "patch": {"budget.allowance_usd": None}},
        {"label": LABEL_BUDGET_SET, "patch": None, "input": "number, typed in the automatic Other option, "
                                                              "sent as budget.allowance_usd"}]})
    return {"schema": SCHEMA, "current_local": current, "detected": detected, "warnings": warnings,
            "questions": questions}


def cmd_propose(args, cfg_unused=None) -> int:
    try:
        emit(build_proposal(read_json(args.input), config_root_of(args)))
    except InputError as e:
        return fail(str(e), EXIT_BAD)
    return EXIT_OK


# --- write-config ----------------------------------------------------------------------------------------

def check_patch(patch) -> dict:
    if not isinstance(patch, dict) or not patch:
        raise InputError("patch must be a non-empty JSON object of dotted keys")
    for key in patch:
        if key not in ONBOARD_KEYS:
            raise Refused(f"key '{key[:60]}' is not in the onboarding whitelist")
    for key, value in patch.items():
        if isinstance(value, (dict, list)) or isinstance(value, bool):
            raise InputError(f"{key}: value must be a string, a number or null")
        if isinstance(value, str) and any(p.search(value) for p in CREDENTIAL_PATTERNS):
            raise Refused(f"{key}: the value looks like a credential; it is never written")
    return patch


def git_ignore_state(root: Path) -> str:
    """'ignored', 'not-ignored', or 'skipped: <reason>' (git missing, or root not inside a git work tree)."""
    try:
        inside = subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"], capture_output=True,
                                text=True, timeout=20)
        if inside.returncode != 0 or inside.stdout.strip() != "true":
            return "skipped: not inside a git work tree"
        res = subprocess.run(["git", "-C", str(root), "check-ignore", "-q", "--", LOCAL_NAME], capture_output=True,
                             timeout=20)
    except (OSError, subprocess.SubprocessError):
        return "skipped: git is unavailable"
    if res.returncode == 0:
        return "ignored"
    return "not-ignored" if res.returncode == 1 else "skipped: git check-ignore failed"


def write_config(args) -> dict:
    root = config_root_of(args)
    if args.apply and args.mode == "semi-unattended":
        raise Refused("write-config --apply is refused while the call carries mode: semi-unattended")
    patch = check_patch(read_json(args.patch))
    gi = root / ".gitignore"
    lines = gi.read_text(encoding="utf-8", errors="replace").splitlines() if gi.is_file() else []
    if LOCAL_NAME not in [ln.strip() for ln in lines]:
        raise Refused(f".gitignore at the config root must contain the exact line {LOCAL_NAME}")
    target = root / LOCAL_NAME
    if target.is_symlink():
        raise Refused(f"{LOCAL_NAME} is a symlink; refusing to write through it")
    existing = read_local(root)
    try:
        tracked = config_resolver.load(root, local=False)
    except (OSError, ValueError) as e:
        raise InputError(f"cannot read the tracked config: {e}")
    effective_before = config_resolver.deep_merge(tracked, existing)
    merged = copy.deepcopy(existing)
    for key, value in patch.items():
        nested_set(merged, key, value)
    validate.errors.clear()
    try:
        validate.check_config(config_resolver.deep_merge(tracked, merged))
        problems = sorted(set(validate.errors))
    finally:
        validate.errors.clear()
    if problems:
        raise InputError("the merged config is invalid: " + "; ".join(problems))
    changes, unchanged = [], []
    for key in sorted(patch):
        old = flat_get(effective_before, key)
        if old == patch[key]:
            unchanged.append(key)
        else:
            changes.append({"key": key, "old": old, "new": patch[key]})
    digest = patch_hash(patch)
    out = {"mode": "dry-run", "path": LOCAL_NAME, "changes": changes, "unchanged": unchanged,
           "patch_hash": digest, "config_valid": True}
    if not args.apply:
        return out
    if not args.expect_hash:
        raise InputError("--apply needs --expect-hash from the dry run of the same patch")
    if args.expect_hash != digest:
        raise InputError("--expect-hash does not match this patch; run the dry run again")
    state = git_ignore_state(root)
    if state == "not-ignored":
        raise Refused(f"git does not ignore {LOCAL_NAME} here (check the .gitignore rules and that the file is not "
                      "tracked); nothing was written")
    atomic_write(target, json.dumps(merged, indent=2, ensure_ascii=False) + "\n")
    out.update(mode="applied", written=True)
    if state.startswith("skipped"):
        out["git_check"] = state
    return out


def cmd_write_config(args, cfg_unused=None) -> int:
    try:
        emit(write_config(args))
    except Refused as e:
        return fail(f"refused: {e}", EXIT_REFUSED)
    except (InputError, OSError) as e:
        return fail(str(e), EXIT_BAD)
    return EXIT_OK


# --- cli -------------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-root", help="the config root holding kingdom.config.json (default: auto-detect)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("propose")
    p.add_argument("--input", required=True, help="path, or - for stdin")
    p.set_defaults(fn=cmd_propose)
    p = sub.add_parser("write-config")
    p.add_argument("--patch", required=True, help="path, or - for stdin")
    p.add_argument("--apply", action="store_true", help="write kingdom.config.local.json (needs --expect-hash)")
    p.add_argument("--expect-hash", help="patch_hash printed by the dry run of the same patch")
    p.add_argument("--mode", choices=MODES, default="normal", help="semi-unattended refuses --apply")
    p.set_defaults(fn=cmd_write_config)
    return ap


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    if _IMPORT_ERROR is not None:
        print(f"cannot import retro_tools, queue_tools or validate: {_IMPORT_ERROR}", file=sys.stderr)
        return EXIT_BAD
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
