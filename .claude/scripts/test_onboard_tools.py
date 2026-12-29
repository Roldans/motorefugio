#!/usr/bin/env python3
"""Tests for onboard_tools.py and the onboard static contract (stdlib unittest).

Run: python .claude/scripts/test_onboard_tools.py

StaticContractTests read instruction files owned by the instruction-file slice (skill, command, context doc).
Their method names carry the marker `sliceA`; they pass only on the merged tree. Every other class is self-contained.
"""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIX = HERE / "fixtures" / "onboard"
sys.path.insert(0, str(HERE))
import onboard_tools as ob  # noqa: E402
import retro_tools as rt  # noqa: E402
import validate  # noqa: E402

LOCAL = ob.LOCAL_NAME
FAKE_TOKEN = "ghp_" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q7r8"


def fixture(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def make_root(tmp: Path, gitignore=True, local=None) -> Path:
    shutil.copy(ROOT / "kingdom.config.json", tmp / "kingdom.config.json")
    if gitignore:
        (tmp / ".gitignore").write_text(f"node_modules/\n{LOCAL}\n", encoding="utf-8", newline="\n")
    if local is not None:
        (tmp / LOCAL).write_text(local if isinstance(local, str) else json.dumps(local), encoding="utf-8", newline="\n")
    return tmp


def run(argv, root, stdin_text=None):
    out, err = io.StringIO(), io.StringIO()
    full = ["--config-root", str(root), *argv]
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            if stdin_text is not None:
                with mock.patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(stdin_text.encode("utf-8")))):
                    code = ob.main(full)
            else:
                code = ob.main(full)
    except SystemExit as e:
        code = e.code
    return code, out.getvalue(), err.getvalue()


def propose(root, **data):
    code, out, err = run(["propose", "--input", "-"], root, json.dumps(data))
    return code, (json.loads(out) if out.strip() else None), err


def write_cfg(root, patch, *extra):
    code, out, err = run(["write-config", "--patch", "-", *extra], root, json.dumps(patch))
    return code, (json.loads(out) if out.strip().startswith("{") else None), err


REPO = {"nameWithOwner": "octo/demo", "defaultBranchRef": {"name": "main"}}


class ProposeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = make_root(Path(self.tmp.name))

    def tearDown(self):
        self.tmp.cleanup()

    def full(self, gh="gh-new.txt", **over):
        data = {"gh_auth_status": fixture(gh), "git_user_name": "Ada Demo", "git_user_email": "ada@example.test",
                "repo": REPO}
        data.update(over)
        return propose(self.root, **data)

    def test_new_format_gives_four_questions(self):
        code, p, _ = self.full()
        self.assertEqual(code, 0)
        self.assertEqual(p["schema"], "onboard-proposal/v1")
        self.assertEqual([q["id"] for q in p["questions"]], ["account", "identity", "repo", "budget"])
        self.assertEqual(p["detected"]["account"]["value"], "octo-demo")
        self.assertEqual(p["questions"][0]["options"][0]["label"], "Pin the detected account octo-demo")
        self.assertEqual(p["questions"][0]["options"][0]["patch"], {"github.account": "octo-demo"})
        self.assertEqual(p["detected"]["repo"]["value"], {"slug": "octo/demo", "base_branch": "main"})
        self.assertEqual(p["warnings"], [])

    def test_old_format(self):
        _, p, _ = self.full("gh-old.txt")
        self.assertEqual(p["detected"]["account"]["value"], "octo-demo")

    def test_several_accounts_pick_the_active_one(self):
        _, p, _ = self.full("gh-multi.txt")
        self.assertEqual(p["detected"]["account"]["value"], "second-demo")
        self.assertEqual(p["detected"]["account"]["others"], ["first-demo"])
        self.assertTrue(any("several gh accounts" in w and "active one" in w for w in p["warnings"]))

    def test_several_accounts_none_active_pick_none(self):
        _, p, _ = self.full("gh-multi-none-active.txt")
        self.assertIsNone(p["detected"]["account"]["value"])
        self.assertNotIn("account", [q["id"] for q in p["questions"]])
        self.assertTrue(any("none is marked active" in w for w in p["warnings"]))

    def test_unparseable_gh_text_warns_and_detects_nothing(self):
        code, p, _ = self.full("gh-unparseable.txt")
        self.assertEqual(code, 0)
        self.assertIsNone(p["detected"]["account"]["value"])
        self.assertTrue(any("could not read an account" in w for w in p["warnings"]))
        self.assertNotIn("account", [q["id"] for q in p["questions"]])

    def test_missing_gh_text(self):
        _, p, _ = self.full(gh_auth_status=None)
        self.assertTrue(any("no gh auth status" in w for w in p["warnings"]))

    def test_a_token_is_never_in_the_output(self):
        text = fixture("gh-new.txt") + f"\n  - Token: {FAKE_TOKEN}\n"
        code, out, _ = run(["propose", "--input", "-"], self.root, json.dumps(
            {"gh_auth_status": text, "git_user_name": "n", "git_user_email": "e@example.test", "repo": REPO}))
        self.assertEqual(code, 0)
        self.assertNotIn(FAKE_TOKEN, out)
        self.assertNotIn("A1b2C3", out)
        self.assertNotIn("gho_", out)

    def test_identity_question_omitted_when_incomplete(self):
        for kw in ({"git_user_email": None}, {"git_user_name": None}, {"git_user_name": "  "}):
            with self.subTest(kw):
                _, p, _ = self.full(**kw)
                self.assertNotIn("identity", [q["id"] for q in p["questions"]])
                self.assertTrue(any("identity is incomplete" in w for w in p["warnings"]))

    def test_missing_git_user_warning_guides_the_king(self):
        for kw, key, other in (({"git_user_name": None}, "user.name", "user.email"),
                               ({"git_user_email": None}, "user.email", "user.name")):
            with self.subTest(kw):
                _, p, _ = self.full(**kw)
                ws = [w for w in p["warnings"] if f"git {key} is not set" in w]
                self.assertEqual(len(ws), 1)
                self.assertIn(f"git config {key}", ws[0])
                self.assertIn("re-run /onboard", ws[0])
                self.assertNotIn(other, ws[0])

    def test_repo_question_omitted_without_repo(self):
        for repo in (None, {}, {"nameWithOwner": "o/r"}, {"nameWithOwner": "o/r", "defaultBranchRef": None}):
            with self.subTest(repo):
                _, p, _ = self.full(repo=repo)
                self.assertNotIn("repo", [q["id"] for q in p["questions"]])

    def test_budget_question_is_always_asked_and_at_most_four(self):
        _, p, _ = propose(self.root)
        self.assertEqual([q["id"] for q in p["questions"]], ["budget"])
        _, full, _ = self.full()
        self.assertLessEqual(len(full["questions"]), 4)
        for q in full["questions"]:
            self.assertTrue(2 <= len(q["options"]) <= 4)

    def test_current_local_is_read_from_the_local_file(self):
        make_root(Path(self.tmp.name), local={"github": {"account": "old-login"}, "budget": {"allowance_usd": 5},
                                              "unrelated": {"x": 1}})
        _, p, _ = self.full()
        self.assertEqual(p["current_local"], {"github.account": "old-login", "budget.allowance_usd": 5})
        self.assertTrue(any("differs from the existing local config" in w for w in p["warnings"]))

    def test_invalid_local_file_is_a_warning_not_a_crash(self):
        make_root(Path(self.tmp.name), local="{nope")
        code, p, _ = self.full()
        self.assertEqual(code, 0)
        self.assertEqual(p["current_local"], {})
        self.assertTrue(any("not valid JSON" in w for w in p["warnings"]))

    def test_bad_inputs_exit_2(self):
        for text in ("not json", "[]", json.dumps({"gh_auth_status": 5}), json.dumps({"repo": "x"}),
                     json.dumps({"git_user_name": []})):
            with self.subTest(text):
                code, out, err = run(["propose", "--input", "-"], self.root, text)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")

    def test_propose_writes_nothing(self):
        before = sorted(p.name for p in Path(self.tmp.name).iterdir())
        self.full()
        self.assertEqual(sorted(p.name for p in Path(self.tmp.name).iterdir()), before)


