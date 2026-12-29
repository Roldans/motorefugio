#!/usr/bin/env python3
"""Self-test for the read-only guard (stdlib unittest). Run: python .claude/scripts/test_readonly_guard.py"""
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCRIPT = HERE / "readonly_guard.py"
sys.path.insert(0, str(HERE))
import readonly_guard as rg  # noqa: E402
import validate  # noqa: E402
from git_guard import tokenize  # noqa: E402

MSG = "Blocked by Kingdom Code read-only guard"

BLOCK = [
    "echo a\\ # ; rm y",
    "echo x\\ # > f",
    "cat a\\;# ; rm y",
    "git status\\ #\nrm x",
    'rg -e ";" echo --pre=rm .',
    'grep -e "&&" cat --output=x',
    'uniq ";" cat',
    "echo '|' tee f",
    'echo "&" rm x',
    "echo ';;'",
    "git checkout main -- x",
    "git checkout main",
    "git restore x",
    "git restore --staged x",
    "git stash",
    "git stash push",
    "git stash drop",
    "git apply x.patch",
    "git worktree add ../w",
    "git reset",
    "git reset --soft HEAD~1",
    "git switch main",
    "git clean -n",
    "git commit -m x",
    "git add .",
    "git rm x",
    "git mv a b",
    "git fetch",
    "git push",
    "git pull",
    "git diff --output=f",
    "git diff --output f",
    "git log --output=f",
    "git show --out=f HEAD",
    "git -c core.pager=x diff",
    "git -C . diff",
    "git branch newbranch",
    "git branch -D old",
    "git branch -m a b",
    "git config user.name x",
    "git config --unset user.name",
    "git config --list set a.b 1",
    "git config --get set",
    "git config set a.b 1",
    "git config --list a.b",
    "git config --get-regexp unset x",
    "git grep -O pattern",
    "git grep -nOrm pattern",
    "git grep -nOtrue pattern",
    "git grep --open=rm pattern",
    "git grep --open-files=true pattern",
    "git grep --open-files-in-pager=x pattern",
    "git grep --op=x pattern",
    "file --compile -m x f",
    "file --compile",
    "file --comp=x f",
    "file --c f",
    "python .claude/scripts/test_git_guard.py",
    "python -B .claude/scripts/test_readonly_guard.py",
    "python3 .claude/scripts/test_validate.py",
    "git",
    "git diff {--output=f,}",
    "cp a b",
    "mv a b",
    "rm x",
    "rm -rf .",
    "touch x",
    "mkdir d",
    "echo x > f",
    "echo x >> f",
    "echo x &> f",
    "echo x >| f",
    "git diff > out.patch",
    "git diff 2> err.txt",
    "cat f > g",
    "cat < f",
    "cat <<EOF\nx\nEOF",
    "sed -i s/a/b/ f",
    "sed s/a/b/ f",
    "awk '{print}' f",
    "tee f",
    "echo x | tee f",
    "python x.py",
    "python -c 'print(1)'",
    "python -m pytest",
    "python -B .claude/scripts/../x.py",
    "python -B .claude/scripts/validate.py extra",
    "python .claude/scripts/build_plugin.py",
    "python ./.claude/scripts/validate.py",
    "bash -c 'git status'",
    "sh -c 'cp a b'",
    "eval ls",
    "source x.sh",
    "xargs rm",
    "git ls-files | xargs rm",
    "git status && cp a b",
    "git status; rm x",
    "git status\nrm x",
    "git status & rm x",
    "echo $(cp a b)",
    "$(cp a b)",
    "echo `cp a b`",
    'echo "$(cp a b)"',
    "cat <(echo x)",
    "git diff $'--output=f'",
    "git diff --out${X}put=f",
    "git diff $X",
    "X=1 git status",
    "FOO=bar python -B .claude/scripts/validate.py",
    "env git status",
    "sudo git status",
    "./git status",
    "/usr/bin/git status",
    "find . -delete",
    "find . -exec rm {} ;",
    "find . -execdir rm {} ;",
    "find . -ok rm {} ;",
    "find . -fprintf out x",
    "find . -fls out",
    "sort --compress-program=x in",
    "git branch --set-upstream-to=origin/main",
    "git stash show --output=f",
    "echo x >&f",
    "git status # x\\\ncp a b",
    "git status \\\n&& rm x",
    "git status \\\r\n&& rm x",
    "find . -name x -fprint out",
    "sort -o out in",
    "sort --output=out in",
    "sort in -oout",
    "uniq in out",
    "uniq in",
    "echo x | uniq - f",
    "git diff main | uniq - out.txt",
    "uniq -- - out",
    "uniq -c - out",
    "file -C",
    "rg --pre cmd x",
    "printf -v X hi",
    "gh pr view 5",
    "gh pr diff 5",
    "gh pr list --state open",
    "gh pr checks 5",
    "gh issue view 58",
    "gh issue list --label bug",
    "gh pr merge 5",
    "gh pr create",
    "gh issue create",
    "gh api repos/x/y",
    "gh pr view 5 --web",
    "gh pr checks 5 --watch",
    "curl http://x",
    "pip install x",
    "npm test",
    "ln -s a b",
    "chmod +x f",
    "dd if=a of=b",
    "(cp a b)",
    "f() { cp a b; }; f",
    "echo 'unterminated",
]

