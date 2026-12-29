#!/usr/bin/env python3
"""Tests for retro_tools.py and the retrospective skill's static contract (stdlib unittest).

Run: python .claude/scripts/test_retro_tools.py
"""
import contextlib
import io
import json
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
FIX = HERE / "fixtures" / "retro"
sys.path.insert(0, str(HERE))
import retro_tools as rt  # noqa: E402

SKILL = ROOT / ".claude" / "skills" / "retrospective" / "SKILL.md"
CTX = ROOT / ".claude" / "context" / "retrospective"

# Fabricated secrets are assembled at runtime from repeated characters, never written as literals.
FAKE_TOKEN = "gh" + "p_" + "A" * 36
FAKE_SK = "s" + "k-" + "B" * 24
FAKE_AKIA = "AK" + "IA" + "C" * 16
FAKE_EMAIL = "octocat" + "@" + "example" + ".invalid"
FAKE_HOME = "C:\\Users\\" + "octocat"
FAKE_JWT = "ey" + "J" + "a" * 12 + "." + "b" * 12 + "." + "c" * 12


def run(argv, stdin_text=None):
    """Run retro_tools.main in-process; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    real_in = sys.stdin
    if stdin_text is not None:
        sys.stdin = io.TextIOWrapper(io.BytesIO(stdin_text.encode("utf-8")), encoding="utf-8")
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = rt.main(argv)
    finally:
        sys.stdin = real_in
    return code, out.getvalue(), err.getvalue()


def body(name):
    return (FIX / name).read_text(encoding="utf-8")


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def comment(text, at="2026-01-04T12:00:00Z", url="https://example.invalid/c/1"):
    return {"body": text, "createdAt": at, "url": url}


class PendingTests(unittest.TestCase):
    def pending(self, comments, tmp):
        f = write(Path(tmp) / "c.json", json.dumps(comments))
        return run(["pending", "--comments", str(f)])

    def test_picks_latest_of_two_retro_comments(self):
        cs = {"comments": [comment(body("retro_run2_body.md"), "2026-01-06T12:00:00Z", "https://example.invalid/c/2"),
                           comment(body("retro_run1_body.md"), "2026-01-04T12:00:00Z", "https://example.invalid/c/1")]}
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = self.pending(cs, d)
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual((data["found"], data["run"], data["status"]), (True, 2, "clean"))
        self.assertEqual(data["url"], "https://example.invalid/c/2")
        self.assertEqual(data["items"][1], {"id": "p2", "severity": "HARD", "done": True, "kind": "pr-merged",
                                            "arg": "10", "text": "PR #10 merged"})

    def test_bare_list_and_stdin(self):
        code, out, _ = run(["pending", "--comments", "-"], json.dumps([comment(body("retro_run1_body.md"))]))
        data = json.loads(out)
        self.assertEqual((code, data["found"], data["run"]), (0, True, 1))
        self.assertEqual([i["id"] for i in data["items"]], ["p1", "p2", "p3", "f1"])
        self.assertEqual([i["done"] for i in data["items"]], [True, False, False, False])

    def test_marker_quoted_mid_body_is_ignored(self):
        quoted = "I saw this earlier:\n" + body("retro_run1_body.md")
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = self.pending([comment(quoted)], d)
        self.assertEqual((code, json.loads(out)), (0, {"found": False}))

    def test_human_comment_after_retro_does_not_shadow(self):
        cs = [comment(body("retro_run1_body.md"), "2026-01-04T12:00:00Z"), comment("LGTM", "2026-01-05T12:00:00Z")]
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = self.pending(cs, d)
        self.assertTrue(json.loads(out)["found"])

    def test_no_comments(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = self.pending([], d)
        self.assertEqual((code, json.loads(out)), (0, {"found": False}))

    def test_corrupt_blocks_exit_3(self):
        good = body("retro_run1_body.md")
        cases = {
            "no terminator": good.replace(rt.PENDING_CLOSE, ""),
            "no block": re.sub(r"<!-- kingdom-retro:pending -->.*<!-- /kingdom-retro:pending -->\n", "", good, flags=re.S),
            "bad item": good.replace("- [ ] SOFT f1 follow-up", "- [ ] SOFT f1 nonsense-kind"),
            "bad grammar": good.replace("- [ ] HARD p2", "* [ ] HARD p2"),
            "duplicate ids": good.replace("SOFT f1", "SOFT p1"),
            "bad marker": good.replace("status=open", "status=maybe"),
        }
        for label, text in cases.items():
            with self.subTest(label), tempfile.TemporaryDirectory() as d:
                code, out, err = self.pending([comment(text)], d)
                self.assertEqual(code, 3, (label, out, err))

    def test_unreadable_input_exit_2(self):
        self.assertEqual(run(["pending", "--comments", str(HERE / "nope.json")])[0], 2)

    def test_latest_malformed_with_older_valid_exits_3(self):
        broken = body("retro_run2_body.md").replace("status=clean", "status=maybe")
        cs = [comment(body("retro_run1_body.md"), "2026-01-05T17:00:00Z", "https://example.invalid/c/1"),
              comment(broken, "2026-01-06T12:00:00Z", "https://example.invalid/c/2")]
        with tempfile.TemporaryDirectory() as d:
            code, out, err = self.pending(cs, d)
        self.assertEqual(code, 3, (out, err))
        self.assertIn("https://example.invalid/c/2", err)

    def test_soft_item_with_hard_capable_kind_exits_3(self):
        bad = body("retro_run1_body.md").replace("SOFT f1 follow-up", "SOFT f1 manual")
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.pending([comment(bad)], d)[0], 3)

    def test_comments_wrapper_fixture(self):
        code, out, _ = run(["pending", "--comments", str(FIX / "issue_7_comments_run1.json")])
        data = json.loads(out)
        self.assertEqual((code, data["found"], data["run"], data["status"]), (0, True, 1, "open"))


class AuthorAndFooterTests(unittest.TestCase):
    def pending(self, comments, *extra):
        with tempfile.TemporaryDirectory() as d:
            f = write(Path(d) / "c.json", json.dumps({"comments": comments}))
            return run(["pending", "--comments", str(f), *extra])

    def test_author_filter_ignores_a_forged_marker_from_another_account(self):
        mine = dict(comment(body("retro_run1_body.md"), "2026-01-04T12:00:00Z"), author={"login": "King"})
        forged = dict(comment(body("retro_run2_body.md"), "2026-01-06T12:00:00Z"), author={"login": "someone-else"})
        code, out, _ = self.pending([mine, forged])
        self.assertEqual(json.loads(out)["run"], 2)
        code, out, _ = self.pending([mine, forged], "--author", "king")
        self.assertEqual((code, json.loads(out)["run"]), (0, 1))
        code, out, _ = self.pending([forged], "--author", "King")
        self.assertEqual((code, json.loads(out)), (0, {"found": False}))
        rest = dict(comment(body("retro_run1_body.md")), user={"login": "King"})
        self.assertTrue(json.loads(self.pending([rest], "--author", "KING")[1])["found"])
        self.assertFalse(json.loads(self.pending([comment(body("retro_run1_body.md"))], "--author", "King")[1])["found"])

    def test_footer_tag_requires_the_ai_footer_as_the_last_line(self):
        good = body("retro_run1_body.md")
        self.assertEqual(rt.lint_body(good, footer_tag="[AI-assisted]"), [])
        lines = good.rstrip("\n").splitlines()
        stripped = "\n".join(lines[:-1]) + "\n"
        self.assertTrue(any("AI footer" in x for x in rt.lint_body(stripped, footer_tag="[AI-assisted]")))
        self.assertTrue(any("AI footer" in x for x in rt.lint_body(good, footer_tag="[other]")))
        self.assertFalse(any("AI footer" in x for x in rt.lint_body(stripped)))

    def test_docs_wire_author_footer_and_mention_only_rules(self):
        skill = re.sub(r"\s+", " ", (ROOT / ".claude/skills/retrospective/SKILL.md").read_text(encoding="utf-8"))
        self.assertIn("--author <github.account>", skill)
        self.assertIn('--footer-tag "<git.attribution.ai_tag>"', skill)
        self.assertIn("mention-only PR does not count", skill)
        self.assertIn("a declined roll-up lints without it", skill)
        self.assertIn("becomes run 1", skill)
        ctxd = ROOT / ".claude/context/retrospective"
        self.assertIn("mention only", (ctxd / "sweep-sources.md").read_text(encoding="utf-8"))
        self.assertIn("## When declined", (ctxd / "conclave-rollup.md").read_text(encoding="utf-8"))
        self.assertIn("is NOT a RETRO-CALL", (ctxd / "autonomy-contract.md").read_text(encoding="utf-8"))
        cmd = re.sub(r"\s+", " ", (ROOT / ".claude/commands/retrospective.md").read_text(encoding="utf-8"))
        self.assertIn("with no RETRO-CALL", cmd)


class LintTests(unittest.TestCase):
    def lint(self, text, *extra):
        with tempfile.TemporaryDirectory() as d:
            f = write(Path(d) / "b.md", text)
            return run(["lint", "--body-file", str(f), *extra])

    def assert_violation(self, text, needle, *extra):
        code, out, _ = self.lint(text, *extra)
        self.assertEqual(code, 1, out)
        self.assertIn(needle, out)

    def test_fixtures_pass(self):
        for name in ("retro_run1_body.md", "retro_run2_body.md"):
            code, out, _ = self.lint(body(name))
            self.assertEqual(code, 0, (name, out))

    def test_marker_must_be_first_line(self):
        self.assert_violation("preface\n" + body("retro_run1_body.md"), "FIRST line")

    def test_bad_run_status_and_time(self):
        good = body("retro_run1_body.md")
        self.assert_violation(good.replace("run=1", "run=x"), "malformed")
        self.assert_violation(good.replace("status=open", "status=done"), "malformed")
        self.assert_violation(good.replace("17:00:00Z", "17:00:00"), "malformed")
        self.assert_violation(good.replace("run=1", "run=0"), "run must be >= 1")

    def test_missing_terminator_and_block(self):
        good = body("retro_run1_body.md")
        self.assert_violation(good.replace(rt.PENDING_CLOSE, ""), "terminator")
        self.assert_violation(good.split("### Pending")[0], "pending block is missing")

    def test_duplicate_ids_and_kinds(self):
        good = body("retro_run1_body.md")
        self.assert_violation(good.replace("SOFT f1", "HARD p1").replace("follow-up |", "manual |"), "duplicate id p1")
        self.assert_violation(good.replace("pr-merged:10", "pr-merged"), "needs a numeric argument")
        self.assert_violation(good.replace("pr-merged:10", "teleport:10"), "invalid kind")
        self.assert_violation(good.replace("HARD p2 pr-merged:10", "HARD p2 follow-up"), "SOFT-only kind")

    def test_kind_severity_and_id_prefix_rules(self):
        good = body("retro_run1_body.md")
        for kind in ("manual", "criteria-done", "pr-merged:10", "threads-resolved:10", "checks-green:10", "child-merged:21"):
            with self.subTest(kind):
                self.assert_violation(good.replace("SOFT f1 follow-up", f"SOFT f1 {kind}"), "HARD-capable kind")
        for kind in ("lesson", "cleanup"):
            with self.subTest(kind):
                self.assert_violation(good.replace("HARD p2 pr-merged:10", f"HARD p2 {kind}"), "SOFT-only kind")
        self.assert_violation(good.replace("HARD p2 ", "HARD f2 "), "HARD ids must start with 'p'")
        self.assert_violation(good.replace("SOFT f1 ", "SOFT p9 "), "SOFT ids must start with f, l or c")
        self.assert_violation(good.replace("SOFT f1 follow-up", "SOFT l1 follow-up"), "id letter does not match kind")
        self.assert_violation(good.replace("SOFT f1 follow-up", "SOFT c1 follow-up"), "id letter does not match kind")
        extra = "SOFT f1 follow-up | Harden the edge case"
        ok = good.replace(extra, extra + "\n- [ ] SOFT l1 lesson | Note it\n- [ ] SOFT c1 cleanup | Prune branch")
        code, out, _ = self.lint(ok)
        self.assertEqual(code, 0, out)

    def test_stdin_body(self):
        code, out, _ = run(["lint", "--body-file", "-"], body("retro_run1_body.md"))
        self.assertEqual(code, 0, out)
        code, out, _ = run(["lint", "--body-file", "-"], "not a retro body\n")
        self.assertEqual(code, 1)
        self.assertIn("FIRST line", out)

    def test_status_consistency(self):
        self.assert_violation(body("retro_run1_body.md").replace("status=open", "status=clean"), "unchecked HARD")
        self.assert_violation(body("retro_run2_body.md").replace("status=clean", "status=open"), "no unchecked HARD")

    def test_headings(self):
        good = body("retro_run1_body.md")
        self.assert_violation(good.replace("### What was painful\n", ""), "missing heading '### What was painful'")
        swapped = good.replace("### What went well", "### @@").replace("### What was painful", "### What went well") \
            .replace("### @@", "### What was painful")
        self.assert_violation(swapped, "out of order")
        self.assert_violation(good.replace("### Session notes", "### Extra thing"), "unexpected heading")

    def test_conclave_section_rules(self):
        good = body("retro_run1_body.md")
        with_section = good.replace("### Follow-up actions", "### Conclave roll-up\n- [issue] children listed\n### Follow-up actions")
        self.assert_violation(with_section, "not Conclave mode")
        self.assert_violation(good, "missing in Conclave mode", "--conclave")
        code, out, _ = self.lint(with_section, "--conclave")
        self.assertEqual(code, 0, out)
        misplaced = good.replace("### Session notes", "### Conclave roll-up\n- x\n### Session notes")
        self.assert_violation(misplaced, "out of order", "--conclave")

    def test_summary_and_bullet_limits(self):
        good = body("retro_run1_body.md")
        long_summary = good.replace("### What went well", "line2\nline3\nline4\nline5\n### What went well")
        self.assert_violation(long_summary, "Executive Summary has 5")
        many = good.replace("- [git] the first PR merged cleanly", "\n".join(f"- [git] item {i}" for i in range(6)))
        self.assert_violation(many, "6 bullets")

    def test_secrets_emails_paths_fences(self):
        good = body("retro_run1_body.md")
        for label, text, needle in [
            ("gh token", FAKE_TOKEN, "token"), ("sk token", FAKE_SK, "token"), ("aws key", FAKE_AKIA, "token"),
            ("bearer", "Bearer " + "D" * 20, "bearer"), ("password", "password=" + "x" * 8, "password"),
            ("email", FAKE_EMAIL, "email"), ("home", FAKE_HOME + "\\notes", "home-directory"),
            ("key block", "-----BEGIN " + "PRIVATE KEY-----", "private key"),
            ("sk_live", "sk" + "_live_" + "F" * 12, "token"), ("slack", "xo" + "xb-" + "1" * 12, "token"),
            ("google key", "AI" + "za" + "G" * 30, "token"), ("jwt", FAKE_JWT, "jwt"),
            ("api_key assignment", "api_key=" + "h" * 8, "assignment"), ("token assignment", "token: " + "h" * 8, "assignment"),
            ("home unix", "/home/octocat/x", "home-directory"), ("home mac", "/Users/octocat/x", "home-directory"),
            ("home win fwd", "C:/Users/octocat/x", "home-directory"),
            ("prefixed env token", "GITHUB_" + "TOKEN=" + "h" * 12, "assignment"),
            ("db password", "DB_" + "PASSWORD=" + "h" * 12, "assignment"),
            ("json password", '"pass' + 'word": "' + "h" * 12 + '"', "assignment"),
            ("basic auth", "Authorization: " + "Basic " + "QQ" * 10, "authorization"),
            ("url creds", "https://" + "user:" + "h" * 10 + "@host.invalid/x", "credentials"),
            ("npm token", "npm" + "_" + "N" * 36, "token"), ("gitlab token", "glp" + "at-" + "G" * 20, "token"),
        ]:
            with self.subTest(label):
                self.assert_violation(good.replace("the first PR merged cleanly", "ok " + text), needle)
        self.assert_violation(good.replace("### Session notes\n", "### Session notes\n```\nlog\n```\n"), "fenced")
        self.assert_violation(good.replace("### Session notes\n", "### Session notes\n~~~\nlog\n~~~\n"), "fenced")

    def test_prose_about_tokens_passes_lint(self):
        good = body("retro_run1_body.md")
        code, out, _ = self.lint(good.replace("the first PR merged cleanly", "the token flow was reviewed"))
        self.assertEqual(code, 0, out)

    def test_repo_relative_paths_are_not_home_paths(self):
        good = body("retro_run1_body.md")
        for ok in ("app/Users/model.py", "https://host.invalid/home/page", "src/home/x/y.py", "(`app/Users/model.py`)"):
            with self.subTest(ok):
                code, out, _ = self.lint(good.replace("the first PR merged cleanly", "touched " + ok))
                self.assertEqual(code, 0, out)
        for bad in ("C:\\Users\\name\\x", "/home/name/x", "/Users/name/x"):
            for wrap in ("{}", "(`{}`)", '"{}"'):
                with self.subTest(bad + wrap):
                    self.assert_violation(good.replace("the first PR merged cleanly", "touched " + wrap.format(bad)),
                                          "home-directory")

    def test_char_cap(self):
        self.assert_violation(body("retro_run1_body.md"), "over the 100 cap", "--max-chars", "100")

    def test_title_issue_mismatch(self):
        self.assert_violation(body("retro_run1_body.md").replace("## Retrospective: #7", "## Retrospective: #8"), "title issue number")


class TranscriptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "projects"
        self.proj = self.root / "proj"
        self.proj.mkdir(parents=True)
        self.repo = str(Path(self.tmp.name) / "repo")
        self.other = str(Path(self.tmp.name) / "elsewhere")
        self.home = str(Path.home())
        subs = {"{{REPO}}": self.repo, "{{OTHER}}": self.other, "{{FAKE_TOKEN}}": FAKE_TOKEN,
                "{{FAKE_EMAIL}}": FAKE_EMAIL, "{{FAKE_HOME}}": self.home}
        for name in ("session_a.jsonl", "session_unrelated.jsonl"):
            text = body(name)
            for k, v in subs.items():
                text = text.replace(k, json.dumps(v)[1:-1])
            (self.proj / name).write_text(text, encoding="utf-8", newline="\n")

    def sweep(self, *extra):
        code, out, err = run(["transcripts", "--issue", "7", "--root", str(self.root), "--repo-path", self.repo, *extra])
        self.assertEqual(code, 0, err)
        return out, json.loads(out)

    def test_digest_shape_and_matching(self):
        _, data = self.sweep("--branch", "feat/7-thing")
        self.assertEqual(len(data["sessions"]), 1)
        s = data["sessions"][0]
        self.assertEqual(s["session"], "aaaaaaaa")
        self.assertEqual(s["tool_calls"], {"Bash": 2, "Read": 1})
        self.assertEqual(s["tool_errors"], 1)
        self.assertEqual(s["branches"], ["feat/7-thing"])
        self.assertEqual(set(s["matched_on"]), {"cwd", "branch", "mention"})
        self.assertEqual(s["start"], "2026-01-03T10:00:00.000Z")
        self.assertEqual(s["end"], "2026-01-03T10:05:00.000Z")
        self.assertLessEqual(len(s["first_prompts"]), 5)
        self.assertTrue(all(len(p) <= 160 for p in s["first_prompts"]))

    def test_redaction(self):
        out, data = self.sweep()
        prompts = " ".join(data["sessions"][0]["first_prompts"])
        for secret in (FAKE_TOKEN, FAKE_EMAIL, self.home, self.home.replace("\\", "/"), "octocat"):
            self.assertNotIn(secret, prompts)
            self.assertNotIn(secret, out)
        self.assertIn("~/notes.txt", prompts)
        self.assertIn("[redacted]", prompts)

    def test_no_assistant_or_tool_text(self):
        out, _ = self.sweep()
        for sentinel in ("ASSISTANT_SENTINEL_TEXT", "TOOL_INPUT_SENTINEL", "TOOL_RESULT_SENTINEL", "UNRELATED_SENTINEL"):
            self.assertNotIn(sentinel, out)

    def test_unrelated_session_excluded(self):
        out, data = self.sweep()
        self.assertNotIn("bbbbbbbb", out)
        self.assertEqual([s["session"] for s in data["sessions"]], ["aaaaaaaa"])

    def test_mention_alone_never_matches(self):
        code, out, _ = run(["transcripts", "--issue", "7", "--root", str(self.root), "--repo-path", self.other + "x"])
        self.assertEqual((code, json.loads(out)["sessions"]), (0, []))

    def test_other_project_mention_only_session_excluded(self):
        sess = {"type": "user", "sessionId": "dddddddd-0", "timestamp": "2026-01-03T12:00:00.000Z",
                "cwd": self.other, "gitBranch": "feat/other",
                "message": {"role": "user", "content": "talking about #7 and feat/7-thing here"}}
        (self.proj / "mention.jsonl").write_text(json.dumps(sess) + "\n", encoding="utf-8", newline="\n")
        out, data = self.sweep("--branch", "feat/7-thing")
        self.assertNotIn("dddddddd", out)
        self.assertEqual([s["session"] for s in data["sessions"]], ["aaaaaaaa"])

    def test_branch_match_without_cwd_records_mention_as_extra(self):
        sess = {"type": "user", "sessionId": "eeeeeeee-0", "timestamp": "2026-01-03T12:00:00.000Z",
                "cwd": self.other, "gitBranch": "feat/7-thing",
                "message": {"role": "user", "content": "unrelated words with #7"}}
        (self.proj / "branch.jsonl").write_text(json.dumps(sess) + "\n", encoding="utf-8", newline="\n")
        _, data = self.sweep("--branch", "feat/7-thing")
        got = {s["session"]: s["matched_on"] for s in data["sessions"]}
        self.assertEqual(got["eeeeeeee"], ["branch", "mention"])

    def test_cwd_only_session_is_flagged_cwd_only(self):
        sess = {"type": "user", "sessionId": "ffffffff-0", "timestamp": "2026-01-03T12:00:00.000Z",
                "cwd": self.repo, "gitBranch": "feat/unrelated",
                "message": {"role": "user", "content": "unrelated words"}}
        (self.proj / "cwdonly.jsonl").write_text(json.dumps(sess) + "\n", encoding="utf-8", newline="\n")
        _, data = self.sweep("--branch", "feat/7-thing")
        got = {s["session"]: s["matched_on"] for s in data["sessions"]}
        self.assertEqual(got["ffffffff"], ["cwd"])

    def test_protected_branch_alone_does_not_match(self):
        for name in ("main", "master", "develop"):
            with self.subTest(name):
                code, out, _ = run(["transcripts", "--issue", "7", "--root", str(self.root),
                                    "--repo-path", self.other + "x", "--branch", name])
                self.assertEqual((code, json.loads(out)["sessions"]), (0, []))

    def test_protected_branch_does_not_stop_cwd_match(self):
        _, data = self.sweep("--branch", "main")
        self.assertEqual([s["session"] for s in data["sessions"]], ["aaaaaaaa"])
        self.assertEqual(data["sessions"][0]["matched_on"], ["cwd", "mention"])

    def test_repeated_repo_path_and_worktree_match(self):
        worktree = str(Path(self.tmp.name) / "wt" / "feat-7")
        text = body("session_a.jsonl")
        for k, v in {"{{REPO}}": worktree, "{{OTHER}}": self.other, "{{FAKE_TOKEN}}": FAKE_TOKEN,
                     "{{FAKE_EMAIL}}": FAKE_EMAIL, "{{FAKE_HOME}}": self.home}.items():
            text = text.replace(k, json.dumps(v)[1:-1])
        text = text.replace("aaaaaaaa", "cccccccc").replace("feat/7-thing", "feat/elsewhere")
        (self.proj / "wt.jsonl").write_text(text, encoding="utf-8", newline="\n")
        _, only_main = self.sweep()
        self.assertEqual([s["session"] for s in only_main["sessions"]], ["aaaaaaaa"])
        _, both = self.sweep("--repo-path", worktree)
        self.assertEqual(sorted(s["session"] for s in both["sessions"]), ["aaaaaaaa", "cccccccc"])
        code, out, _ = run(["transcripts", "--issue", "7", "--root", str(self.root), "--repo-path", worktree])
        self.assertEqual([s["session"] for s in json.loads(out)["sessions"]], ["cccccccc"])

    def test_harness_injected_prompts_skipped(self):
        lines = []
        for i, text in enumerate(["<system-reminder>ctx</system-reminder>", "<command-name>/x</command-name>",
                                  "<local-command-stdout>out</local-command-stdout>", "real prompt about the work"]):
            lines.append(json.dumps({"type": "user", "sessionId": "ffffffff-0", "timestamp": f"2026-01-03T13:00:0{i}.000Z",
                                     "cwd": self.repo, "message": {"role": "user", "content": text}}))
        (self.proj / "inj.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        _, data = self.sweep()
        mine = [s for s in data["sessions"] if s["session"] == "ffffffff"][0]
        self.assertEqual(mine["first_prompts"], ["real prompt about the work"])

    def test_malformed_line_tolerated(self):
        _, data = self.sweep()
        self.assertEqual(data["sessions"][0]["messages"], 5)

    def test_absent_root(self):
        code, out, _ = run(["transcripts", "--issue", "7", "--root", str(Path(self.tmp.name) / "missing")])
        data = json.loads(out)
        self.assertEqual((code, data["sessions"]), (0, []))
        self.assertIn("not found", data["note"])

    def test_oversize_skipped_with_note(self):
        _, data = self.sweep("--max-bytes", "50")
        self.assertEqual(data["sessions"], [])
        self.assertIn("skipped session_a.jsonl", data["note"])

    def test_since_filters_by_mtime(self):
        _, data = self.sweep("--since", "2999-01-01T00:00:00Z")
        self.assertEqual(data["sessions"], [])

    def test_since_keeps_recent_sessions(self):
        _, data = self.sweep("--since", "2000-01-01T00:00:00Z")
        self.assertEqual([s["session"] for s in data["sessions"]], ["aaaaaaaa"])
        code, _, err = run(["transcripts", "--issue", "7", "--root", str(self.root), "--since", "not-a-date"])
        self.assertEqual(code, 2)

    def test_max_sessions_note(self):
        _, data = self.sweep("--max-sessions", "0")
        self.assertEqual(data["sessions"], [])
        self.assertIn("omitted", data["note"])

    def test_redact_unit(self):
        text = f"a {FAKE_SK} b {FAKE_AKIA} c Bearer {'E' * 16} d password=hunter22 e"
        red = rt.redact(text)
        for secret in (FAKE_SK, FAKE_AKIA, "E" * 16, "hunter22"):
            self.assertNotIn(secret, red)

    def test_redact_extended_shapes(self):
        shapes = ["sk" + "_live_" + "F" * 12, "sk" + "_test_" + "F" * 12, "xo" + "xb-" + "1" * 12, "xo" + "xp-" + "2" * 12,
                  FAKE_JWT, "AI" + "za" + "G" * 30, "api_key=" + "h" * 9, "apikey: " + "h" * 9, "token = " + "h" * 9,
                  "secret=" + "h" * 9, "passwd:" + "h" * 9, "GITHUB_" + "TOKEN=" + "h" * 9,
                  '"pass' + 'word": "' + "h" * 9 + '"', "Authorization: " + "Basic " + "h" * 9,
                  "https://u:" + "h" * 9 + "@x.invalid", "npm" + "_" + "h" * 32, "glp" + "at-" + "h" * 20]
        for shape in shapes:
            with self.subTest(shape[:10]):
                red = rt.redact(f"before {shape} after")
                self.assertNotIn("h" * 9, red)
                self.assertNotIn("F" * 12, red)
                self.assertNotIn("a" * 12, red)
                self.assertIn("[redacted]", red)

    def test_redact_private_key_without_end_marker_runs_to_end(self):
        text = "note -----BEGIN " + "RSA PRIVATE KEY-----\n" + "K" * 40 + "\ntrailing words"
        red = rt.redact(text)
        self.assertNotIn("K" * 10, red)
        self.assertNotIn("trailing", red)
        self.assertTrue(red.startswith("note "))
        closed = rt.redact("a -----BEGIN " + "PRIVATE KEY-----\n" + "K" * 40 + "\n-----END " + "PRIVATE KEY----- tail")
        self.assertNotIn("K" * 10, closed)
        self.assertIn("tail", closed)

    def test_redact_keeps_repo_relative_paths(self):
        self.assertEqual(rt.redact("see app/Users/model.py and https://h.invalid/home/page"),
                         "see app/Users/model.py and https://h.invalid/home/page")
        self.assertEqual(rt.redact("at /home/name/x now"), "at ~ now")

    def test_redact_keeps_the_closing_bracket_after_a_home_path(self):
        self.assertEqual(rt.redact("(see /home/name/x/a.py) ok"), "(see ~) ok")
        self.assertEqual(rt.redact("(C:\\Users\\name\\x\\y.txt), [/Users/name/z]"), "(~), [~]")
        self.assertEqual(rt.redact("<C:/Users/name/f>"), "<~>")
        self.assertEqual(rt.redact("/home/me/a.py:12) x"), "~) x")

    def test_redact_brackets_inside_a_path_do_not_end_it(self):
        self.assertEqual(rt.redact("see /home/me/a(1).py now"), "see ~ now")
        self.assertEqual(rt.redact("see /home/me/proj(1)/secret/f now"), "see ~ now")
        self.assertEqual(rt.redact("(/home/me/proj(1)/secret/f)"), "(~)")
        self.assertEqual(rt.redact("[/home/me]"), "[~]")
        self.assertEqual(rt.redact("(/home/me)"), "(~)")


class RedactPerformanceTests(unittest.TestCase):
    """Pathological inputs must finish in well under the bound (the unanchored patterns were quadratic)."""
    BOUND = 1.0  # seconds; the fixed patterns take milliseconds, the old ones minutes

    def timed(self, text):
        import time
        start = time.perf_counter()
        out = rt.redact(text)
        self.assertLess(time.perf_counter() - start, self.BOUND)
        return out

    def test_long_word_string(self):
        text = "a" * 50000
        self.assertEqual(self.timed(text), text)

    def test_long_dotted_and_dashed_runs(self):
        for text in ("a." * 25000, "-a" * 25000, "a@" * 25000, "token" * 10000 + " x", "-." * 25000,
                     "_" + "a." * 25000, "a." * 25000 + "://x", "a@b.co%" * 8000, "a@b.c" + "-a" * 25000):
            with self.subTest(text[:8]):
                self.timed(text)

    def test_home_path_adversarial_inputs(self):
        for text in (")" * 50000, "(" * 50000, "/home/" * 8000, "/home/a" + ")" * 50000, "/home/a" + ")a" * 25000,
                     "C:\\Users\\a" + "\\" * 50000, "/home/a/(" * 6000, "/home/a" + "()" * 25000):
            with self.subTest(text[:12]):
                self.timed(text)

    def test_anchoring_keeps_the_same_redactions(self):
        self.assertEqual(rt.redact("my_api_key=abc123 end"), "[redacted] end")
        self.assertEqual(rt.redact("x PASSWORD: hunter2 y"), "x [redacted] y")
        self.assertEqual(rt.redact("mail ada@example.test now"), "mail [redacted] now")
        self.assertEqual(rt.redact("see https://u:p@h.invalid/x"), "see [redacted]h.invalid/x")

    def test_long_email_local_part_and_long_scheme_are_still_redacted(self):
        self.assertEqual(rt.redact("x" * 70 + "@example.test"), "[redacted]")
        self.assertEqual(rt.redact("mail " + "x" * 5000 + "@example.test now"), "mail [redacted] now")
        self.assertEqual(rt.redact("a" * 40 + "://u:pw@h/x"), "[redacted]h/x")
        self.assertEqual(rt.redact("see " + "a" * 5000 + "://u:pw@h/x"), "see [redacted]h/x")

    def test_email_after_a_match_in_the_same_character_run_is_redacted(self):
        self.assertEqual(rt.redact("a@b.co%c@d.co"), "[redacted][redacted]")


class OrderTests(unittest.TestCase):
    def order(self, children):
        with tempfile.TemporaryDirectory() as d:
            f = write(Path(d) / "c.json", json.dumps(children))
            code, out, err = run(["order", "--children", str(f)])
        return code, (json.loads(out) if out.strip() else None), err

    @staticmethod
    def child(issue, pr, **kw):
        base = {"issue": issue, "pr": pr, "state": "open", "base": "main", "head": f"feat/{issue}",
                "priority": "P2", "blocked_by": [], "files": []}
        base.update(kw)
        return base

    def test_fixture_stacked_blocked_overlap(self):
        data = json.loads(body("conclave_children.json"))
        code, res, _ = self.order(data)
        self.assertEqual(code, 0)
        self.assertEqual([o["pr"] for o in res["order"]], [31, 32, 33])
        self.assertIn("stacked on PR #31", res["order"][1]["why"])
        self.assertIn("blocked by #21", res["order"][2]["why"])
        self.assertTrue(any("PR #31 and PR #33" in w and "src/shared.py" in w for w in res["warnings"]))

    def test_tie_break_priority_then_number(self):
        code, res, _ = self.order([self.child(1, 12, priority="P2"), self.child(2, 11, priority="P2"),
                                   self.child(3, 15, priority="P0"), self.child(4, 10, priority="P3")])
        self.assertEqual([o["pr"] for o in res["order"]], [15, 11, 12, 10])

    def test_cycle_exit_4(self):
        code, res, err = self.order([self.child(1, 11, blocked_by=[2]), self.child(2, 12, blocked_by=[1])])
        self.assertEqual(code, 4)
        self.assertIn("cycle", err)

    def test_stacked_cycle_exit_4(self):
        code, _, _ = self.order([self.child(1, 11, base="feat/2", head="feat/1"), self.child(2, 12, base="feat/1", head="feat/2")])
        self.assertEqual(code, 4)

    def test_closed_unmerged_and_missing_pr_warn(self):
        code, res, _ = self.order([self.child(1, 11, state="closed"), self.child(2, None, state="open"),
                                   self.child(3, 13, blocked_by=[1])])
        self.assertEqual(code, 0)
        self.assertEqual([o["pr"] for o in res["order"]], [13])
        text = " | ".join(res["warnings"])
        self.assertIn("closed without merging", text)
        self.assertIn("issue #2 has no PR", text)
        self.assertIn("blocked by #1", text)

    def test_merged_children_do_not_block(self):
        code, res, _ = self.order([self.child(1, 11, state="merged"), self.child(2, 12, blocked_by=[1])])
        self.assertEqual([o["pr"] for o in res["order"]], [12])

    def test_gh_style_uppercase_states(self):
        code, res, _ = self.order([self.child(1, 11, state="MERGED"), self.child(2, 12, state="CLOSED"),
                                   self.child(3, 13, state="OPEN", blocked_by=[1]),
                                   self.child(4, 14, state="Open", blocked_by=[2])])
        self.assertEqual(code, 0)
        self.assertEqual([o["pr"] for o in res["order"]], [13, 14])
        text = " | ".join(res["warnings"])
        self.assertIn("PR #12 (issue #2) is closed without merging", text)
        self.assertIn("PR #14 is blocked by #2", text)

    def test_children_wrapper_and_stdin(self):
        data = json.loads(body("conclave_children.json"))
        for payload in (data["children"], {"children": data["children"]}):
            code, out, _ = run(["order", "--children", "-"], json.dumps(payload))
            self.assertEqual((code, [o["pr"] for o in json.loads(out)["order"]]), (0, [31, 32, 33]))

    def test_bad_input_exit_2(self):
        self.assertEqual(run(["order", "--children", str(HERE / "nope.json")])[0], 2)
        self.assertEqual(run(["order", "--children", "-"], "{not json")[0], 2)


class FixtureShapeTests(unittest.TestCase):
    """The recorded gh-style fixtures carry the fields the sweep, checks and conclave recipes rely on."""

    @staticmethod
    def load(name):
        return json.loads(body(name))

    def test_pr_fixtures(self):
        for name, state in (("pr_9_merged.json", "MERGED"), ("pr_10_merged.json", "MERGED"), ("pr_10_open.json", "OPEN")):
            with self.subTest(name):
                pr = self.load(name)
                for key in ("number", "title", "state", "baseRefName", "headRefName", "mergedAt", "statusCheckRollup"):
                    self.assertIn(key, pr)
                self.assertEqual(pr["state"], state)
                self.assertEqual(pr["mergedAt"] is not None, state == "MERGED")
        self.assertEqual(self.load("pr_10_open.json")["headRefName"], self.load("pr_10_merged.json")["headRefName"])

    def test_issue_and_run1_timeline_is_coherent(self):
        issue = self.load("issue_7_closed.json")
        self.assertEqual(issue["state"], "CLOSED")
        self.assertTrue(all(isinstance(lb, dict) and "name" in lb for lb in issue["labels"]))
        merged_at = self.load("pr_9_merged.json")["mergedAt"]
        run1 = self.load("issue_7_comments_run1.json")["comments"][0]
        m = rt.MARKER_RE.match(run1["body"].splitlines()[0])
        self.assertIsNotNone(m)
        self.assertEqual(run1["body"], body("retro_run1_body.md"))
        at = rt.parse_iso(m.group(4))
        self.assertGreater(at, rt.parse_iso(merged_at))
        self.assertGreaterEqual(at, rt.parse_iso(issue["closedAt"]))
        self.assertEqual(issue["closedAt"][:10], merged_at[:10])
        self.assertGreater(rt.parse_iso(self.load("pr_10_merged.json")["mergedAt"]), at)

    def test_runs_newest_by_created_at_decides_checks(self):
        def newest(runs):
            return max(runs, key=lambda r: r["createdAt"])["conclusion"]
        failing, passing = self.load("runs_7_failing.json"), self.load("runs_7_passing.json")
        self.assertEqual(newest(failing), "failure")
        self.assertNotEqual(failing[0]["createdAt"], failing[1]["createdAt"])
        self.assertEqual(newest(passing), "success")
        for r in (*failing, *passing):
            for key in ("databaseId", "conclusion", "headSha", "workflowName", "createdAt", "url"):
                self.assertIn(key, r)

    def test_conclave_plan_matches_children(self):
        data = self.load("conclave_children.json")
        self.assertIn("conclave", [lb["name"] for lb in data["plan"]["labels"]])
        listed = [int(n) for n in re.findall(r"^- \[[ x]\] #(\d+)", data["plan"]["body"], re.M)]
        self.assertEqual(listed, [c["issue"] for c in data["children"]])
        for c in data["children"]:
            for key in ("issue", "pr", "state", "base", "head", "priority", "blocked_by", "files"):
                self.assertIn(key, c)


class ScratchRepoTests(unittest.TestCase):
    """Recipe check: documents the git commands the sweep recipe uses (`log --all --grep`, `base^1..head`) against a
    throwaway repo. It exercises git itself, not retro_tools.py."""

    def test_grep_finds_issue_commits_after_merge(self):
        with tempfile.TemporaryDirectory() as d:
            def git(*a):
                cmd = ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *a]
                return subprocess.run(cmd, cwd=d, check=True, capture_output=True, text=True, encoding="utf-8").stdout
            git("init", "-q", "-b", "main")
            git("commit", "-q", "--allow-empty", "-m", "chore: init")
            git("checkout", "-q", "-b", "feat/7-thing")
            git("commit", "-q", "--allow-empty", "-m", "feat: #7 add thing")
            git("commit", "-q", "--allow-empty", "-m", "fix: #7 handle edge")
            git("checkout", "-q", "main")
            git("merge", "-q", "--no-ff", "-m", "Merge feat/7-thing", "feat/7-thing")
            hits = git("log", "--all", "--grep", "#7", "--format=%s").splitlines()
            self.assertEqual(sorted(hits), ["feat: #7 add thing", "fix: #7 handle edge"])
            self.assertEqual(git("log", "main^1..feat/7-thing", "--format=%s").splitlines(),
                             ["fix: #7 handle edge", "feat: #7 add thing"])


class StaticContractTests(unittest.TestCase):
    def need(self, path: Path):
        self.assertTrue(path.is_file(), f"required file missing: {path.relative_to(ROOT).as_posix()}")
        return path.read_text(encoding="utf-8")

    def test_skill_phases_in_order_and_checkpoints(self):
        text = self.need(SKILL)
        pos = [text.find(f"## Phase {n}") for n in range(1, 8)]
        self.assertTrue(all(p >= 0 for p in pos), f"missing phase heading: {pos}")
        self.assertEqual(pos, sorted(pos))
        for cp in ("R1", "R2", "R3"):
            self.assertIn(cp, text)

    def test_skill_size_limit(self):
        self.assertLessEqual(len(self.need(SKILL).encode("utf-8")), 25 * 1024)

    def test_comment_format_lists_every_heading_and_kind(self):
        text = self.need(CTX / "comment-format.md")
        lines = text.splitlines()
        for h in rt.HEADINGS:
            self.assertIn(f"### {h}", lines, f"heading template line '### {h}' missing from comment-format.md")
        table_rows = [ln for ln in lines if ln.lstrip().startswith("|")]
        for k in rt.KINDS:
            token = re.compile(rf"`{re.escape(k)}(?::<?\w*>?)?`")
            self.assertTrue(any(token.search(row) for row in table_rows),
                            f"kind {k!r} has no table row (backticked token) in comment-format.md")

    def test_referenced_paths_exist(self):
        self.need(SKILL)
        self.assertTrue(CTX.is_dir(), "context directory missing: .claude/context/retrospective")
        files = [SKILL, *sorted(CTX.glob("*.md"))]
        pat = re.compile(r"`((?:\.claude/|~/)?[\w./-]*\.(?:md|py|json|txt))`")
        for f in files:
            for ref in set(pat.findall(f.read_text(encoding="utf-8"))):
                if "<" in ref or "*" in ref or ref.startswith("~/"):
                    continue
                if "/" not in ref:
                    candidates = [HERE / ref, ROOT / ref, f.parent / ref, CTX / ref]
                else:
                    candidates = [ROOT / ref]
                with self.subTest(f"{f.name} -> {ref}"):
                    self.assertTrue(any(c.is_file() for c in candidates), f"{ref} does not resolve")


if __name__ == "__main__":
    unittest.main(verbosity=1)