class WriteConfigTests(unittest.TestCase):
    PATCH = {"github.account": "octo-demo", "git.identity.email": "ada@example.test", "economy.default_days": 14}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = make_root(Path(self.tmp.name))
        self.local = self.root / LOCAL

    def tearDown(self):
        self.tmp.cleanup()

    def test_dry_run_writes_nothing_and_prints_the_hash(self):
        code, out, _ = write_cfg(self.root, self.PATCH)
        self.assertEqual(code, 0)
        self.assertEqual((out["mode"], out["path"], out["config_valid"]), ("dry-run", LOCAL, True))
        self.assertEqual(len(out["patch_hash"]), 16)
        self.assertEqual(out["unchanged"], [])
        self.assertEqual({c["key"] for c in out["changes"]}, set(self.PATCH))
        self.assertFalse(self.local.exists())

    def test_hash_is_stable_and_key_order_independent(self):
        _, a, _ = write_cfg(self.root, self.PATCH)
        _, b, _ = write_cfg(self.root, dict(reversed(list(self.PATCH.items()))))
        _, c, _ = write_cfg(self.root, {**self.PATCH, "economy.default_days": 15})
        self.assertEqual(a["patch_hash"], b["patch_hash"])
        self.assertNotEqual(a["patch_hash"], c["patch_hash"])

    def test_apply_without_or_with_a_wrong_hash_exits_2(self):
        self.assertEqual(write_cfg(self.root, self.PATCH, "--apply")[0], 2)
        self.assertEqual(write_cfg(self.root, self.PATCH, "--apply", "--expect-hash", "0" * 16)[0], 2)
        self.assertFalse(self.local.exists())

    def test_apply_with_the_right_hash_writes_the_merged_result(self):
        _, dry, _ = write_cfg(self.root, self.PATCH)
        code, out, _ = write_cfg(self.root, self.PATCH, "--apply", "--expect-hash", dry["patch_hash"])
        self.assertEqual(code, 0)
        self.assertEqual((out["mode"], out["written"]), ("applied", True))
        self.assertEqual(json.loads(self.local.read_text(encoding="utf-8")),
                         {"github": {"account": "octo-demo"}, "git": {"identity": {"email": "ada@example.test"}},
                          "economy": {"default_days": 14}})

    def test_unrelated_local_keys_survive_and_rerun_reports_unchanged(self):
        make_root(self.root, local={"retro": {"transcripts_root": "keep-me"}, "economy": {"pricing_stale_days": 30}})
        _, dry, _ = write_cfg(self.root, self.PATCH)
        write_cfg(self.root, self.PATCH, "--apply", "--expect-hash", dry["patch_hash"])
        data = json.loads(self.local.read_text(encoding="utf-8"))
        self.assertEqual(data["retro"], {"transcripts_root": "keep-me"})
        self.assertEqual(data["economy"], {"pricing_stale_days": 30, "default_days": 14})
        _, again, _ = write_cfg(self.root, self.PATCH)
        self.assertEqual(again["changes"], [])
        self.assertEqual(sorted(again["unchanged"]), sorted(self.PATCH))

    def test_result_is_lf_and_ends_with_a_newline(self):
        _, dry, _ = write_cfg(self.root, self.PATCH)
        write_cfg(self.root, self.PATCH, "--apply", "--expect-hash", dry["patch_hash"])
        raw = self.local.read_bytes()
        self.assertNotIn(b"\r", raw)
        self.assertTrue(raw.endswith(b"\n"))

    def test_target_is_exactly_the_local_file(self):
        _, dry, _ = write_cfg(self.root, self.PATCH)
        write_cfg(self.root, self.PATCH, "--apply", "--expect-hash", dry["patch_hash"])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), sorted([".gitignore", LOCAL, "kingdom.config.json"]))
        self.assertEqual(ob.LOCAL_NAME, "kingdom.config.local.json")
        for flag in ("--path", "--target", "--output", "--file"):
            self.assertEqual(run(["write-config", "--patch", "-", flag, "x"], self.root, "{}")[0], 2)

    def test_non_whitelisted_key_exits_7(self):
        for key in ("budget.rates_usd_per_mtok", "queue.max_parallel", "github", "planned.agents", "x"):
            with self.subTest(key):
                self.assertEqual(write_cfg(self.root, {key: 1})[0], 7)
        self.assertEqual(write_cfg(self.root, {"economy.default_days": 3, "x": 1}, "--apply", "--expect-hash", "0" * 16)[0], 7)
        self.assertFalse(self.local.exists())

    def test_credential_shaped_value_exits_7_but_an_email_passes(self):
        for value in (FAKE_TOKEN, "AKIA" + "ABCDEFGHIJKLMNOP", "Bearer abcdefghijklmnopqrstuvwxyz0123456789"):
            with self.subTest(value[:8]):
                self.assertEqual(write_cfg(self.root, {"github.account": value})[0], 7)
        self.assertEqual(write_cfg(self.root, {"git.identity.email": "someone@example.test"})[0], 0)

    def test_missing_or_inexact_gitignore_line_exits_7(self):
        (self.root / ".gitignore").unlink()
        self.assertEqual(write_cfg(self.root, self.PATCH)[0], 7)
        (self.root / ".gitignore").write_text(f"# {LOCAL}\nx{LOCAL}\n{LOCAL}x\n", encoding="utf-8")
        self.assertEqual(write_cfg(self.root, self.PATCH)[0], 7)
        (self.root / ".gitignore").write_text(f"  {LOCAL}  \n", encoding="utf-8")
        self.assertEqual(write_cfg(self.root, self.PATCH)[0], 0)

    def test_patch_failing_the_config_validator_exits_2_and_writes_nothing(self):
        cases = [{"hygiene.propose_pct": 90},  # 90 >= urgent 85
                 {"budget.allowance_usd": 0}, {"economy.default_days": 0}, {"economy.default_days": 91},
                 {"hygiene.window_tokens": 5}, {"economy.default_days": "seven"}]
        for patch in cases:
            with self.subTest(patch):
                code, out, err = write_cfg(self.root, patch, "--apply", "--expect-hash", "0" * 16)
                self.assertEqual(code, 2)
                self.assertIn("invalid", err)
        self.assertFalse(self.local.exists())

    def test_invalid_existing_local_json_exits_2_and_is_untouched(self):
        for text in ("{nope", "[]"):
            with self.subTest(text):
                make_root(self.root, local=text)
                _, dry, _ = write_cfg(self.root, self.PATCH)
                self.assertEqual(write_cfg(self.root, self.PATCH)[0], 2)
                self.assertEqual(write_cfg(self.root, self.PATCH, "--apply", "--expect-hash", "0" * 16)[0], 2)
                self.assertEqual(self.local.read_text(encoding="utf-8"), text)

    def test_symlink_target_is_refused(self):
        real = self.root / "real.json"
        real.write_text("{}", encoding="utf-8")
        try:
            os.symlink(real, self.local)
        except (OSError, NotImplementedError):
            self.skipTest("cannot create a symlink on this platform")
        self.assertEqual(write_cfg(self.root, self.PATCH)[0], 7)
        self.assertEqual(real.read_text(encoding="utf-8"), "{}")

    def test_semi_unattended_apply_exits_7_and_a_dry_run_is_allowed(self):
        _, dry, _ = write_cfg(self.root, self.PATCH, "--mode", "semi-unattended")
        self.assertEqual(dry["mode"], "dry-run")
        code, out, err = write_cfg(self.root, self.PATCH, "--apply", "--expect-hash", dry["patch_hash"],
                                   "--mode", "semi-unattended")
        self.assertEqual(code, 7)
        self.assertIn("semi-unattended", err)
        self.assertFalse(self.local.exists())
        self.assertEqual(write_cfg(self.root, self.PATCH, "--apply", "--expect-hash", dry["patch_hash"], "--mode", "normal")[0], 0)

    def test_bad_mode_and_bad_patches(self):
        self.assertEqual(run(["write-config", "--patch", "-", "--mode", "fast"], self.root, "{}")[0], 2)
        for text in ("nope", "[]", "{}", json.dumps({"github.account": ["x"]}), json.dumps({"economy.default_days": True})):
            with self.subTest(text):
                self.assertEqual(run(["write-config", "--patch", "-"], self.root, text)[0], 2)

    def test_exit_code_constants(self):
        self.assertEqual((ob.EXIT_OK, ob.EXIT_BAD, ob.EXIT_REFUSED), (0, 2, 7))