ALLOW = [
    "echo 'a' # note",
    "git status # x",
    "echo a#b",
    "git diff main...HEAD",
    "git diff main",
    "git diff --stat main",
    "git diff --stat",
    "git diff 4ab1841 --name-only",
    "git diff 4ab1841...HEAD -- .claude/scripts/git_guard.py",
    "git status --porcelain",
    "git status",
    "git log --oneline -5",
    "git log -n 30 --oneline",
    "git log --format=%h -3",
    "git log -S foo --oneline",
    "git show HEAD",
    "git show HEAD:CLAUDE.md",
    "git show 4ab1841 --stat",
    "git merge-base HEAD origin/main",
    "git blame -L 1,20 CLAUDE.md",
    "git grep -n pattern",
    "git grep -n iex -- .claude",
    "git ls-files",
    "git ls-files --others --exclude-standard",
    "git rev-parse --abbrev-ref HEAD",
    "git cat-file -p HEAD",
    "git rev-list --count HEAD",
    "git describe --tags",
    "git for-each-ref '--format=%(refname)' refs/heads",
    "git --no-pager diff main",
    "git branch",
    "git branch --list",
    "git branch -a",
    "git branch --show-current",
    "git branch --contains HEAD",
    "git stash list",
    "git stash show",
    "git config --get user.name",
    "git config --list",
    "git diff main | head",
    "git diff main | head -50",
    "git diff main...HEAD | wc -l",
    "git status --porcelain | grep foo",
    "git log --oneline | head -5 | wc -l",
    "git diff main && git status",
    "git diff main; git status",
    "git status 2>&1",
    "git status 2>/dev/null",
    "git diff main >/dev/null",
    "git log --oneline 2>&1 | head",
    "python .claude/scripts/validate.py",
    "python -B .claude/scripts/validate.py",
    "python3 -B .claude/scripts/validate.py",
    "git grep -n -e foo -- .claude",
    "file --brief CLAUDE.md",
    "cat CLAUDE.md",
    "cat CLAUDE.md | head -20",
    "ls",
    "ls -la .claude/scripts",
    "head -20 CLAUDE.md",
    "tail -n 5 CLAUDE.md",
    "wc -l CLAUDE.md",
    "grep -n foo CLAUDE.md",
    "grep -rn 'foo$' .claude",
    "grep -c \"x$\" CLAUDE.md",
    "rg -n foo .claude",
    "rg -n 'a|b' .claude",
    "find . -name '*.py' -not -path './.git/*'",
    "pwd",
    "echo hello",
    "printf '%s\\n' hello",
    "sort CLAUDE.md",
    "sort -u -k1,1 CLAUDE.md",
    "uniq -c",
    "cut -d, -f1",
    "diff CLAUDE.md README.md",
    "sha256sum CLAUDE.md",
    "stat CLAUDE.md",
    "file CLAUDE.md",
    "true",
]

NO_PYTHON_BLOCK = [
    "python .claude/scripts/validate.py",
    "python -B .claude/scripts/validate.py",
    "python3 -B .claude/scripts/validate.py",
    "git status && python -B .claude/scripts/validate.py",
]

# Hand-maintained floor of forms the read-only agents' files tell them to run; extracted_agent_forms() adds the
# backticked `git ...` / `python ...` forms found in reviewer.md and investigator.md (read-only subcommands only).
AGENT_FORMS = [
    "git diff 4ab1841",
    "git diff 4ab1841...HEAD",
    "git diff origin/main",
    "git status --porcelain",
    "git log",
    "git log -n 30 --oneline",
    "git show HEAD",
    "git merge-base HEAD origin/main",
    "git blame CLAUDE.md",
    "git grep -n foo",
    "git ls-files",
    "python -B .claude/scripts/validate.py",
]


