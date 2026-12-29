#!/usr/bin/env python3
"""Reference-rot tests (stdlib unittest): each kind of dangling weak reference must make validate.py fail.

Run: python .claude/scripts/test_reference_rot.py

For every row in ROWS a FRESH temp copy of the repo gets exactly one mutation, then validate.py (the copy's own
script) runs as a subprocess. Each row asserts exit code 1 AND an exact message substring. A clean baseline copy
must pass first, the kinds are listed in KINGDOM_REF_KINDS with a coverage guard, and a mutation-validity check
shows the config-key row stops detecting once check 5k is stripped from a copy of validate.py.
The real tree is never modified (validate.py and kingdom.config.json are hashed before and after).
"""
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
import validate  # noqa: E402

KINGDOM_REF_KINDS = ("missing-agent", "missing-command", "missing-skill", "missing-context-file", "alias-drift",
                     "orphan-context", "helper-subcommand", "config-key")
# validate.py functions that implement each kind; renaming one without updating this table fails the guard
KIND_CHECKS = {"missing-agent": "check_references", "missing-command": "check_references",
               "missing-skill": "path_ref_errors", "missing-context-file": "path_ref_errors",
               "alias-drift": "conclave_contract_errors", "orphan-context": "conclave_contract_errors",
               "helper-subcommand": "conclave_contract_errors", "config-key": "config_key_ref_errors"}

ISSUE = ".claude/commands/issue.md"
DEVFLOW = ".claude/skills/dev-flow/SKILL.md"
CONCLAVE_SKILL = ".claude/skills/conclave/SKILL.md"
ALIAS = ".claude/commands/deliberate.md"
NL = chr(10)
COPY_IGNORE = shutil.ignore_patterns(".git", "__pycache__", "node_modules", "dist", "tmp", "kingdom.config.local.json",
                                     "settings.local.json", "state")


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def append(rel: str, text: str):
    def go(root: Path) -> Path:
        f = root / rel
        f.write_text(f.read_text(encoding="utf-8") + NL + text + NL, encoding="utf-8", newline="\n")
        return f
    return go


def sub_line(rel: str, pattern: str, repl: str):
    def go(root: Path) -> Path:
        f = root / rel
        f.write_text(re.sub(pattern, repl, f.read_text(encoding="utf-8"), count=1, flags=re.M), encoding="utf-8",
                     newline="\n")
        return f
    return go


def create(rel: str, text: str):
    def go(root: Path) -> Path:
        f = root / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8", newline="\n")
        return f
    return go


# (kind, mutator, exact message substring validate.py must print)
ROWS = (
    ("missing-agent", append(ISSUE, "Ask `ghost-writer`."), "references unknown agent `ghost-writer`"),
    ("missing-command", append(ISSUE, "Run `/nope`."), "references unknown command /nope"),
    ("missing-skill", append(DEVFLOW, "See `.claude/skills/ghost/SKILL.md`."),
     "references missing path .claude/skills/ghost/SKILL.md"),
    ("missing-context-file", append(DEVFLOW, "See `.claude/context/retrospective/ghost.md`."),
     "references missing path .claude/context/retrospective/ghost.md"),
    ("alias-drift", sub_line(ALIAS, r"^allowed-tools:.*$", "allowed-tools: Read"),
     "alias allowed-tools differs from /conclave"),
    ("orphan-context", create(".claude/context/conclave/zz-orphan.md", "Nothing refers here." + NL),
     "zz-orphan.md: not referenced by the conclave skill"),
    ("helper-subcommand", append(CONCLAVE_SKILL, "Run `python .claude/scripts/conclave_tools.py ghost-sub`."),
     "unknown conclave_tools.py subcommand 'ghost-sub'"),
    ("config-key", append(ISSUE, "Run `python .claude/scripts/config_resolver.py --get ghost.key`."),
     "cites unknown config key 'ghost.key'"),
)


