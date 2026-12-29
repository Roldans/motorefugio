#!/usr/bin/env python3
"""Self-test for the env guard (stdlib unittest). Run: python .claude/scripts/test_env_guard.py"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
import env_guard as eg  # noqa: E402

SCRIPT = HERE / "env_guard.py"

BLOCKED = [
    ".env", ".env.local", ".env.prod", ".env.dev", ".env.uat", ".env.qa", ".env.docker", ".env.secrets",
    ".env.backup", ".env.bak", ".env.old", ".env.live", ".env.production", ".env.production.bak",
    ".env.staging.old", ".env.example.local", ".ENV.PROD", "./.env", "apps/web/.env",
    "C:\\repo\\.env.prod", "C:\\repo\\apps\\web\\.env",
    ".env::$DATA", ".env:x", ".env .", ".env.prod.", ".env.prod ", "C:.env.prod", ".env.prod::$DATA",
    ".env.prod/", "a/.env/", "a\\.env.local\\",
    "C:\\p\\.env\\.", "/p/.env/.", "/p/.env/./", ".env\\x\\..", ".env\\.\\.", "a/b/../.env.prod", ".env.prod\\. .",
]

# `.envrc` does not start with `.env.`, so it is allowed by design (it is not an env-file name).
READABLE = [
    ".env.example", ".env.sample", ".env.template", ".env.dist", ".ENV.EXAMPLE", "docs/.env.example",
    "C:\\repo\\.env.sample", ".env.example.", ".env.example::$DATA", "README.md", ".envrc", "env.prod", "src/environment.py",
    "a/.env/lib/x.py", ".env/../README.md", "docs/.env.example/.",
]

GLOB_BLOCKED = [r'!a\{b,.env', r'!a\{,.env', r'!a\{b,.env,x\}', r'!fixtures\/**',
    "!x\\ .env", "!x\\,.env.prod", "!x\\\t.env", "!x\ufeff.env", "!x\u200b.env", "!x\u00a0.env",
    ".env*", "**/.env.prod", ".env.prod", ".*", "*", "{*.py,.env*}", ".ENV*", "**", "[.]env*", ".e?v*",
    ".env.{prod,bak}", "*.{prod,py}", ".env{,.prod}", "{.env.prod}", "{a,{b,.env*}}", ".env.{prod",
    "a}.py", "{a,b}" * 9, ".env.development.local", ".env.production.local", ".env.secrets", ".env.sec*",
    ".env.aws", ".env.exam*", ".e*", ".en?", ".env", "**/.env.prod/", "*.secrets", "*.local", ".env.example*",
    "a" * 1025, "{" * 9 + ".env" + "}" * 9,
    "!x .env", "!x,.env.prod", "*.py .env.prod", "!a/** .env*", "{!a,.env*}", "!{a,b}/** *",
    "!" + "a" * 1025, "!" + "{a," * 9 + "b" + "}" * 9, "!{a", "!a}",
    "[.\u200b!]env", "[.\u00a0!]env", "**/[a\u200b!]/.env", "[. !]env", "!a[{],.env,[}]", "!a\nb", "!a[b]/**"]
GLOB_ALLOWED = ["*.py", "**/*.ts", ".env.example", "src/**/*.md", "*.md", "{*.py,*.md}", "src/{a,b}/*.ts",
    ".envrc*", "src/.envrc", "*.json", ".envrc",
    "!**/fixtures/**", "!fixtures/**", "!fixtures", "!.git/**", "!node_modules/**", "!**/*.snap", "!*", "!**",
    "!{a,b}/**", "!src/{a,b}/**", "*.py !fixtures/**",
    "!fixtures/**,!**/*.snap", "*.py\t!fixtures/**"]

DENY_NAMES = [".env", ".env.local", ".env.*.local", ".env.development", ".env.test", ".env.production",
              ".env.staging", ".env.ci"]


def run(payload) -> subprocess.CompletedProcess:
    data = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    return subprocess.run([sys.executable, str(SCRIPT)], input=data, capture_output=True, timeout=30)


class PolicyTests(unittest.TestCase):
    def test_blocked_paths_for_read_and_grep(self):
        for p in BLOCKED:
            with self.subTest(p):
                self.assertTrue(eg.decide("Read", {"file_path": p}))
                self.assertTrue(eg.decide("Grep", {"path": p, "pattern": "x"}))

    def test_readable_paths(self):
        for p in READABLE:
            with self.subTest(p):
                self.assertIsNone(eg.decide("Read", {"file_path": p}))
                self.assertIsNone(eg.decide("Grep", {"path": p, "pattern": "x"}))

    def test_grep_glob_blocked(self):
        for g in GLOB_BLOCKED:
            with self.subTest(g):
                self.assertTrue(eg.decide("Grep", {"pattern": "KEY", "glob": g}))
                self.assertTrue(eg.decide("Grep", {"pattern": ".", "path": ".", "glob": g}))

    def test_grep_glob_allowed(self):
        for g in GLOB_ALLOWED:
            with self.subTest(g):
                self.assertIsNone(eg.decide("Grep", {"pattern": "x", "path": ".", "glob": g}))
        self.assertIsNone(eg.decide("Grep", {"pattern": "x"}))
        self.assertIsNone(eg.decide("Grep", {"pattern": "x", "path": "."}))

    def test_other_tools_and_shapes_are_allowed(self):
        self.assertIsNone(eg.decide("Bash", {"command": "cat .env"}))
        self.assertIsNone(eg.decide("Write", {"file_path": ".env"}))
        self.assertIsNone(eg.decide("Grep", {"pattern": "x"}))
        self.assertIsNone(eg.decide("Read", {}))
        self.assertIsNone(eg.decide("Read", None))
        self.assertIsNone(eg.decide("Read", {"file_path": 5}))


class ProcessTests(unittest.TestCase):
    def test_blocked_exits_2_with_reason(self):
        r = run({"tool_name": "Read", "tool_input": {"file_path": "apps/web/.env.prod"}})
        self.assertEqual(r.returncode, 2)
        self.assertIn(b"env guard", r.stderr)

    def test_allowed_exits_0(self):
        r = run({"tool_name": "Read", "tool_input": {"file_path": ".env.example"}})
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stderr, b"")

    def test_grep_path(self):
        self.assertEqual(run({"tool_name": "Grep", "tool_input": {"path": ".env.bak", "pattern": "k"}}).returncode, 2)
        self.assertEqual(run({"tool_name": "Grep", "tool_input": {"pattern": "k"}}).returncode, 0)

    def test_grep_glob_process(self):
        r = run({"tool_name": "Grep", "tool_input": {"pattern": ".", "path": ".", "glob": ".env*"}})
        self.assertEqual(r.returncode, 2)
        self.assertEqual(run({"tool_name": "Grep", "tool_input": {"pattern": ".", "glob": "*.py"}}).returncode, 0)

    def test_negated_glob_process(self):
        r = run({"tool_name": "Grep", "tool_input": {"pattern": ".", "glob": "!**/fixtures/**"}})
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stderr, b"")
        r = run({"tool_name": "Grep", "tool_input": {"pattern": ".", "glob": "!fixtures/** .env*"}})
        self.assertEqual(r.returncode, 2)
        r = run({"tool_name": "Grep", "tool_input": {"pattern": ".", "glob": "[.\u200b!]env"}})
        self.assertEqual(r.returncode, 2)
        self.assertIn(b"env guard", r.stderr)
        r = run({"tool_name": "Grep", "tool_input": {"pattern": ".", "glob": "*.py !fixtures/**"}})
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stderr, b"")

    def test_exclusion_exempt(self):
        for text in ("!a", "*.py !b", "!a,!b", "a\tb"):
            with self.subTest(text):
                self.assertTrue(eg.exclusion_exempt(text))
        for text in ("[a]", "a]", "a\nb", "a\u200bb", "a\u00a0b", "a\rb"):
            with self.subTest(text):
                self.assertFalse(eg.exclusion_exempt(text))

    def test_deep_brace_glob_exits_2(self):
        glob = "{" * 5000 + ".env.prod" + "}" * 5000
        r = run({"tool_name": "Grep", "tool_input": {"pattern": ".", "glob": glob}})
        self.assertEqual(r.returncode, 2)
        self.assertNotIn(b"Traceback", r.stderr)

    def test_internal_error_fails_closed(self):
        code = ("import sys, io, env_guard as eg\n"
                "def boom(*a): raise RuntimeError('x')\n"
                "eg.decide = boom\n"
                "sys.stdin = io.TextIOWrapper(io.BytesIO(b'{\"tool_name\": \"Read\", \"tool_input\": {}}'))\n"
                "sys.exit(eg.main())\n")
        r = subprocess.run([sys.executable, "-c", code], cwd=str(HERE), capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 2)

    def test_deeply_nested_json_fails_closed(self):
        for raw in (b"[" * 200000, b'{"a":' * 100000):
            with self.subTest(raw[:6]):
                r = run(raw)
                self.assertEqual(r.returncode, 2)
                self.assertNotIn(b"Traceback", r.stderr)

    def test_echoed_value_is_truncated(self):
        glob = "src/" + "a/" * 5000 + "**"
        msg = eg.decide("Grep", {"pattern": "x", "glob": glob})
        self.assertTrue(msg)
        self.assertLess(len(msg), 600)
        self.assertIn("extension glob", msg)
        self.assertLess(len(eg.decide("Read", {"file_path": "a/" * 5000 + ".env"})), 400)

    def test_other_tool_exits_0(self):
        self.assertEqual(run({"tool_name": "Bash", "tool_input": {"command": "ls"}}).returncode, 0)

    def test_garbage_stdin_fails_closed(self):
        for raw in (b"not json", b"", b"[1, 2]", b"null", b"\xff\xfe\x00"):
            with self.subTest(raw):
                self.assertEqual(run(raw).returncode, 2)

    def test_bom_and_utf16_input_is_decoded(self):
        payload = json.dumps({"tool_name": "Read", "tool_input": {"file_path": ".env.prod"}})
        self.assertEqual(run(b"\xef\xbb\xbf" + payload.encode("utf-8")).returncode, 2)
        self.assertEqual(run(payload.encode("utf-16")).returncode, 2)


class WiringTests(unittest.TestCase):
    def setUp(self):
        self.settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))

    def test_hook_registered_for_read_and_grep(self):
        groups = [g for g in self.settings["hooks"]["PreToolUse"]
                  if any("env_guard.py" in h.get("command", "") for h in g.get("hooks", []))]
        self.assertEqual(len(groups), 1)
        tools = groups[0]["matcher"].split("|")
        self.assertIn("Read", tools)
        self.assertIn("Grep", tools)

    def test_explicit_denies_remain_and_glob_is_absent(self):
        denied = set(self.settings["permissions"]["deny"])
        for name in DENY_NAMES:
            self.assertIn(f"Read(./{name})", denied)
        # A deny rule always beats an allow, so `Read(./.env.*)` would also block `.env.example`;
        # the hook's allow-list handles the open-ended remainder instead.
        self.assertNotIn("Read(./.env.*)", denied)
        self.assertNotIn("Read(./.env.example)", denied)

    def test_files_are_lf_only(self):
        for p in (SCRIPT, Path(__file__), ROOT / ".claude" / "settings.json"):
            self.assertNotIn(b"\r", p.read_bytes(), p.name)


if __name__ == "__main__":
    unittest.main()
