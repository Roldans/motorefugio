#!/usr/bin/env python3
"""Tests for commit_exact.py (stdlib unittest). Run: python .claude/scripts/test_commit_exact.py"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("commit_exact.py")
sys.path.insert(0, str(SCRIPT.parent))


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    ).stdout.strip()


class CommitExactTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.name", "Test User")
        git(self.root, "config", "user.email", "test@example.com")
        git(self.root, "config", "core.hooksPath", ".git/hooks")
        (self.root / "kingdom.config.json").write_text(
            json.dumps({"git": {"protected_branches": ["main", "master", "develop"]}}),
            encoding="utf-8",
        )
        for name in ("approved-a.txt", "approved-b.txt", "other.txt"):
            (self.root / name).write_text("before\n", encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "initial")
        git(self.root, "switch", "-qc", "feature/test")

    def run_helper(self, paths, branch=None, env=None):
        paths_file = Path(self.tmp.name) / "approved.json"
        message_file = Path(self.tmp.name) / "message.txt"
        paths_file.write_text(json.dumps(paths), encoding="utf-8")
        message_file.write_text("fix: approved change\n", encoding="utf-8")
        args = [
            "python",
            str(SCRIPT),
            "--repo",
            str(self.root),
            "--paths-file",
            str(paths_file),
            "--message-file",
            str(message_file),
        ]
        if branch:
            git(self.root, "switch", "-q", branch)
        if env is None:
            env = dict(os.environ)
            for key in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_AUTHOR_DATE",
                        "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "GIT_COMMITTER_DATE"):
                env.pop(key, None)
        return subprocess.run(
            args, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env
        )

    def committed_paths(self):
        return set(git(self.root, "diff-tree", "--root", "--no-commit-id", "--name-only", "-r", "HEAD").splitlines())

    def test_commits_the_exact_approved_list_and_ignores_other_dirty_files(self):
        for name in ("approved-a.txt", "approved-b.txt", "other.txt"):
            (self.root / name).write_text("after\n", encoding="utf-8")
        git(self.root, "add", "--", "approved-a.txt", "approved-b.txt")

        result = self.run_helper(["approved-a.txt", "approved-b.txt"])

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.committed_paths(), {"approved-a.txt", "approved-b.txt"})
        self.assertEqual(
            json.loads(result.stdout)["files"],
            [
                {"path": "approved-a.txt", "insertions": 1, "deletions": 1},
                {"path": "approved-b.txt", "insertions": 1, "deletions": 1},
            ],
        )
        self.assertEqual(git(self.root, "status", "--short"), "M other.txt")

    def test_missing_approved_change_creates_no_commit(self):
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_helper(["approved-a.txt", "approved-b.txt"])

        self.assertEqual(result.returncode, 2)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)

    def test_unapproved_staged_paths_refuse_without_commit(self):
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        (self.root / "other.txt").write_text("after\n", encoding="utf-8")
        git(self.root, "add", "--", "other.txt")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_helper(["approved-a.txt"])

        self.assertEqual(result.returncode, 2)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only"), "other.txt")

    def test_invalid_repo_relative_path_refuses_without_commit(self):
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_helper(["../outside.txt"])

        self.assertEqual(result.returncode, 2)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)

    def test_pathspec_metacharacters_are_treated_literally(self):
        for name in ("literal[1].txt", "literal1.txt"):
            (self.root / name).write_text("approved\n", encoding="utf-8")

        result = self.run_helper(["literal[1].txt"])

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.committed_paths(), {"literal[1].txt"})
        self.assertEqual(git(self.root, "status", "--short"), "?? literal1.txt")

    def test_index_mutating_hooks_cannot_add_unapproved_paths_to_the_commit(self):
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        (self.root / "other.txt").write_text("hook change\n", encoding="utf-8")
        hooks = self.root / ".git" / "hooks"
        for name in ("pre-commit", "prepare-commit-msg", "commit-msg"):
            hook = hooks / name
            hook.write_text("#!/bin/sh\ngit add -- other.txt\n", encoding="utf-8")
            hook.chmod(0o755)

            result = self.run_helper(["approved-a.txt"])

            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertIn("Git hook changed the index", result.stderr)
            self.assertEqual(
                self.committed_paths(),
                {"kingdom.config.json", "approved-a.txt", "approved-b.txt", "other.txt"},
            )
            hook.unlink()

    def test_protected_branch_refuses_without_commit(self):
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_helper(["approved-a.txt"], branch="main")

        self.assertEqual(result.returncode, 2)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)

    def test_configured_identity_mismatch_refuses_without_commit(self):
        config = json.loads((self.root / "kingdom.config.json").read_text(encoding="utf-8"))
        config["git"] = {"identity": {"name": "Expected User", "email": "test@example.com"}}
        (self.root / "kingdom.config.json").write_text(json.dumps(config), encoding="utf-8")
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_helper(["approved-a.txt"])

        self.assertEqual(result.returncode, 2)
        self.assertIn("configured identity", result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)

    def write_hook(self, name, body):
        hook = self.root / ".git" / "hooks" / name
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_bytes(("#!/bin/sh\n" + body + "\n").encode("utf-8"))
        hook.chmod(0o755)

    def test_non_ascii_path_reports_json_on_a_non_utf8_console(self):
        (self.root / "日本.txt").write_text("approved\n", encoding="utf-8")
        head = git(self.root, "rev-parse", "HEAD")
        env = dict(os.environ, PYTHONIOENCODING="cp1252", PYTHONUTF8="0")

        result = self.run_helper(["日本.txt"], env=env)

        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["paths"], ["日本.txt"])
        self.assertEqual(report["sha"], git(self.root, "rev-parse", "HEAD"))
        self.assertEqual(git(self.root, "rev-parse", "HEAD^"), head)

    def test_deleted_approved_path_is_committed(self):
        (self.root / "approved-a.txt").unlink()

        result = self.run_helper(["approved-a.txt"])

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.committed_paths(), {"approved-a.txt"})
        self.assertEqual(git(self.root, "ls-tree", "HEAD", "--", "approved-a.txt"), "")
        self.assertEqual(git(self.root, "status", "--short"), "")

    def test_rename_commits_when_old_and_new_paths_are_approved(self):
        (self.root / "approved-a.txt").rename(self.root / "renamed.txt")

        result = self.run_helper(["approved-a.txt", "renamed.txt"])

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.committed_paths(), {"approved-a.txt", "renamed.txt"})
        self.assertEqual(git(self.root, "status", "--short"), "")

    def test_failing_hook_creates_no_commit_and_leaves_the_index_alone(self):
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        self.write_hook("pre-commit", "exit 1")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_helper(["approved-a.txt"])

        self.assertEqual(result.returncode, 2)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.root, "diff", "--cached", "--name-only"), "")
        self.assertEqual(git(self.root, "status", "--short"), "M approved-a.txt")

    def test_external_git_index_file_is_ignored(self):
        external = Path(self.tmp.name) / "external-index"
        subprocess.run(["git", "-C", str(self.root), "read-tree", "HEAD"], check=True,
                       env=dict(os.environ, GIT_INDEX_FILE=str(external)))
        before = external.read_bytes()
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")

        result = self.run_helper(["approved-a.txt"], env=dict(os.environ, GIT_INDEX_FILE=str(external)))

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.committed_paths(), {"approved-a.txt"})
        self.assertEqual(external.read_bytes(), before)
        self.assertEqual(git(self.root, "status", "--short"), "")

    def test_intent_to_add_entries_survive_the_commit(self):
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        (self.root / "planned.txt").write_text("later\n", encoding="utf-8")
        git(self.root, "add", "-N", "--", "planned.txt")

        result = self.run_helper(["approved-a.txt"])

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.committed_paths(), {"approved-a.txt"})
        self.assertEqual(git(self.root, "status", "--short"), "A planned.txt")

    def test_post_commit_change_to_the_real_index_rolls_the_commit_back(self):
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        (self.root / "other.txt").write_text("after\n", encoding="utf-8")
        self.write_hook("post-commit", "unset GIT_INDEX_FILE\ngit add -- other.txt")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_helper(["approved-a.txt"])

        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("index changed while committing", result.stderr)
        self.assertIn("rolled back", result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)

    def test_post_commit_amend_with_unapproved_path_rolls_the_commit_back(self):
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        (self.root / "other.txt").write_text("after\n", encoding="utf-8")
        self.write_hook("post-commit",
                        "git add -- other.txt\ngit -c core.hooksPath=no-hooks commit -q --amend --no-edit")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_helper(["approved-a.txt"])

        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("commit contains paths that differ", result.stderr)
        self.assertIn("rolled back", result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)

    def test_foreign_commit_after_ours_is_reported_without_rollback(self):
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        self.write_hook("post-commit", "git -c core.hooksPath=no-hooks commit -q --allow-empty -m extra")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_helper(["approved-a.txt"])

        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("nothing was rolled back", result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "HEAD~2"), head)

    def test_environment_identity_override_refuses_without_commit(self):
        config = json.loads((self.root / "kingdom.config.json").read_text(encoding="utf-8"))
        config["git"] = {"identity": {"name": "Test User", "email": "test@example.com"}}
        (self.root / "kingdom.config.json").write_text(json.dumps(config), encoding="utf-8")
        (self.root / "approved-a.txt").write_text("after\n", encoding="utf-8")
        env = dict(os.environ, GIT_AUTHOR_EMAIL="wrong@example.com")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_helper(["approved-a.txt"], env=env)

        self.assertEqual(result.returncode, 2)
        self.assertIn("configured identity email", result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)


def run_git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


class CommitMergeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "config", "user.name", "Test User")
        git(self.root, "config", "user.email", "test@example.com")
        git(self.root, "config", "core.hooksPath", ".git/hooks")
        self.config = {"git": {"protected_branches": ["main", "master", "develop"]},
                       "repo": {"base_branch": "main"}}
        self.write_config()
        for name in ("a.txt", "b.txt", "c.txt"):
            (self.root / name).write_text("base\n", encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "initial")
        git(self.root, "switch", "-qc", "feature/test")
        (self.root / "a.txt").write_text("ours\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "ours")
        git(self.root, "switch", "-q", "main")
        (self.root / "a.txt").write_text("theirs\n", encoding="utf-8")
        (self.root / "b.txt").write_text("theirs-b\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "theirs")
        git(self.root, "switch", "-q", "feature/test")

    def write_config(self):
        (self.root / "kingdom.config.json").write_text(json.dumps(self.config), encoding="utf-8")

    def start_conflicted_merge(self):
        result = run_git(self.root, "merge", "--no-ff", "--no-commit", "main")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)

    def resolve(self, content="resolved\n"):
        (self.root / "a.txt").write_text(content, encoding="utf-8")
        git(self.root, "add", "--", "a.txt")

    def start_clean_merge(self):
        git(self.root, "switch", "-q", "-c", "feature/clean", "main~1")
        (self.root / "c.txt").write_text("ours-c\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "ours c")
        result = run_git(self.root, "merge", "--no-ff", "--no-commit", "main")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def run_merge(self, paths, merge=True, env=None, relative=False):
        paths_file = Path(self.tmp.name) / "approved.json"
        message_file = Path(self.tmp.name) / "message.txt"
        paths_file.write_text(json.dumps(paths), encoding="utf-8")
        if not message_file.exists():
            message_file.write_text("merge: sync base (refs #66)\n", encoding="utf-8")
        names = (paths_file.name, message_file.name) if relative else (str(paths_file), str(message_file))
        args = ["python", str(SCRIPT), "--repo", str(self.root), "--paths-file", names[0],
                "--message-file", names[1]]
        if merge:
            args.append("--merge")
        return subprocess.run(args, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, cwd=self.tmp.name if relative else None)

    def merge_head_present(self):
        return run_git(self.root, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0

    def assert_refused(self, result, head, text=None):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)
        if text:
            self.assertIn(text, result.stderr)

    def write_hook(self, name, body):
        hook = self.root / ".git" / "hooks" / name
        hook.parent.mkdir(parents=True, exist_ok=True)
        hook.write_bytes(("#!/bin/sh\n" + body + "\n").encode("utf-8"))
        hook.chmod(0o755)

    def assert_merge_state_restored(self, head, tree):
        self.assertEqual(git(self.root, "rev-parse", "HEAD"), head)
        self.assertEqual(git(self.root, "write-tree"), tree)
        for name in ("MERGE_MSG", "MERGE_MODE"):
            path = Path(git(self.root, "rev-parse", "--git-path", name))
            if not path.is_absolute():
                path = self.root / path
            self.assertTrue(path.exists(), name)

    def assert_retry_succeeds(self, head):
        result = self.run_merge(["a.txt"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "HEAD^@").split(),
                         [head, git(self.root, "rev-parse", "main")])

    def test_unapproved_path_the_base_brought_in_is_refused(self):
        self.start_conflicted_merge()
        self.resolve()
        (self.root / "b.txt").write_text("arbitrary\n", encoding="utf-8")
        git(self.root, "add", "--", "b.txt")
        head = git(self.root, "rev-parse", "HEAD")
        main = git(self.root, "rev-parse", "main")

        result = self.run_merge(["a.txt"])
        self.assert_refused(result, head, "not approved")
        self.assertIn("b.txt", result.stderr)

        result = self.run_merge(["a.txt", "b.txt"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "HEAD^@").split(), [head, main])

    def test_checkout_theirs_resolution_needs_approval(self):
        self.start_conflicted_merge()
        git(self.root, "checkout", "--theirs", "--", "a.txt")
        git(self.root, "add", "--", "a.txt")
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge([]), head, "not approved")
        result = self.run_merge(["a.txt"])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_modify_delete_keep_modified_needs_approval_and_succeeds(self):
        git(self.root, "switch", "-q", "-c", "feature/md", "main~1")
        git(self.root, "rm", "-q", "--", "c.txt")
        git(self.root, "commit", "-qm", "delete c")
        git(self.root, "switch", "-q", "main")
        (self.root / "c.txt").write_text("modified\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "modify c")
        git(self.root, "switch", "-q", "feature/md")
        result = run_git(self.root, "merge", "--no-ff", "--no-commit", "main")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        git(self.root, "add", "--", "c.txt")
        head = git(self.root, "rev-parse", "HEAD")
        main = git(self.root, "rev-parse", "main")

        result = self.run_merge([])
        self.assert_refused(result, head, "not approved")
        self.assertIn("c.txt", result.stderr)

        result = self.run_merge(["c.txt"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "HEAD^@").split(), [head, main])

    def test_unstaged_among_handles_thousands_of_paths(self):
        import commit_exact
        for i in range(3000):
            (self.root / f"f{i:04d}.txt").write_text("x\n", encoding="utf-8")
        git(self.root, "add", "--", ".")
        git(self.root, "commit", "-qm", "many")
        (self.root / "f0007.txt").write_text("changed\n", encoding="utf-8")
        (self.root / "f2999.txt").write_text("changed\n", encoding="utf-8")
        paths = [f"deep/dir/with/a/long/name/f{i:04d}.txt" for i in range(5000)] \
            + [f"f{i:04d}.txt" for i in range(3000)]
        self.assertEqual(commit_exact.unstaged_among(self.root, paths), ["f0007.txt", "f2999.txt"])
        self.assertEqual(commit_exact.unstaged_among(self.root, ["a.txt"]), [])

    def test_resolved_conflict_merge_concludes_with_two_parents(self):
        self.start_conflicted_merge()
        self.resolve()
        head = git(self.root, "rev-parse", "HEAD")
        main = git(self.root, "rev-parse", "main")
        tree = git(self.root, "write-tree")

        result = self.run_merge(["a.txt"])

        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(result.stdout)
        self.assertTrue(report["merge"])
        self.assertEqual(report["parents"], [head, main])
        self.assertEqual(report["sha"], git(self.root, "rev-parse", "HEAD"))
        self.assertEqual(report["branch"], "feature/test")
        self.assertEqual(report["subject"], "merge: sync base (refs #66)")
        self.assertEqual(report["paths"], ["a.txt"])
        self.assertEqual({f["path"] for f in report["files"]}, {"a.txt", "b.txt"})
        self.assertEqual(git(self.root, "rev-parse", "HEAD^@").split(), [head, main])
        self.assertEqual(git(self.root, "rev-parse", "HEAD^{tree}"), tree)
        self.assertFalse(run_git(self.root, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0)
        self.assertEqual(git(self.root, "log", "-1", "--format=%s"), "merge: sync base (refs #66)")
        self.assertEqual(git(self.root, "status", "--short"), "")

    def test_empty_list_concludes_a_clean_no_commit_merge(self):
        self.start_clean_merge()

        result = self.run_merge([])

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["paths"], [])
        self.assertEqual(len(git(self.root, "rev-parse", "HEAD^@").split()), 2)

    def test_empty_list_without_merge_is_still_refused(self):
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_merge([], merge=False)

        self.assert_refused(result, head, "non-empty")

    def test_merge_in_progress_is_refused_without_merge_flag(self):
        self.start_conflicted_merge()
        self.resolve()
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_merge(["a.txt"], merge=False)

        self.assert_refused(result, head, "merge is in progress")
        self.assertTrue(run_git(self.root, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0)

    def test_refuses_when_no_merge_is_in_progress(self):
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge([]), head, "no merge in progress")

    def test_refuses_unmerged_paths(self):
        self.start_conflicted_merge()
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_merge(["a.txt"])

        self.assert_refused(result, head, "unmerged paths")
        self.assertTrue(run_git(self.root, "rev-parse", "-q", "--verify", "MERGE_HEAD").returncode == 0)

    def test_refuses_unrelated_staged_path(self):
        self.start_conflicted_merge()
        self.resolve()
        (self.root / "c.txt").write_text("sneaky\n", encoding="utf-8")
        git(self.root, "add", "--", "c.txt")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_merge(["a.txt"])

        self.assert_refused(result, head, "not approved")
        self.assertTrue(self.merge_head_present())

    def test_unstaged_edit_on_a_staged_unapproved_merge_path_is_refused(self):
        self.start_clean_merge()
        (self.root / "b.txt").write_text("edited after merge\n", encoding="utf-8")
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge([]), head, "unstaged changes")

    def test_refuses_approved_path_with_unstaged_edits(self):
        self.start_conflicted_merge()
        self.resolve()
        (self.root / "a.txt").write_text("edited after staging\n", encoding="utf-8")
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge(["a.txt"]), head, "unstaged changes")

    def test_refuses_approved_path_neither_staged_nor_in_the_merge(self):
        self.start_conflicted_merge()
        self.resolve()
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_merge(["a.txt", "c.txt"])

        self.assert_refused(result, head, "do not differ from git's automatic merge")

    def test_refuses_merge_of_a_non_base_branch(self):
        git(self.root, "switch", "-q", "-c", "side", "main~1")
        (self.root / "c.txt").write_text("side\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "side")
        git(self.root, "switch", "-q", "feature/test")
        result = run_git(self.root, "merge", "--no-ff", "--no-commit", "side")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge([]), head, "not a merge of the base branch")

    def test_refuses_octopus_merge(self):
        git(self.root, "switch", "-q", "-c", "side", "main~1")
        (self.root / "c.txt").write_text("side\n", encoding="utf-8")
        git(self.root, "commit", "-qam", "side")
        git(self.root, "switch", "-q", "-c", "feature/oct", "main~1")
        result = run_git(self.root, "merge", "--no-ff", "--no-commit", "main", "side")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge([]), head, "octopus")

    def test_parse_merge_heads(self):
        import commit_exact
        self.assertEqual(commit_exact.parse_merge_heads("abc\n"), "abc")
        with self.assertRaises(commit_exact.CommitError):
            commit_exact.parse_merge_heads("abc\ndef\n")
        with self.assertRaises(commit_exact.CommitError):
            commit_exact.parse_merge_heads("\n")

    def test_refuses_protected_branch(self):
        self.config["git"]["protected_branches"].append("feature/test")
        self.write_config()
        self.start_conflicted_merge()
        self.resolve()
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge(["a.txt"]), head, "protected branch")

    def test_refuses_identity_mismatch(self):
        self.config["git"]["identity"] = {"name": "Expected User", "email": "test@example.com"}
        self.write_config()
        self.start_conflicted_merge()
        self.resolve()
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge(["a.txt"]), head, "configured identity")

    def test_refuses_empty_message(self):
        self.start_conflicted_merge()
        self.resolve()
        head = git(self.root, "rev-parse", "HEAD")
        (Path(self.tmp.name) / "message.txt").write_text("  \n", encoding="utf-8")

        self.assert_refused(self.run_merge(["a.txt"]), head, "must not be empty")

    def test_hook_that_changes_the_index_is_rolled_back(self):
        self.start_conflicted_merge()
        self.resolve()
        self.write_hook("pre-commit", "echo extra > c.txt\ngit add -- c.txt")
        head = git(self.root, "rev-parse", "HEAD")
        tree = git(self.root, "write-tree")

        result = self.run_merge(["a.txt"])

        self.assert_refused(result, head, "rolled back")
        self.assert_merge_state_restored(head, tree)
        self.assertIn("hook changed the index or tree", result.stderr)
        self.assertIn("merge is in progress again", result.stderr)
        self.assertEqual(result.stderr.count("rolled back"), 1)
        self.assertEqual(git(self.root, "rev-parse", "MERGE_HEAD"), git(self.root, "rev-parse", "main"))
        self.assertIn("a.txt", git(self.root, "diff", "--cached", "--name-only"))
        self.write_hook("pre-commit", "exit 0")
        self.assert_refused(self.run_merge(["a.txt"], merge=False), head, "merge is in progress")
        self.assert_retry_succeeds(head)

    def test_wrong_parents_are_rolled_back_and_restored(self):
        self.start_conflicted_merge()
        self.resolve()
        self.write_hook("post-commit", "t=$(git rev-parse 'HEAD^{tree}')\n"
                        "n=$(git commit-tree -p HEAD^1 -m x $t)\ngit update-ref HEAD $n")
        head = git(self.root, "rev-parse", "HEAD")
        tree = git(self.root, "write-tree")

        result = self.run_merge(["a.txt"])

        self.assert_refused(result, head, "merge commit parents")
        self.assertIn("rolled back", result.stderr)
        self.assertEqual(git(self.root, "rev-parse", "MERGE_HEAD"), git(self.root, "rev-parse", "main"))
        self.assert_merge_state_restored(head, tree)
        self.write_hook("post-commit", "exit 0")
        self.assert_retry_succeeds(head)

    def test_head_changed_after_the_merge_commit_is_not_rolled_back(self):
        self.start_conflicted_merge()
        self.resolve()
        self.write_hook("post-commit", "git -c core.hooksPath=no-hooks commit -q --allow-empty -m extra")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_merge(["a.txt"])

        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("HEAD changed", result.stderr)
        self.assertIn("nothing was rolled back", result.stderr)
        self.assertNotEqual(git(self.root, "rev-parse", "HEAD"), head)

    def test_roll_back_failure_modes(self):
        import commit_exact
        head = git(self.root, "rev-parse", "HEAD")
        with self.assertRaises(commit_exact.CommitError) as ctx:
            commit_exact.roll_back(self.root, head, git(self.root, "rev-parse", "main"), "boom",
                                   note="NOTE", fail_note="FAILNOTE")
        self.assertIn("also failed", str(ctx.exception))
        self.assertIn("FAILNOTE", str(ctx.exception))
        self.assertNotIn("NOTE;", str(ctx.exception))

        def broken():
            raise commit_exact.CommitError("disk full")

        with self.assertRaises(commit_exact.CommitError) as ctx:
            commit_exact.roll_back(self.root, git(self.root, "rev-parse", "HEAD^"), head, "boom",
                                   restore=broken)
        self.assertIn("restoring the merge state failed", str(ctx.exception))
        self.assertIn("disk full", str(ctx.exception))

    def test_conflict_resolution_requires_approval(self):
        self.start_conflicted_merge()
        self.resolve()
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge([]), head, "not approved")
        self.assertTrue(self.merge_head_present())
        self.assertEqual(git(self.root, "show", ":a.txt"), "resolved")

    def test_unresolved_conflict_content_is_refused(self):
        self.start_conflicted_merge()
        git(self.root, "add", "--", "a.txt")
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge(["a.txt"]), head, "unresolved content")
        self.assert_refused(self.run_merge([]), head, "unresolved content")

    def test_hand_edited_merge_path_needs_approval(self):
        self.start_clean_merge()
        (self.root / "a.txt").write_text("hand edit\n", encoding="utf-8")
        git(self.root, "add", "--", "a.txt")
        head = git(self.root, "rev-parse", "HEAD")

        result = self.run_merge([])
        self.assert_refused(result, head, "not approved")
        self.assertIn("a.txt", result.stderr)
        result = self.run_merge(["a.txt", "b.txt"])
        self.assert_refused(result, head, "do not differ from git's automatic merge")
        self.assertIn("b.txt", result.stderr)

        git(self.root, "checkout", "HEAD", "--", "a.txt")
        self.assert_refused(self.run_merge([]), head, "not approved")

        result = self.run_merge(["a.txt"])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_remote_tracking_base_is_authoritative(self):
        self.start_clean_merge()
        head = git(self.root, "rev-parse", "HEAD")
        git(self.root, "update-ref", "refs/remotes/origin/main", git(self.root, "rev-parse", "main~1"))

        self.assert_refused(self.run_merge([]), head, "contained in origin/main")

        git(self.root, "update-ref", "refs/remotes/origin/main", git(self.root, "rev-parse", "main"))
        result = self.run_merge([])
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_non_string_base_branch_is_refused(self):
        self.start_clean_merge()
        head = git(self.root, "rev-parse", "HEAD")
        for value in (5, ["main"]):
            self.config["repo"]["base_branch"] = value
            self.write_config()
            self.assert_refused(self.run_merge([]), head, "must be a string")

    def test_relative_paths_are_resolved_against_the_invocation_directory(self):
        self.start_clean_merge()

        result = self.run_merge([], relative=True)

        self.assertEqual(result.returncode, 0, result.stderr)

    def test_parse_merge_tree(self):
        import commit_exact
        tree = "a" * 40
        self.assertEqual(commit_exact.parse_merge_tree(tree + "\0"), (tree, set()))
        self.assertEqual(commit_exact.parse_merge_tree(f"{tree}\0x\0y\0x\0"), (tree, {"x", "y"}))
        self.assertEqual(commit_exact.parse_merge_tree(f"{tree}\0x\0\0info"), (tree, {"x"}))
        with self.assertRaises(commit_exact.CommitError):
            commit_exact.parse_merge_tree("nothex\0x\0")

    def test_unresolvable_base_branch_is_refused(self):
        self.start_clean_merge()
        del self.config["repo"]
        self.write_config()
        head = git(self.root, "rev-parse", "HEAD")

        self.assert_refused(self.run_merge([]), head, "repo.base_branch")


if __name__ == "__main__":
    unittest.main(verbosity=1)