def clean_env() -> dict:
    env = {k: v for k, v in os.environ.items()
           if k != "CLAUDE_PROJECT_DIR"}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def run_validate(root: Path):
    res = subprocess.run([sys.executable, str(root / ".claude" / "scripts" / "validate.py")], capture_output=True,
                         text=True, encoding="utf-8", env=clean_env(), timeout=300)
    return res.returncode, res.stdout + res.stderr


class RotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.real_hashes = {rel: sha(ROOT / rel) for rel in (".claude/scripts/validate.py", "kingdom.config.json", ISSUE)}
        cls.tmp = tempfile.TemporaryDirectory()
        cls.base = Path(cls.tmp.name)
        cls.counter = 0
        code, out = run_validate(cls.fresh())
        if code != 0:  # fail loudly: a mutation test on a failing baseline proves nothing, and a skip would hide it
            cls.tmp.cleanup()
            raise RuntimeError("baseline copy does not pass validate.py; refusing to run mutations: " + out[:400])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
        for rel, digest in cls.real_hashes.items():
            assert sha(ROOT / rel) == digest, f"the real tree was modified: {rel}"

    @classmethod
    def fresh(cls) -> Path:
        cls.counter += 1
        dst = cls.base / f"copy{cls.counter}"
        shutil.copytree(ROOT, dst, ignore=COPY_IGNORE)
        return dst

    def test_baseline_passes_and_uses_the_copy_scripts(self):
        root = self.fresh()
        code, out = run_validate(root)
        self.assertEqual(code, 0, out)
        self.assertIn("OK:", out)

    def test_every_kind_fails_with_its_message(self):
        for kind, mutate, needle in ROWS:
            with self.subTest(kind):
                root = self.fresh()
                code, out = run_validate(root)
                self.assertEqual(code, 0, f"baseline for {kind}: {out[:300]}")
                target = mutate(root)
                self.assertTrue(target.is_file(), kind)
                code, out = run_validate(root)
                self.assertEqual(code, 1, f"{kind}: exit {code}, output: {out[:400]}")
                self.assertIn(needle, out, f"{kind}: {out[:400]}")

    def test_each_mutator_actually_changes_its_target(self):
        for kind, mutate, _ in ROWS:
            with self.subTest(kind):
                root = self.fresh()
                tracked = {p.relative_to(root).as_posix(): sha(p) for p in (root / ".claude").rglob("*") if p.is_file()}
                target = mutate(root)
                rel = target.relative_to(root).as_posix()
                self.assertTrue(rel not in tracked or tracked[rel] != sha(target), f"{kind} did not change {rel}")

    def test_coverage_guard_every_kind_has_exactly_one_row(self):
        row_kinds = [kind for kind, _, _ in ROWS]
        self.assertEqual(len(row_kinds), len(set(row_kinds)), "duplicate row")
        self.assertEqual(sorted(row_kinds), sorted(KINGDOM_REF_KINDS))
        self.assertEqual(sorted(KIND_CHECKS), sorted(KINGDOM_REF_KINDS))
        self.assertEqual(len(KINGDOM_REF_KINDS), 8)
        for kind, fn in KIND_CHECKS.items():
            self.assertTrue(callable(getattr(validate, fn, None)), f"{kind}: validate.{fn} is gone")

    def test_mutation_validity_without_check_5k_the_config_key_row_is_not_detected(self):
        row = next(r for r in ROWS if r[0] == "config-key")
        root = self.fresh()
        script = root / ".claude" / "scripts" / "validate.py"
        before = script.read_text(encoding="utf-8")
        stripped = before.replace("        errors.extend(config_key_ref_errors(ROOT))" + NL, "")
        self.assertNotEqual(before, stripped, "check 5k call not found in validate.py main(); update this test")
        script.write_text(stripped, encoding="utf-8", newline="\n")
        row[1](root)
        code, out = run_validate(root)
        self.assertEqual(code, 0, f"the config-key mutation was still caught without 5k: {out[:300]}")
        self.assertNotIn(row[2], out)

    def test_real_tree_is_untouched(self):
        for rel, digest in self.real_hashes.items():
            self.assertEqual(sha(ROOT / rel), digest, rel)


if __name__ == "__main__":
    unittest.main(verbosity=1)