def extracted_agent_forms() -> list:
    out = []
    for name in ("reviewer", "investigator"):
        text = (ROOT / ".claude" / "agents" / f"{name}.md").read_text(encoding="utf-8")
        for form in re.findall(r"`((?:git|python3?) [^`]*)`", text):
            form = re.sub(r"<[^>]*>", "HEAD", form)
            words = form.split()
            if (words[0] == "git" and words[1] in rg.GIT_SUBS) or form == "python -B .claude/scripts/validate.py":
                out.append(form)
    return sorted(set(out))


def run(command=None, payload=None, raw=None, args=()):
    if raw is None:
        raw = json.dumps(payload if payload is not None else {"tool_name": "Bash", "tool_input": {"command": command}})
    if isinstance(raw, str):
        raw = raw.encode("utf-8")
    return subprocess.run([sys.executable, str(SCRIPT), *args], input=raw, capture_output=True, timeout=30)


class ReadOnlyGuard(unittest.TestCase):
    @staticmethod
    def verdict(cmd):
        try:
            return rg.analyse(cmd)
        except Exception as e:  # noqa: BLE001 - mirrors the hook: an analysis error blocks
            return str(e)

    def test_blocked_commands(self):
        for cmd in BLOCK:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.verdict(cmd), cmd)
        for cmd in BLOCK:
            with self.subTest(cmd=cmd):
                r = run(cmd)
                self.assertEqual(r.returncode, 2, r.stderr.decode())
                self.assertIn(MSG, r.stderr.decode())

    def test_allowed_commands(self):
        for cmd in ALLOW:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.verdict(cmd), cmd)
        for cmd in ALLOW:
            with self.subTest(cmd=cmd):
                r = run(cmd)
                self.assertEqual(r.returncode, 0, r.stderr.decode())

    def test_exact_forms_in_agent_files_are_allowed(self):
        extracted = extracted_agent_forms()
        self.assertGreaterEqual(len(extracted), 5, extracted)
        for cmd in AGENT_FORMS + extracted:
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.verdict(cmd), cmd)

    def test_quoted_separators_are_masked_only_when_asked(self):
        self.assertEqual(tokenize('rg -e ";" x'), ["rg", "-e", ";", "x"])
        marked = tokenize('rg -e ";" x', mark_quoted=True)
        self.assertEqual(marked[:2], ["rg", "-e"])
        self.assertTrue(all("\ue000" <= c <= "\uf8ff" for c in marked[2]))
        self.assertEqual(tokenize("rg 'a|b' x", mark_quoted=True), ["rg", "a|b", "x"])
        self.assertEqual(tokenize("a ; b", mark_quoted=True), ["a", ";", "b"])
        self.assertEqual(tokenize("a 'x\\'; b", mark_quoted=True)[:2], ["a", "x\\"])

    def test_real_placeholder_characters_in_input(self):
        for ch in ("\ue000", "\ue001", "\ue006"):
            for cmd in (f"cat {ch} x", f"echo {ch}"):
                with self.subTest(cmd=cmd):
                    self.assertIsNotNone(rg.analyse(cmd), cmd)
                    self.assertEqual(run(cmd).returncode, 2)
            cmd = f"cat a{ch}b"
            with self.subTest(cmd=cmd):
                self.assertIsNone(rg.analyse(cmd), cmd)
                segs = rg.split_segments(tokenize(cmd, mark_quoted=True))
                self.assertEqual(len(segs), 1)
                self.assertEqual(len(segs[0]), 2)
                self.assertEqual(run(cmd).returncode, 0)

    def test_escaped_space_before_hash_is_not_a_comment(self):
        self.assertIn("rm", tokenize("echo a\\ # ; rm y"))
        self.assertEqual(tokenize("git status # x"), ["git", "status"])

    def test_no_python_mode_blocks_every_python(self):
        for cmd in NO_PYTHON_BLOCK:
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(rg.analyse(cmd, True), cmd)
                self.assertIsNone(rg.analyse(cmd), cmd)
                r = run(cmd, args=("--no-python",))
                self.assertEqual(r.returncode, 2, r.stderr.decode())
                self.assertEqual(run(cmd).returncode, 0)
        self.assertEqual(run("git status", args=("--no-python",)).returncode, 0)
        self.assertEqual(run("git grep -n x", args=("--no-python",)).returncode, 0)

    def test_unknown_argument_fails_closed(self):
        for args in (("--bogus",), ("--no-python", "x"), ("-h",), ("",)):
            with self.subTest(args=args):
                r = run("git status", args=args)
                self.assertEqual(r.returncode, 2)
                self.assertIn(MSG, r.stderr.decode())

    def test_no_pipe_chain_hides_a_write(self):
        for cmd in ("git diff main | cp a b", "git diff main | head && rm x", "cat f | sort | tee g"):
            with self.subTest(cmd=cmd):
                self.assertIsNotNone(self.verdict(cmd), cmd)

    def test_malformed_input_fails_closed(self):
        cases = [
            b"",
            b"not json",
            b"{",
            b"[]",
            b"null",
            b'"git status"',
            b"{}",
            b'{"tool_name": "Bash"}',
            b'{"tool_name": "Bash", "tool_input": null}',
            b'{"tool_name": "Bash", "tool_input": []}',
            b'{"tool_name": "Bash", "tool_input": {}}',
            b'{"tool_name": "Bash", "tool_input": {"command": ""}}',
            b'{"tool_name": "Bash", "tool_input": {"command": "   "}}',
            b'{"tool_name": "Bash", "tool_input": {"command": 5}}',
            b'{"tool_name": "Bash", "tool_input": {"command": ["git", "status"]}}',
            b'{"tool_name": "Bash", "tool_input": {"command": "git status\\u0000"}}',
            b'{"tool_name": 5, "tool_input": {"command": "git status"}}',
            b'{"tool_name": "Write", "tool_input": {"command": "git status"}}',
            b"\xff\xfe\x00garbage",
        ]
        for raw in cases:
            with self.subTest(raw=raw):
                r = run(raw=raw)
                self.assertEqual(r.returncode, 2)
                self.assertIn(MSG, r.stderr.decode())

    def test_broken_git_guard_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "readonly_guard.py").write_text(SCRIPT.read_text(encoding="utf-8"), encoding="utf-8")
            (Path(d) / "git_guard.py").write_text("def broken(:\n", encoding="utf-8")
            r = subprocess.run([sys.executable, str(Path(d) / "readonly_guard.py")], input=b"{}", capture_output=True, timeout=30)
        self.assertEqual(r.returncode, 2, r.stderr.decode())
        self.assertIn(MSG, r.stderr.decode())

    def test_tool_name_optional_and_case_insensitive(self):
        self.assertEqual(run(payload={"tool_input": {"command": "git status"}}).returncode, 0)
        self.assertEqual(run(payload={"tool_name": "bash", "tool_input": {"command": "git status"}}).returncode, 0)
        self.assertEqual(run(payload={"tool_input": {"command": "rm x"}}).returncode, 2)

    def test_utf8_bom_input_still_analysed(self):
        self.assertEqual(run(raw=b"\xef\xbb\xbf" + json.dumps({"tool_input": {"command": "git status"}}).encode()).returncode, 0)
        self.assertEqual(run(raw=b"\xef\xbb\xbf" + json.dumps({"tool_input": {"command": "rm x"}}).encode()).returncode, 2)