def _git(root, *argv):
    import subprocess
    return subprocess.run(["git", "-C", str(root), *argv], capture_output=True, text=True, timeout=60)


class GitIgnoreGuardTests(unittest.TestCase):
    """--apply also asks git whether the local file is ignored (a negated or overridden rule must still refuse)."""
    PATCH = {"economy.default_days": 14}

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def apply(self):
        _, dry, _ = write_cfg(self.root, self.PATCH)
        return write_cfg(self.root, self.PATCH, "--apply", "--expect-hash", dry["patch_hash"])

    def test_inside_a_git_repo_with_the_line_writes(self):
        if _git(self.root, "init", "-q").returncode != 0:
            self.skipTest("git unavailable")
        make_root(self.root)
        code, out, _ = self.apply()
        self.assertEqual((code, out["written"]), (0, True))
        self.assertNotIn("git_check", out)

    def test_git_does_not_ignore_the_file_exits_7_and_writes_nothing(self):
        if _git(self.root, "init", "-q").returncode != 0:
            self.skipTest("git unavailable")
        make_root(self.root)
        with (self.root / ".gitignore").open("a", encoding="utf-8", newline="\n") as f:
            f.write("!" + LOCAL + "\n")
        code, out, err = self.apply()
        self.assertEqual(code, 7)
        self.assertIn("git does not ignore", err)
        self.assertFalse((self.root / LOCAL).exists())

    def test_inside_a_git_repo_without_the_line_exits_7(self):
        if _git(self.root, "init", "-q").returncode != 0:
            self.skipTest("git unavailable")
        make_root(self.root, gitignore=False)
        self.assertEqual(write_cfg(self.root, self.PATCH)[0], 7)
        self.assertFalse((self.root / LOCAL).exists())

    def test_outside_a_git_repo_skips_with_a_note(self):
        make_root(self.root)
        if ob.git_ignore_state(self.root) != "skipped: not inside a git work tree":
            self.skipTest("the temp dir is inside a git work tree")
        code, out, _ = self.apply()
        self.assertEqual((code, out["written"]), (0, True))
        self.assertIn("skipped", out["git_check"])

    def test_git_missing_skips(self):
        make_root(self.root)
        with mock.patch.object(ob.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(ob.git_ignore_state(self.root), "skipped: git is unavailable")


class SharedHelperTests(unittest.TestCase):
    def test_guarded_import_reuses_shared_helpers(self):
        self.assertIsNone(ob._IMPORT_ERROR)
        for name in ("emit", "fail", "read_text", "redact", "SECRET_PATTERNS"):
            self.assertIs(getattr(ob, name), getattr(rt, name), name)
        self.assertIs(ob.validate, validate)

    def test_import_failure_is_reported_not_raised(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(ob, "_IMPORT_ERROR", ImportError("boom")):
                code, _, err = run(["propose", "--input", "-"], d, "{}")
        self.assertEqual(code, 2)
        self.assertIn("cannot import", err)

    def test_registered_subcommands(self):
        subs = set()
        for action in ob.build_parser()._subparsers._group_actions:
            subs.update(action.choices)
        self.assertEqual(subs, {"propose", "write-config"})
        self.assertEqual(set(validate.ADD_PARSER.findall((HERE / "onboard_tools.py").read_text(encoding="utf-8"))), subs)

    def test_whitelist_is_closed_over_validated_keys(self):
        self.assertEqual(len(ob.ONBOARD_KEYS), len(set(ob.ONBOARD_KEYS)))
        self.assertNotIn("budget.rates_usd_per_mtok", ob.ONBOARD_KEYS)
        for key in ob.ONBOARD_KEYS:
            self.assertIsNot(ob.config_resolver.get(ob.config_resolver.load(ROOT, local=False), key, KeyError), KeyError, key)

    def test_labels_are_not_first_person(self):
        first = re.compile(r"^(I|I'll|I'm|I've|Yo|Voy|Me|My|Mi|Let me|We|Nosotros)\b", re.I)
        for label in ob.OPTION_LABELS:
            self.assertIsNone(first.match(label), label)
            self.assertLessEqual(len(label), 80, label)

    def test_scripts_and_fixtures_are_lf(self):
        for name in ("onboard_tools.py", "test_onboard_tools.py"):
            self.assertNotIn(b"\r", (HERE / name).read_bytes(), name)
        for f in sorted(FIX.iterdir()):
            raw = f.read_bytes()
            with self.subTest(f.name):
                self.assertNotIn(b"\r", raw)
                text = raw.decode("utf-8")
                self.assertEqual(rt.redact(text), text, "fixture holds a secret-shaped string")


# --- static contract (needs the instruction-file slice) --------------------------------------------------

SKILL = ROOT / ".claude" / "skills" / "onboard" / "SKILL.md"
OPTIONS = ROOT / ".claude" / "context" / "onboard" / "options.md"
COMMAND = ROOT / ".claude" / "commands" / "onboard.md"


def doc_files():
    claude = ROOT / ".claude"
    return [*sorted((claude / "commands").glob("*.md")), *sorted((claude / "skills").glob("*/SKILL.md")),
            *sorted((claude / "agents").glob("*.md")), *sorted((claude / "context").rglob("*.md"))]


class StaticContractTests(unittest.TestCase):
    """Every test here is marked sliceA: it reads files that only exist once the instruction-file slice is merged."""

    def need(self, path: Path) -> str:
        self.assertTrue(path.is_file(), f"missing {path.relative_to(ROOT).as_posix()}")
        return path.read_text(encoding="utf-8")

    def test_sliceA_option_labels_match_options_md(self):
        rows = re.findall(r"(?m)^\| (?:account|identity|repo|budget) \| [^|]+ \| `([^`]+)` \|", self.need(OPTIONS))
        self.assertEqual(rows, list(ob.OPTION_LABELS))

    def test_sliceA_key_whitelist_matches_options_md(self):
        sect = self.need(OPTIONS).split("## Key whitelist", 1)[1].split("\n## ", 1)[0]
        self.assertEqual(re.findall(r"(?m)^\| `([a-z_.]+)` \|", sect), list(ob.ONBOARD_KEYS))

    def test_sliceA_command_step_order(self):
        text = self.need(COMMAND)
        marks = ["gh auth status", "onboard_tools.py propose", "Ask the helper", "write-config --patch -` through",
                 "Confirm gate", "--apply --expect-hash", "config_resolver.py --get"]
        pos = [text.find(m) for m in marks]
        self.assertNotIn(-1, pos, dict(zip(marks, pos)))
        self.assertEqual(pos, sorted(pos))

    def test_sliceA_skill_flow_order(self):
        text = self.need(SKILL).split("## Flow", 1)[1].split("\n## ", 1)[0]
        steps = re.findall(r"(?m)^(\d+)\. (\w+)", text)
        self.assertEqual([s[1] for s in steps], ["Reads", "Input", "Questions", "Patch", "Dry", "Confirm", "Apply",
                                                  "Verify", "Report"])

    def test_sliceA_cited_flags_are_registered(self):
        choices = ob.build_parser()._subparsers._group_actions[0].choices
        cite = re.compile(r"onboard_tools\.py\s+([a-z][a-z-]*)([^`]*)")
        seen = 0
        for f in doc_files():
            for span in validate.SPAN.findall(f.read_text(encoding="utf-8")):
                for sub, rest in cite.findall(span):
                    seen += 1
                    self.assertIn(sub, choices, f"{f.name}: {span}")
                    flags = set(choices[sub]._option_string_actions) | {"--config-root"}
                    for flag in re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", rest):
                        self.assertIn(flag, flags, f"{f.name}: {flag} not a flag of {sub}")
        self.assertGreater(seen, 3)

    def test_sliceA_apply_is_always_paired_with_expect_hash(self):
        for f in (SKILL, COMMAND, OPTIONS):
            for span in validate.SPAN.findall(self.need(f)):
                if "onboard_tools.py" in span and "--apply" in span:
                    self.assertIn("--expect-hash", span, f"{f.name}: {span}")

    def test_sliceA_no_git_config_write_or_token_flag(self):
        for f in (SKILL, COMMAND, OPTIONS):
            text = self.need(f)
            self.assertIsNone(re.search(r"git config(?! --get)(?! --global --get)", text), f.name)
            for line in text.splitlines():
                if "--show-token" in line:
                    self.assertRegex(line.lower(), r"never|no ", f"{f.name}: {line}")

    def test_sliceA_command_has_no_write_or_shell_tools(self):
        fm = validate.frontmatter(COMMAND)
        self.assertIsNotNone(fm)
        tools = {t.strip() for t in fm["allowed-tools"].split(",")}
        self.assertEqual(tools & {"Bash", "Write", "Edit"}, set())

    def test_sliceA_refusal_wording_matches_the_helper(self):
        text = self.need(OPTIONS)
        self.assertIn("exit 7", text)
        self.assertIn("mode: semi-unattended", text)
        for flag in ("--mode", "--apply", "--expect-hash"):
            self.assertIn(flag, (HERE / "onboard_tools.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
