#!/usr/bin/env python3
"""Commit exactly a JSON list of approved repository-relative paths."""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path, PureWindowsPath

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import config_resolver  # noqa: E402

DEFAULT_PROTECTED = ("main", "master", "develop")
INDEX_MUTATING_HOOKS = {"pre-commit", "prepare-commit-msg", "commit-msg"}


class CommitError(Exception):
    pass


def git(repo: Path, *args: str, index_file: Path | None = None, literal: bool = True):
    env = os.environ.copy()
    env.pop("GIT_INDEX_FILE", None)
    if index_file is not None:
        env["GIT_INDEX_FILE"] = str(index_file)
    if literal:
        env["GIT_LITERAL_PATHSPECS"] = "1"
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    if result.returncode:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit {result.returncode}"
        raise CommitError(f"git {' '.join(args)} failed: {detail}")
    return result.stdout


def approved_paths(path_file: Path, allow_empty: bool = False) -> list[str]:
    try:
        paths = json.loads(path_file.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CommitError(f"cannot read approved path list: {e}")
    if not isinstance(paths, list) or (not paths and not allow_empty):
        raise CommitError("approved path list must be a non-empty JSON array")
    if any(not isinstance(path, str) or not path for path in paths):
        raise CommitError("approved paths must be non-empty strings")
    for path in paths:
        if path.startswith("/") or PureWindowsPath(path).is_absolute() or "\\" in path \
                or any(part in ("", ".", "..") for part in path.split("/")):
            raise CommitError(f"approved path must be a normalized repo-relative path: {path!r}")
    if len(set(paths)) != len(paths):
        raise CommitError("approved path list contains duplicates")
    return paths


def changed_paths(repo: Path, index_file: Path | None = None) -> set[str]:
    raw = git(repo, "diff", "--cached", "--no-renames", "--name-only", "-z", index_file=index_file)
    return {path for path in raw.split("\0") if path}


def ensure_worktree_matches_index(repo: Path, paths: list[str], what: str = "approved paths") -> None:
    env = os.environ.copy()
    env.pop("GIT_INDEX_FILE", None)
    env["GIT_LITERAL_PATHSPECS"] = "1"
    result = subprocess.run(
        ["git", "-C", str(repo), "diff", "--quiet", "--", *paths],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    if result.returncode == 1:
        raise CommitError(f"{what} have unstaged changes; stage them or restore the index before retrying")
    if result.returncode:
        detail = result.stderr.strip() or f"exit {result.returncode}"
        raise CommitError(f"git diff --quiet failed: {detail}")


def unstaged_among(repo: Path, paths) -> list[str]:
    env = os.environ.copy()
    env.pop("GIT_INDEX_FILE", None)
    env["GIT_LITERAL_PATHSPECS"] = "1"
    result = subprocess.run(
        ["git", "-C", str(repo), "diff", "--name-only", "-z"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    if result.returncode:
        detail = result.stderr.strip() or f"exit {result.returncode}"
        raise CommitError(f"git diff --name-only failed: {detail}")
    return sorted({p for p in result.stdout.split("\0") if p} & set(paths))


def ensure_identity(repo: Path, identity: dict) -> None:
    for role, name_key, email_key in (
        ("author", "name", "email"),
        ("committer", "name", "email"),
    ):
        var = f"GIT_{role.upper()}_IDENT"
        ident = git(repo, "var", var).strip()
        match = re.fullmatch(r"(.*) <([^<>]+)> \d+ [+-]\d{4}", ident)
        if not match:
            raise CommitError(f"cannot determine effective Git {role} identity")
        name, email = match.groups()
        expected_name, expected_email = identity.get(name_key, ""), identity.get(email_key, "")
        if expected_email and email.casefold() != expected_email.casefold():
            raise CommitError(
                f"git commit: configured identity email is '{expected_email}' "
                f"but this repo would use '{email}'. Fix with: git config --local user.email '{expected_email}'"
            )
        if expected_name and name.casefold() != expected_name.casefold():
            raise CommitError(
                f"git commit: configured identity name is '{expected_name}' "
                f"but this repo would use '{name}'. Fix with: git config --local user.name '{expected_name}'"
            )


def commit_stats(repo: Path, commit: str) -> list[dict]:
    return parse_numstat(git(repo, "show", "--format=", "--no-renames", "--numstat", "-z", commit))


def parse_numstat(raw: str) -> list[dict]:
    stats = []
    for entry in raw.split("\0"):
        if not entry:
            continue
        fields = entry.split("\t", 2)
        if len(fields) != 3:
            raise CommitError("cannot parse committed file statistics")
        added, deleted, path = fields
        stats.append({
            "path": path,
            "insertions": int(added) if added.isdecimal() else None,
            "deletions": int(deleted) if deleted.isdecimal() else None,
        })
    return stats


def hook_source_dir(repo: Path) -> Path:
    result = subprocess.run(
        ["git", "-C", str(repo), "config", "--path", "--get", "core.hooksPath"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.returncode == 0:
        configured = result.stdout.strip()
        if not configured:
            return repo / ".hooks-disabled"
        path = Path(configured)
    elif result.returncode == 1:
        path = Path(git(repo, "rev-parse", "--git-path", "hooks").strip())
    else:
        detail = result.stderr.strip() or f"exit {result.returncode}"
        raise CommitError(f"cannot resolve Git hooks directory: {detail}")
    return (repo / path).resolve() if not path.is_absolute() else path.resolve()


def prepare_hooks(repo: Path, temp_dir: Path, paths_file: Path, head: str) -> Path:
    source = hook_source_dir(repo)
    target = temp_dir / "hooks"
    target.mkdir()
    if not source.is_dir():
        return target

    for hook in source.iterdir():
        if not hook.is_file() or not os.access(hook, os.X_OK):
            continue
        wrapper = target / hook.name
        original = hook.resolve()
        command = (
            f"#!{shutil.which('sh') or '/bin/sh'}\n"
            f"{shlex.quote(str(original))} \"$@\"\n"
            "status=$?\n"
            "[ \"$status\" -eq 0 ] || exit \"$status\"\n"
        )
        if hook.name in INDEX_MUTATING_HOOKS:
            command += (
                f"exec {shlex.quote(sys.executable)} {shlex.quote(str(Path(__file__).resolve()))} "
                f"--verify-hook-index --repo {shlex.quote(str(repo))} "
                f"--paths-file {shlex.quote(str(paths_file))} --expected-head {shlex.quote(head)}\n"
            )
        else:
            command += "exit 0\n"
        wrapper.write_text(command, encoding="utf-8")
        wrapper.chmod(0o755)
    return target


def verify_hook_index(repo: Path, path_file: Path, expected_head: str) -> None:
    if git(repo, "rev-parse", "HEAD").strip() != expected_head:
        raise CommitError("HEAD changed while a Git hook was running")
    paths = approved_paths(path_file)
    index_name = os.environ.get("GIT_INDEX_FILE")
    index_file = Path(index_name) if index_name else None
    if changed_paths(repo, index_file=index_file) != set(paths):
        raise CommitError("Git hook changed the index outside the approved path list")


def roll_back(repo: Path, head: str, new_head: str, reason: str, note: str = "",
              fail_note: str = "", restore=None) -> None:
    """Undo a refused commit: move the branch back to `head` only if it still points at `new_head`."""
    try:
        git(repo, "update-ref", "-m", "commit_exact: roll back refused commit", "HEAD", head, new_head)
    except CommitError as e:
        raise CommitError(
            f"{reason}; rolling back commit {new_head} also failed ({e}): "
            f"inspect HEAD and the index before retrying{fail_note}"
        )
    if restore is not None:
        try:
            restore()
        except CommitError as e:
            raise CommitError(
                f"{reason}; commit {new_head} was rolled back and HEAD is again {head}, but restoring the "
                f"merge state failed ({e}): the merge result is still staged and MERGE_HEAD is gone; "
                "do not commit it with a normal call, abandon it with git reset --merge"
            )
    raise CommitError(f"{reason}; commit {new_head} was rolled back and HEAD is again {head}{note}")


def preflight(repo: Path, message_file: Path) -> tuple[str, str]:
    """Shared checks: message, branch, protected branches, identity. Returns (message, branch)."""
    try:
        message = message_file.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as e:
        raise CommitError(f"cannot read commit message: {e}")
    if not message.strip():
        raise CommitError("commit message must not be empty")

    branch = git(repo, "branch", "--show-current").strip()
    if not branch:
        raise CommitError("detached HEAD is not a valid commit target")
    try:
        cfg = config_resolver.load(repo)
    except (OSError, ValueError) as e:
        raise CommitError(f"cannot load repository config: {e}")
    protected = config_resolver.get(cfg, "git.protected_branches", DEFAULT_PROTECTED) or DEFAULT_PROTECTED
    if branch in protected:
        raise CommitError(f"refusing to commit on protected branch {branch!r}")
    identity = config_resolver.get(cfg, "git.identity", {}) or {}
    if not isinstance(identity, dict):
        raise CommitError("git.identity must be an object")
    if any(identity.get(key) and not isinstance(identity.get(key), str) for key in ("name", "email")):
        raise CommitError("git.identity name and email must be strings")
    if identity.get("name") or identity.get("email"):
        ensure_identity(repo, identity)
    return message, branch


def commit_exact(repo: Path, path_file: Path, message_file: Path) -> dict:
    repo = Path(git(Path(repo), "rev-parse", "--show-toplevel").strip()).resolve()
    paths = approved_paths(path_file)
    message, branch = preflight(repo, message_file)
    if ref_exists(repo, "MERGE_HEAD"):
        raise CommitError("a merge is in progress; conclude it with --merge, or abort it")

    current_staged = changed_paths(repo)
    if current_staged and current_staged != set(paths):
        raise CommitError("staged paths must be empty or exactly equal the approved path list")
    if current_staged:
        ensure_worktree_matches_index(repo, paths)
    original_index_tree = git(repo, "write-tree").strip()

    head = git(repo, "rev-parse", "HEAD").strip()
    with tempfile.TemporaryDirectory(prefix="kingdom-commit-") as temp_dir:
        temp_path = Path(temp_dir)
        index_file = temp_path / "index"
        git(repo, "read-tree", head, index_file=index_file)
        git(repo, "add", "--", *paths, index_file=index_file)
        staged = changed_paths(repo, index_file=index_file)
        if staged != set(paths):
            raise CommitError(
                "staged paths do not exactly match the approved list "
                f"(approved={sorted(paths)!r}, staged={sorted(staged)!r})"
            )
        hook_dir = prepare_hooks(repo, temp_path, path_file, head)
        git(repo, "-c", f"core.hooksPath={hook_dir}", "commit", "--only", "-F",
            str(message_file), "--", *paths, index_file=index_file)
        new_head = git(repo, "rev-parse", "HEAD").strip()
        if git(repo, "rev-parse", f"{new_head}^").strip() != head or \
                git(repo, "rev-parse", f"{new_head}^{{tree}}").strip() != \
                git(repo, "write-tree", index_file=index_file).strip():
            # HEAD is not the commit made from our temporary index; rolling back
            # could discard someone else's commit.
            raise CommitError(
                f"HEAD changed while committing (HEAD is {new_head}, expected a child of {head}); "
                "nothing was rolled back: inspect the branch before retrying"
            )
        try:
            committed = git(repo, "diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "-z", new_head)
            committed_paths = {path for path in committed.split("\0") if path}
            if committed_paths != set(paths):
                raise CommitError(
                    "commit contains paths that differ from the approved list "
                    f"(approved={sorted(paths)!r}, committed={sorted(committed_paths)!r})"
                )
            if git(repo, "write-tree").strip() != original_index_tree:
                raise CommitError("the repository index changed while committing")
            # Sync only the approved entries of the real index; every other entry
            # (intent-to-add, cached stat data) is left as it was.
            git(repo, "reset", "-q", new_head, "--", *paths)
        except CommitError as e:
            roll_back(repo, head, new_head, str(e))

    subject = message.splitlines()[0]
    result = {"sha": new_head, "branch": branch, "subject": subject, "paths": paths}
    try:
        result["files"] = commit_stats(repo, new_head)
    except CommitError as e:
        # The commit exists and passed every check; never report it as refused.
        result["files"] = None
        result["files_error"] = str(e)
    return result


def ref_exists(repo: Path, ref: str) -> bool:
    result = subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "-q", "--verify", ref],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode not in (0, 1):
        raise CommitError(f"git rev-parse --verify {ref} failed: {result.stderr.strip()}")
    return result.returncode == 0


def is_ancestor(repo: Path, ancestor: str, descendant: str) -> bool:
    result = subprocess.run(
        ["git", "-C", str(repo), "merge-base", "--is-ancestor", ancestor, descendant],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    if result.returncode not in (0, 1):
        raise CommitError(f"git merge-base --is-ancestor failed: {result.stderr.strip()}")
    return result.returncode == 0


def parse_merge_heads(text: str) -> str:
    heads = text.split()
    if not heads:
        raise CommitError("MERGE_HEAD is empty")
    if len(heads) > 1:
        raise CommitError("octopus merges are not supported by --merge (MERGE_HEAD lists several commits)")
    return heads[0]


def base_branch(repo: Path) -> str:
    try:
        cfg = config_resolver.load(repo)
    except (OSError, ValueError) as e:
        raise CommitError(f"cannot load repository config: {e}")
    configured = config_resolver.get(cfg, "repo.base_branch", "")
    if configured is not None and not isinstance(configured, str):
        raise CommitError("repo.base_branch must be a string")
    if configured and configured.strip():
        return configured.strip()
    result = subprocess.run(
        ["git", "-C", str(repo), "symbolic-ref", "--short", "refs/remotes/origin/HEAD"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    )
    name = result.stdout.strip() if result.returncode == 0 else ""
    if name.startswith("origin/"):
        name = name[len("origin/"):]
    if not name:
        raise CommitError("cannot determine the base branch; set repo.base_branch in the config")
    return name


def ensure_base_merge(repo: Path, merge_head: str) -> None:
    base = base_branch(repo)
    if ref_exists(repo, f"refs/remotes/origin/{base}"):
        if is_ancestor(repo, merge_head, f"refs/remotes/origin/{base}"):
            return
        raise CommitError(f"not a merge of the base branch: MERGE_HEAD is not contained in origin/{base}")
    if ref_exists(repo, f"refs/heads/{base}"):
        if is_ancestor(repo, merge_head, f"refs/heads/{base}"):
            return
        raise CommitError(
            f"not a merge of the base branch: MERGE_HEAD is not contained in {base} "
            f"(no origin/{base} ref; the local branch is a weaker anchor because it can be moved)"
        )
    raise CommitError(f"not a merge of the base branch: neither origin/{base} nor {base} exists")


def git_path(repo: Path, name: str) -> Path:
    path = Path(git(repo, "rev-parse", "--git-path", name).strip())
    return path if path.is_absolute() else repo / path


def parse_merge_tree(raw: str) -> tuple[str, set[str]]:
    fields = raw.split("\0")
    if not re.fullmatch(r"[0-9a-f]{40,64}", fields[0]):
        raise CommitError("cannot parse git merge-tree output")
    conflicted = set()
    for field in fields[1:]:
        if not field:
            break
        conflicted.add(field)
    return fields[0], conflicted


def has_markers(repo: Path, path: str) -> bool:
    """True when the staged content of a conflicted path still holds conflict markers (git's labels differ)."""
    try:
        text = git(repo, "show", f":{path}")
    except CommitError:
        return False
    return bool(re.search(r"^<{7}( |$)", text, re.M) and re.search(r"^>{7}( |$)", text, re.M))


def auto_merge(repo: Path, head: str, merge_head: str) -> tuple[str, set[str]]:
    """Return git's automatic merge tree of head and merge_head and its conflicted paths."""
    env = os.environ.copy()
    env.pop("GIT_INDEX_FILE", None)
    env["GIT_LITERAL_PATHSPECS"] = "1"
    result = subprocess.run(
        ["git", "-C", str(repo), "merge-tree", "--write-tree", "-z", "--name-only", "--no-messages",
         head, merge_head],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
    )
    if result.returncode not in (0, 1):
        detail = result.stderr.strip() or result.stdout.strip() or f"exit {result.returncode}"
        raise CommitError(f"git merge-tree --write-tree failed (needs Git 2.38+): {detail}")
    tree, conflicted = parse_merge_tree(result.stdout)
    if result.returncode == 1 and not conflicted:
        raise CommitError("git merge-tree reported conflicts but listed none")
    if result.returncode == 0 and conflicted:
        raise CommitError("git merge-tree listed conflicts but reported a clean merge")
    return tree, conflicted


MERGE_STATE_FILES = ("MERGE_HEAD", "MERGE_MSG", "MERGE_MODE")


def snapshot_merge_state(repo: Path) -> dict[Path, bytes | None]:
    snapshot = {}
    for name in MERGE_STATE_FILES:
        path = git_path(repo, name)
        try:
            snapshot[path] = path.read_bytes()
        except FileNotFoundError:
            snapshot[path] = None
        except OSError as e:
            raise CommitError(f"cannot read {name}: {e}")
    return snapshot


def restore_merge_state(snapshot: dict[Path, bytes | None]) -> None:
    for path, data in snapshot.items():
        if data is None:
            continue
        try:
            path.write_bytes(data)
        except OSError as e:
            raise CommitError(f"cannot write {path.name}: {e}")


def commit_merge(repo: Path, path_file: Path, message_file: Path) -> dict:
    repo = Path(git(Path(repo), "rev-parse", "--show-toplevel").strip()).resolve()
    paths = approved_paths(path_file, allow_empty=True)
    message, branch = preflight(repo, message_file)

    if not ref_exists(repo, "MERGE_HEAD"):
        raise CommitError("no merge in progress (MERGE_HEAD is missing)")
    try:
        merge_head = parse_merge_heads(git_path(repo, "MERGE_HEAD").read_text(encoding="utf-8"))
    except OSError as e:
        raise CommitError(f"cannot read MERGE_HEAD: {e}")
    ensure_base_merge(repo, merge_head)

    unmerged = sorted({line.split("\t", 1)[-1] for line in git(repo, "ls-files", "-u").splitlines() if line})
    if unmerged:
        raise CommitError(f"unmerged paths remain; resolve and stage them first: {unmerged!r}")

    head = git(repo, "rev-parse", "HEAD").strip()
    auto_tree, conflicted = auto_merge(repo, head, merge_head)
    raw = git(repo, "diff-index", "--cached", "--no-renames", "--name-only", "-z", auto_tree)
    deviating = {p for p in raw.split("\0") if p}
    unsettled = sorted(p for p in conflicted if has_markers(repo, p))
    if unsettled:
        raise CommitError(
            f"conflicted paths still hold git's unresolved content: {unsettled!r} "
            "(a file that legitimately contains conflict-marker lines is also refused, conservatively)"
        )
    required = deviating | conflicted
    unapproved = sorted(required - set(paths))
    if unapproved:
        raise CommitError(
            "staged paths differ from git's automatic merge result or were conflicted, "
            f"and are not approved: {unapproved!r}"
        )
    idle = [p for p in paths if p not in required]
    if idle:
        raise CommitError(f"approved paths do not differ from git's automatic merge result: {idle!r}")
    touched = sorted(changed_paths(repo) | required)
    dirty = unstaged_among(repo, touched)
    if dirty:
        raise CommitError(
            "staged merge paths have unstaged changes; stage them or restore the index before retrying: "
            f"{dirty!r}"
        )

    expected_tree = git(repo, "write-tree").strip()
    snapshot = snapshot_merge_state(repo)
    git(repo, "commit", "-F", str(message_file))
    new_head = git(repo, "rev-parse", "HEAD").strip()
    parents = git(repo, "rev-list", "--parents", "-n", "1", new_head).split()[1:]
    if not parents or parents[0] != head:
        raise CommitError(
            f"HEAD changed while committing (HEAD is {new_head}, expected a child of {head}); "
            "nothing was rolled back: inspect the branch before retrying"
        )
    problem = None
    if parents != [head, merge_head]:
        problem = f"merge commit parents are {parents!r}, expected {[head, merge_head]!r}"
    elif git(repo, "rev-parse", f"{new_head}^{{tree}}").strip() != expected_tree:
        problem = "merge commit tree differs from the staged index (a hook changed the index or tree)"
    if problem:
        roll_back(
            repo, head, new_head, problem,
            note=(
                "; the merge is in progress again (MERGE_HEAD restored) and the index was reset to the merge result; "
                "a hook may have altered it, so check git status, then retry, or abandon it with "
                "git merge --abort or git reset --merge, or have the King decide"
            ),
            fail_note=(
                "; MERGE_HEAD was consumed by the commit and was not restored, so the merge result is staged "
                "without its merge parent; do not commit it with a normal call, abandon it with git reset --merge"
            ),
            restore=lambda: (git(repo, "read-tree", expected_tree), restore_merge_state(snapshot)),
        )

    result = {"sha": new_head, "branch": branch, "subject": message.splitlines()[0], "paths": paths,
              "merge": True, "parents": parents}
    try:
        result["files"] = parse_numstat(
            git(repo, "diff", "--numstat", "--no-renames", "-z", head, new_head))
    except CommitError as e:
        result["files"] = None
        result["files_error"] = str(e)
    return result


def use_utf8_output() -> None:
    # Paths may be non-ASCII; a cp1252 console must not turn a finished commit into a crash.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass


def main(argv=None) -> int:
    use_utf8_output()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--paths-file", required=True, type=Path)
    parser.add_argument("--message-file", type=Path)
    parser.add_argument("--verify-hook-index", action="store_true")
    parser.add_argument("--expected-head")
    parser.add_argument("--merge", action="store_true")
    args = parser.parse_args(argv)
    for name in ("paths_file", "message_file"):
        value = getattr(args, name)
        if value is not None:
            setattr(args, name, value.resolve())
    try:
        if args.merge and args.verify_hook_index:
            raise CommitError("--merge and --verify-hook-index cannot be combined")
        if args.verify_hook_index:
            if not args.expected_head:
                raise CommitError("--expected-head is required for hook verification")
            verify_hook_index(args.repo, args.paths_file, args.expected_head)
            return 0
        if args.message_file is None:
            raise CommitError("--message-file is required")
        run = commit_merge if args.merge else commit_exact
        result = run(args.repo, args.paths_file, args.message_file)
    except (CommitError, OSError, subprocess.SubprocessError) as e:
        print(f"refused: {e}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
