#!/usr/bin/env python3
"""Tests for the experimental plugin generator (stdlib unittest).

Run: python .claude/scripts/test_plugin.py

These tests prove the generated tree matches the sources and keeps private files out. They do NOT prove that
Claude Code accepts the layout; that is documented as UNVERIFIED (see the README and docs/P9-dry-run.md).
"""
import contextlib
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import build_plugin as bp  # noqa: E402
import validate  # noqa: E402

GENERATED = {".claude-plugin/plugin.json", "hooks/hooks.json", "LICENSE", bp.MARKER}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_hashes(base: Path) -> dict:
    return {p.relative_to(base).as_posix(): digest(p) for p in sorted(base.rglob("*")) if p.is_file()}


def copy_sources(tmp: Path) -> Path:
    """A temp repo holding only what the generator reads (never the real private files)."""
    dst = tmp / "repo"
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc", "kingdom.config.local.json",
                                    "settings.local.json", "state")
    shutil.copytree(ROOT / ".claude", dst / ".claude", ignore=ignore)
    shutil.copytree(ROOT / ".claude-plugin", dst / ".claude-plugin")
    shutil.copyfile(ROOT / "LICENSE", dst / "LICENSE")
    return dst


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


class ManifestTests(unittest.TestCase):
    def test_real_manifest_is_valid(self):
        data = json.loads((ROOT / bp.MANIFEST_REL).read_text(encoding="utf-8"))
        self.assertEqual(bp.manifest_problems(data), [])
        self.assertEqual(bp.load_manifest(ROOT), data)

    def test_manifest_declares_mit_and_license_file_exists(self):
        data = json.loads((ROOT / bp.MANIFEST_REL).read_text(encoding="utf-8"))
        self.assertEqual(data.get("license"), "MIT")
        text = (ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("MIT License"))
        self.assertNotIn(b"\r", (ROOT / "LICENSE").read_bytes())

    def test_wrong_or_empty_license_is_a_problem(self):
        data = json.loads((ROOT / bp.MANIFEST_REL).read_text(encoding="utf-8"))
        for bad in ("", "GPL-3.0", None, 5):
            with self.subTest(bad=bad):
                self.assertTrue(any("license" in p for p in bp.manifest_problems({**data, "license": bad})))

    def test_bad_manifests_are_reported(self):
        good = json.loads((ROOT / bp.MANIFEST_REL).read_text(encoding="utf-8"))
        for label, patch, needle in (("name", {"name": "Kingdom_Code"}, "kebab-case"),
                                     ("version", {"version": "1.0"}, "semver"),
                                     ("description", {"description": " "}, "description"),
                                     ("author", {"author": {}}, "author"),
                                     ("author type", {"author": "someone"}, "author")):
            with self.subTest(label):
                self.assertTrue(any(needle in p for p in bp.manifest_problems({**good, **patch})))
        self.assertTrue(bp.manifest_problems([]))

    def test_manifest_has_no_personal_or_org_specifics(self):
        text = (ROOT / bp.MANIFEST_REL).read_text(encoding="utf-8")
        self.assertNotIn("@", text)
        self.assertNotIn("http", text)
        self.assertNotIn(b"\r", (ROOT / bp.MANIFEST_REL).read_bytes())


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmpdir = Path(self.tmp.name)
        self.repo = copy_sources(self.tmpdir)
        self.out = self.tmpdir / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def test_output_hashes_equal_the_sources(self):
        written = bp.build(self.repo, self.out)
        got = tree_hashes(self.out)
        self.assertEqual(sorted(got), written)
        expected = {rel.as_posix(): digest(src) for src, rel in bp.source_files(self.repo)}
        for rewritten in bp.REWRITTEN_AGENTS:
            self.assertNotEqual(got[rewritten], expected[rewritten], rewritten)
            expected[rewritten] = got[rewritten]
        self.assertEqual({k: v for k, v in got.items() if k not in GENERATED}, expected)
        for top in ("agents", "commands", "skills"):
            self.assertTrue(any(k.startswith(top + "/") for k in expected), top)
        self.assertEqual({p.split("/")[0] for p in expected}, {"agents", "commands", "skills", "scripts"})

    def test_real_tree_builds_byte_identical_copies(self):
        bp.build(ROOT, self.out)
        for rel in ("agents/planner.md", "commands/issue.md", "skills/dev-flow/SKILL.md",
                    "scripts/git_guard.py", "scripts/commit_exact.py"):
            src = ROOT / ".claude" / rel
            self.assertEqual((self.out / rel).read_bytes(), src.read_bytes(), rel)

    def test_readonly_guard_is_shipped_byte_identical_and_runs(self):
        import subprocess
        bp.build(ROOT, self.out)
        shipped = self.out / "scripts" / "readonly_guard.py"
        self.assertEqual(shipped.read_bytes(), (ROOT / ".claude" / "scripts" / "readonly_guard.py").read_bytes())
        for cmd, code in (("git status", 0), ("rm x", 2)):
            r = subprocess.run([sys.executable, str(shipped)], input=json.dumps({"tool_input": {"command": cmd}}),
                               capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, code, (cmd, r.stderr))

    def test_readonly_agents_point_at_the_plugin_root(self):
        bp.build(ROOT, self.out)
        for rel in bp.REWRITTEN_AGENTS:
            src = (ROOT / ".claude" / rel).read_bytes()
            got = (self.out / rel).read_bytes()
            self.assertIn(bp.GUARD_PLUGIN_PATH, got, rel)
            self.assertNotIn(b"$CLAUDE_PROJECT_DIR", got, rel)
            self.assertNotIn(b"\r", got, rel)
            self.assertEqual(got, src.replace(bp.GUARD_SRC_PATH, bp.GUARD_PLUGIN_PATH), rel)

    def test_build_fails_when_an_agent_lacks_the_guard_path(self):
        target = self.repo / ".claude" / "agents" / "reviewer.md"
        target.write_bytes(target.read_bytes().replace(bp.GUARD_SRC_PATH, b"x/readonly_guard.py"))
        with self.assertRaises(bp.BuildError):
            bp.build(self.repo, self.out)
        self.assertFalse(self.out.exists())

    def test_license_is_copied_byte_identical(self):
        bp.build(self.repo, self.out)
        self.assertEqual((self.out / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())

    def test_manifest_and_hooks_are_generated(self):
        bp.build(self.repo, self.out)
        manifest = json.loads((self.out / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest, bp.load_manifest(self.repo))
        hooks = json.loads((self.out / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        group = hooks["hooks"]["PreToolUse"][0]
        self.assertEqual(group["matcher"], "Bash|PowerShell")
        command = group["hooks"][0]["command"]
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/scripts/git_guard.py", command)
        for name in (*bp.HOOK_SCRIPTS, *bp.SUPPORT_SCRIPTS):
            self.assertTrue((self.out / "scripts" / name).is_file(), name)
        for generated in (".claude-plugin/plugin.json", "hooks/hooks.json"):
            self.assertNotIn(b"\r", (self.out / generated).read_bytes(), generated)

    def test_private_and_local_files_are_excluded(self):
        planted = [".claude/skills/dev-flow/kingdom.config.local.json",
                   ".claude/commands/settings.local.json", ".claude/agents/state/leftover.md",
                   ".claude/skills/dev-flow/__pycache__/x.pyc", ".claude/skills/dev-flow/stray.pyc",
                   ".claude/state/session.json", ".claude/settings.local.json",
                   "kingdom.config.local.json"]
        for rel in planted:
            write(self.repo / rel, "PRIVATE-CANARY\n")
        bp.build(self.repo, self.out)
        got = tree_hashes(self.out)
        for rel in planted:
            self.assertNotIn(rel.removeprefix(".claude/"), got, rel)
        for rel in got:
            self.assertNotIn("PRIVATE-CANARY", (self.out / rel).read_text(encoding="utf-8", errors="ignore"), rel)
        names = {Path(k).name for k in got}
        self.assertFalse(names & bp.EXCLUDED_NAMES)
        self.assertFalse([k for k in got if "__pycache__" in k or k.endswith(".pyc") or "/state/" in k])

    def test_rebuild_is_idempotent_and_removes_stale_files(self):
        bp.build(self.repo, self.out)
        first = tree_hashes(self.out)
        write(self.out / "stale.txt", "old\n")
        bp.build(self.repo, self.out)
        self.assertEqual(tree_hashes(self.out), first)

    def test_sources_changes_flow_into_a_rebuild(self):
        bp.build(self.repo, self.out)
        target = self.repo / ".claude/commands/issue.md"
        write(target, target.read_text(encoding="utf-8") + "\nextra line\n")
        bp.build(self.repo, self.out)
        self.assertEqual((self.out / "commands/issue.md").read_bytes(), target.read_bytes())

    def test_refuses_a_directory_it_did_not_create(self):
        foreign = write(self.out / "mine.txt", "keep me\n")
        with self.assertRaises(bp.BuildError):
            bp.build(self.repo, self.out)
        self.assertEqual(foreign.read_text(encoding="utf-8"), "keep me\n")
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["mine.txt"])

    def test_empty_existing_directory_is_accepted_and_marker_is_written(self):
        self.out.mkdir()
        bp.build(self.repo, self.out)
        self.assertTrue((self.out / bp.MARKER).is_file())

    def test_refuses_unsafe_output_locations(self):
        for bad in (self.repo, self.repo / ".claude", self.repo / ".claude" / "agents", self.tmpdir):
            with self.subTest(str(bad.relative_to(self.tmpdir))):
                with self.assertRaises(bp.BuildError):
                    bp.build(self.repo, bad)
        self.assertTrue(any((self.repo / ".claude" / "agents").glob("*.md")))

    def test_invalid_manifest_stops_the_build_before_writing(self):
        write(self.repo / bp.MANIFEST_REL, json.dumps({"name": "Bad Name"}))
        with self.assertRaises(bp.BuildError):
            bp.build(self.repo, self.out)
        self.assertFalse(self.out.exists())

    def test_cli_exit_codes(self):
        buf, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
            self.assertEqual(bp.main(["--root", str(self.repo), "--out", str(self.out)]), 0)
            write(self.tmpdir / "foreign" / "f.txt", "x\n")
            self.assertEqual(bp.main(["--root", str(self.repo), "--out", str(self.tmpdir / "foreign")]), 2)
        self.assertIn("unverified", buf.getvalue())
        self.assertIn("refused", err.getvalue())


class ContractTests(unittest.TestCase):
    def test_dist_is_gitignored(self):
        lines = [ln.strip() for ln in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()]
        self.assertIn("dist/", lines)

    def test_instruction_files_do_not_cite_the_generator(self):
        for f in (ROOT / ".claude").rglob("*.md"):
            self.assertNotIn("build_plugin", f.read_text(encoding="utf-8"), f.relative_to(ROOT).as_posix())

    def test_generator_and_tests_are_lf(self):
        for name in ("build_plugin.py", "test_plugin.py"):
            self.assertNotIn(b"\r", (HERE / name).read_bytes(), name)


if __name__ == "__main__":
    unittest.main(verbosity=1)