class Contract(unittest.TestCase):
    def test_script_exists_and_states_limits(self):
        doc = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("NOT a sandbox", doc)
        self.assertIn("observed working once (2026-12-28)", doc)
        self.assertIn("plugin support UNVERIFIED", doc)
        self.assertIn("fail open", doc)
        self.assertIn("the env guard hook covers only the Read and Grep tools", doc)

    def test_readonly_agents_wire_the_hook(self):
        for name in ("reviewer", "investigator"):
            text = (ROOT / ".claude" / "agents" / f"{name}.md").read_text(encoding="utf-8")
            head = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n", text, re.S).group(1)
            self.assertTrue(validate._guard_hook_declared(head, validate.READONLY_GUARD_COMMANDS[name]), name)
            self.assertEqual("--no-python" in head, name == "investigator", name)
            self.assertIn("plugin support UNVERIFIED", text, name)

    def test_settings_json_unchanged_by_the_guard(self):
        settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
        self.assertNotIn("readonly_guard.py", json.dumps(settings))

    def test_listed_in_claude_md_and_ci(self):
        claude = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertIn("python .claude/scripts/test_readonly_guard.py", claude)
        yml = (ROOT / ".github" / "workflows" / "validate.yml").read_text(encoding="utf-8")
        self.assertIn("python .claude/scripts/test_readonly_guard.py", yml)


if __name__ == "__main__":
    unittest.main()
