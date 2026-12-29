#!/usr/bin/env python3
"""Tests for economy_tools.py and the economy static contract (stdlib unittest).

Run: python .claude/scripts/test_economy_tools.py

StaticContractTests read instruction files owned by the instruction-file slice (skill, commands, context docs).
Their method names carry the marker `sliceA`; they need that slice merged and only pass on the merged tree.
Every other class is self-contained.
"""
import atexit
import contextlib
import copy
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIX = HERE / "fixtures" / "economy"
sys.path.insert(0, str(HERE))
import conclave_tools as ct  # noqa: E402
import economy_tools as et  # noqa: E402
import retro_tools as rt  # noqa: E402
import validate  # noqa: E402

CFG = et.config_resolver.load(ROOT, local=False)
SINCE = "2026-03-01T00:00:00Z"
REPO = "/work/demo-repo"
PRICING = str(FIX / "pricing.json")
PRICES = json.loads((FIX / "pricing.json").read_text(encoding="utf-8"))["models"]
CANARIES = ("PROMPT-CANARY-5521", "TEXT-CANARY-8842", "zz-private-canary", "demo-repo", "elsewhere")


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def config_dir(tmp: Path, patch=None) -> Path:
    cfg = copy.deepcopy(CFG)
    for dotted, value in (patch or {}).items():
        cur = cfg
        *parents, leaf = dotted.split(".")
        for p in parents:
            cur = cur[p]
        cur[leaf] = value
    write(tmp / "kingdom.config.json", json.dumps(cfg, indent=2))
    return tmp


_CFGDIR = Path(tempfile.mkdtemp())
atexit.register(shutil.rmtree, _CFGDIR, ignore_errors=True)
BASE_CFG = config_dir(_CFGDIR)  # tracked config copy with no pricing file beside it


def run(argv, config_root=BASE_CFG, stdin_text=None):
    out, err = io.StringIO(), io.StringIO()
    full = (["--config-root", str(config_root)] if config_root else []) + list(argv)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = et.main(full)
    except SystemExit as e:  # argparse rejects a malformed command line with exit 2
        code = e.code
    return code, out.getvalue(), err.getvalue()


def jrun(argv, **kw):
    code, out, err = run(argv, **kw)
    return code, (json.loads(out) if out.strip().startswith("{") else None), err


def build_root(tmp: Path, main=True, agent=True, other=False) -> Path:
    root = tmp / "transcripts"
    if main:
        write(root / "proj-a" / "s-main.jsonl", (FIX / "main.jsonl").read_text(encoding="utf-8"))
    if agent:
        write(root / "proj-a" / "s-main" / "subagents" / "agent-1.jsonl", (FIX / "agent-1.jsonl").read_text(encoding="utf-8"))
    if other:
        write(root / "proj-b" / "other.jsonl", (FIX / "other.jsonl").read_text(encoding="utf-8"))
    return root


def report(root, extra=(), pricing=True, **kw):
    argv = ["report", "--since", SINCE, "--repo-path", REPO, "--root", str(root)]
    if pricing:
        argv += ["--pricing-file", PRICING]
    return jrun([*argv, *extra], **kw)


def total_priced(bucket_map):
    return sum(Decimal(str(b["usd_priced"])) for b in bucket_map.values())


# --- synthetic transcript builders (attribution cases) -----------------------------------------------------

def U(i=0, o=0, cw=0, cr=0):
    return {"input_tokens": i, "output_tokens": o, "cache_creation_input_tokens": cw, "cache_read_input_tokens": cr}


def asst(ts, mid, usage=None, branch=None, blocks=None, sid="s1", side=False, model="claude-sonnet-x"):
    rec = {"type": "assistant", "timestamp": ts, "cwd": REPO, "sessionId": sid, "isSidechain": side,
           "message": {"id": mid, "role": "assistant", "model": model, "content": blocks or [],
                       "usage": usage or U(1000)}}
    if branch:
        rec["gitBranch"] = branch
    return rec


def usr(ts, text, branch=None, sid="s1"):
    rec = {"type": "user", "timestamp": ts, "cwd": REPO, "sessionId": sid, "message": {"role": "user", "content": text}}
    if branch:
        rec["gitBranch"] = branch
    return rec


def cmd(name):
    return f"<command-name>/{name}</command-name>"


def skill_use(name):
    return [{"type": "tool_use", "id": "x", "name": "Skill", "input": {"skill": name}}]


def read_use(path):
    return [{"type": "tool_use", "id": "y", "name": "Read", "input": {"file_path": path}}]


def jsonl(recs):
    return "\n".join(json.dumps(r) for r in recs) + "\n"


def labels(recs, cfg_patch=None, subagent_recs=None, field="by_skill", agent_name="agent-1"):
    """Run a report over one synthetic main transcript (and optional subagent files) and return a dimension."""
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        root = tmp / "t"
        write(root / "p" / "s1.jsonl", jsonl(recs))
        for i, srecs in enumerate(subagent_recs or []):
            write(root / "p" / "s1" / "subagents" / f"{agent_name}-{i}.jsonl", jsonl(srecs))
        cfgd = config_dir(tmp / "cfg", cfg_patch)
        code, data, err = jrun(["report", "--since", SINCE, "--repo-path", REPO, "--root", str(root),
                                "--pricing-file", PRICING], config_root=cfgd)
    assert code == 0, err
    return data[field]


def tokens_by(bucket_map):
    return {k: v["input"] for k, v in bucket_map.items()}


# --- oracle ----------------------------------------------------------------------------------------------

class OracleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as d:
            cls.code, cls.data, _ = report(build_root(Path(d)))

    def test_exit_and_header(self):
        d = self.data
        self.assertEqual(self.code, 0)
        self.assertEqual(d["schema"], "economy-report/v1")
        self.assertEqual((d["sessions"], d["messages"]), (2, 8))
        self.assertEqual(d["window"]["since"], SINCE)
        self.assertEqual(d["scope"], {"all_repos": False, "repo_paths": 1})
        self.assertEqual(d["pricing"]["source_file"], "custom")
        self.assertEqual(d["pricing"]["as_of"], "2026-03-01")

    def test_totals(self):
        t = self.data["totals"]
        self.assertEqual({k: t[k] for k in ("input", "output", "cache_write", "cache_read")},
                         {"input": 12500, "output": 2400, "cache_write": 400, "cache_read": 12000})
        self.assertIsNone(t["usd"])
        self.assertEqual(t["usd_priced"], 0.078)

    def test_by_model(self):
        m = self.data["by_model"]
        self.assertEqual(m["claude-opus-x"], {"input": 1200, "output": 300, "cache_write": 400, "cache_read": 2000,
                                              "usd": 0.034, "usd_priced": 0.034})
        self.assertEqual(m["claude-sonnet-x"], {"input": 11000, "output": 2000, "cache_write": 0, "cache_read": 10000,
                                                "usd": 0.044, "usd_priced": 0.044})
        self.assertEqual(m["claude-haiku-x"], {"input": 300, "output": 100, "cache_write": 0, "cache_read": 0,
                                               "usd": None, "usd_priced": 0})

    def test_by_day(self):
        d = self.data["by_day"]
        self.assertEqual({k: (v["usd"], v["usd_priced"]) for k, v in d.items()},
                         {"2026-03-01": (0.067, 0.067), "2026-03-02": (None, 0.01), "2026-03-03": (0.001, 0.001)})

    def test_by_skill(self):
        s = self.data["by_skill"]
        self.assertEqual({k: (v["usd"], v["usd_priced"]) for k, v in s.items()},
                         {"captain": (0.032, 0.032), "dev-flow": (0.044, 0.044), "demo-skill": (None, 0),
                          "retrospective": (0.002, 0.002)})

    def test_by_issue(self):
        i = self.data["by_issue"]
        self.assertEqual({k: (v["usd"], v["usd_priced"]) for k, v in i.items()},
                         {"#12": (0.067, 0.067), "(none)": (None, 0.011)})

    def test_attribution_and_alerts(self):
        d = self.data
        self.assertEqual(d["attribution"], {"messages_with_skill": 8, "messages_with_issue": 4, "messages_total": 8})
        self.assertEqual(d["unpriced"], ["claude-haiku-x"])
        self.assertEqual(len(d["alerts"]), 1)
        self.assertEqual((d["alerts"][0]["kind"], d["alerts"][0]["model"], d["alerts"][0]["tokens"]),
                         ("unpriced-model", "claude-haiku-x", 400))
        self.assertTrue(d["unverified"])
        self.assertEqual(d["coverage"]["oldest_record_at"], "2026-02-28T12:00:00Z")
        self.assertEqual(d["coverage"]["newest_record_at"], "2026-03-03T00:00:00Z")

    def test_invariants_every_dimension_sums_to_the_total(self):
        d = self.data
        for dim in ("by_model", "by_day", "by_skill", "by_issue"):
            with self.subTest(dim):
                self.assertEqual(total_priced(d[dim]), Decimal("0.078"))
                for f in ("input", "output", "cache_write", "cache_read"):
                    self.assertEqual(sum(b[f] for b in d[dim].values()), d["totals"][f])

    def test_usd_is_null_only_when_an_unpriced_message_is_inside(self):
        d = self.data
        self.assertEqual([k for k, b in d["by_model"].items() if b["usd"] is None], ["claude-haiku-x"])
        self.assertEqual([k for k, b in d["by_day"].items() if b["usd"] is None], ["2026-03-02"])
        self.assertEqual([k for k, b in d["by_skill"].items() if b["usd"] is None], ["demo-skill"])
        self.assertEqual([k for k, b in d["by_issue"].items() if b["usd"] is None], ["(none)"])

    def test_oracle_readme_matches_helper(self):
        text = (FIX / "README.md").read_text(encoding="utf-8")
        for needle in ("12500", "2400", "0.078", "0.067", "0.011", "0.034", "0.044"):
            self.assertIn(needle, text)

    def test_fully_priced_gives_a_total(self):
        prices = {**PRICES, "claude-haiku-x": {"input": 1, "output": 1, "cache_write": 1, "cache_read": 1}}
        with tempfile.TemporaryDirectory() as d:
            pf = write(Path(d) / "p.json", json.dumps({"version": 1, "currency": "USD", "unit": "per_million_tokens",
                                                        "as_of": "2026-03-01", "source": "fixture", "models": prices}))
            code, data, _ = report(build_root(Path(d)), ["--pricing-file", str(pf), "--strict"], pricing=False)
        self.assertEqual(code, 0)
        self.assertEqual(data["alerts"], [])
        self.assertEqual(data["totals"]["usd"], 0.0784)


class DedupeTests(unittest.TestCase):
    def test_streaming_duplicate_keeps_the_max(self):
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = report(build_root(Path(d), agent=False))
        self.assertEqual(data["by_model"]["claude-sonnet-x"]["output"], 1500)  # m3 1000 + m4 500, not 400 + 1000 + 500

    def test_copy_of_a_file_elsewhere_does_not_double_count(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            _, base, _ = report(root)
            write(root / "proj-c" / "copy.jsonl", (FIX / "main.jsonl").read_text(encoding="utf-8"))
            _, data, _ = report(root)
        self.assertEqual(data["totals"], base["totals"])
        self.assertEqual(data["messages"], base["messages"])
        self.assertEqual(data["by_skill"], base["by_skill"])

    def test_attribution_comes_from_the_earliest_record_of_an_id(self):
        lines = (FIX / "main.jsonl").read_text(encoding="utf-8").splitlines()
        later = []
        for ln in lines:
            if '"id": "m1"' in ln:
                rec = json.loads(ln)
                rec["timestamp"] = "2026-03-01T10:00:11Z"
                rec["gitBranch"] = "feat/99-other"
                ln = json.dumps(rec)
            later.append(ln)
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            write(root / "proj-a" / "zz-later.jsonl", "\n".join(later) + "\n")
            _, data, _ = report(root)
        self.assertNotIn("#99", data["by_issue"])
        self.assertEqual(data["by_issue"]["#12"]["usd_priced"], 0.067)


class WindowTests(unittest.TestCase):
    def test_until_is_exclusive_and_shrinks_totals(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            _, full, _ = report(root)
            _, cut, _ = report(root, ["--until", "2026-03-03T00:00:00Z"])
        self.assertEqual(cut["messages"], full["messages"] - 1)
        self.assertEqual(cut["totals"]["usd_priced"], 0.077)
        self.assertNotIn("2026-03-03", cut["by_day"])
        self.assertEqual(cut["totals"]["input"], full["totals"]["input"] - 100)

    def test_since_is_inclusive_and_pre_since_records_are_excluded(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d), agent=False)
            base = ["report", "--repo-path", REPO, "--root", str(root), "--pricing-file", PRICING]
            _, at, _ = jrun([*base, "--since", "2026-03-01T10:00:10Z"])
            _, after, _ = jrun([*base, "--since", "2026-03-01T10:00:11Z"])
            _, early, _ = jrun([*base, "--since", "2026-02-28T00:00:00Z"])
        self.assertEqual(at["by_model"]["claude-opus-x"]["input"], 1200)
        self.assertEqual(after["by_model"]["claude-opus-x"]["input"], 200)
        self.assertEqual(early["by_model"]["claude-opus-x"]["input"], 1200 + 999999)

    def test_days_window_uses_now(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            code, data, _ = jrun(["report", "--days", "3", "--now", "2026-03-04T00:00:00Z", "--repo-path", REPO,
                                  "--root", str(root), "--pricing-file", PRICING])
        self.assertEqual(code, 0)
        self.assertEqual(data["window"], {"since": "2026-03-01T00:00:00Z", "until": "2026-03-04T00:00:00Z"})
        self.assertEqual(data["messages"], 8)

    def test_default_days_comes_from_config(self):
        with tempfile.TemporaryDirectory() as d:
            cfgd = config_dir(Path(d) / "c", {"economy.default_days": 2})
            _, data, _ = jrun(["report", "--now", "2026-03-04T00:00:00Z", "--repo-path", REPO,
                               "--root", str(build_root(Path(d))), "--pricing-file", PRICING], config_root=cfgd)
        self.assertEqual(data["window"]["since"], "2026-03-02T00:00:00Z")


class ScopeTests(unittest.TestCase):
    def test_default_excludes_other_working_directories(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            _, base, _ = report(root)
            write(root / "proj-b" / "other.jsonl", (FIX / "other.jsonl").read_text(encoding="utf-8"))
            _, data, _ = report(root)
        self.assertEqual(data["totals"], base["totals"])
        self.assertEqual(data["sessions"], 2)

    def test_all_repos_includes_them_and_emits_no_path(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = run(["report", "--since", SINCE, "--all-repos", "--root", str(build_root(Path(d), other=True)),
                                "--pricing-file", PRICING])
        data = json.loads(out)
        self.assertEqual(data["sessions"], 3)
        self.assertEqual(data["totals"]["input"], 12500 + 5000)
        self.assertEqual(data["scope"], {"all_repos": True, "repo_paths": 0})
        for bad in ("demo-repo", "elsewhere", "work"):
            self.assertNotIn(bad, out)

    def test_repo_path_is_repeatable(self):
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = report(build_root(Path(d), other=True), ["--repo-path", "/work/elsewhere"])
        self.assertEqual(data["sessions"], 3)
        self.assertEqual(data["scope"]["repo_paths"], 2)

    def test_max_bytes_skips_with_note(self):
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = report(build_root(Path(d)), ["--max-bytes", "10"])
        self.assertEqual(data["sessions"], 0)
        self.assertTrue(any("over the 10-byte cap" in n for n in data["notes"]))

    def test_max_files_caps_with_note(self):
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = report(build_root(Path(d)), ["--max-files", "1"])
        self.assertTrue(any("omitted (cap 1)" in n for n in data["notes"]))


class AttributionTests(unittest.TestCase):
    T = ["2026-03-01T10:00:%02dZ" % i for i in range(60)]

    def test_command_signal_applies_to_later_messages(self):
        got = labels([asst(self.T[1], "a"), usr(self.T[2], cmd("foo")), asst(self.T[3], "b")])
        self.assertEqual(tokens_by(got), {"(none)": 1000, "foo": 1000})

    def test_skill_tool_signal_applies_after_its_own_message(self):
        got = labels([asst(self.T[1], "a", blocks=skill_use("bar")), asst(self.T[2], "b")])
        self.assertEqual(tokens_by(got), {"(none)": 1000, "bar": 1000})

    def test_read_of_a_skill_file_is_a_signal_posix_and_windows(self):
        for path in (".claude/skills/dev-flow/SKILL.md", "C:\\x\\.claude\\skills\\dev-flow\\SKILL.md"):
            with self.subTest(path):
                got = labels([asst(self.T[1], "a", blocks=read_use(path)), asst(self.T[2], "b")])
                self.assertEqual(tokens_by(got), {"(none)": 1000, "dev-flow": 1000})

    def test_non_matching_read_gives_no_label(self):
        for path in ("/srv/notes/SKILL.md", ".claude/skills/dev-flow/other.md", ".claude/context/x/SKILL.md"):
            with self.subTest(path):
                got = labels([asst(self.T[1], "a", blocks=read_use(path)), asst(self.T[2], "b")])
                self.assertEqual(tokens_by(got), {"(none)": 2000})

    def test_harness_built_ins_never_start_a_label(self):
        recs = [usr(self.T[1], cmd("foo")), asst(self.T[2], "a")]
        for builtin in sorted(validate.HARNESS_COMMANDS):
            recs += [usr(self.T[3], cmd(builtin)), asst(self.T[4], "b" + builtin)]
        got = labels(recs)
        self.assertEqual(list(got), ["foo"])
        self.assertEqual(got["foo"]["input"], 1000 * (1 + len(validate.HARNESS_COMMANDS)))

    def test_most_recent_signal_wins(self):
        got = labels([usr(self.T[1], cmd("one")), usr(self.T[2], cmd("two")), asst(self.T[3], "a")])
        self.assertEqual(list(got), ["two"])

    def test_malformed_label_becomes_other(self):
        got = labels([usr(self.T[1], cmd("bad;label")), asst(self.T[2], "a"),
                      asst(self.T[3], "b", blocks=skill_use("x" * 65))])
        self.assertEqual(list(got), ["(other)"])

    def test_protected_branches_carry_no_issue(self):
        for branch in ("main", "master", "develop"):
            got = labels([asst(self.T[1], "a", branch=branch)], field="by_issue")
            self.assertEqual(list(got), ["(none)"], branch)
        self.assertEqual(list(labels([asst(self.T[1], "a", branch="feat/7-x")], field="by_issue")), ["#7"])
        self.assertEqual(list(labels([asst(self.T[1], "a", branch="not-a-match")], field="by_issue")), ["(none)"])

    def test_custom_branch_template_is_honoured(self):
        patch = {"git.branch_template": "issue-{issue}/{type}"}
        got = labels([asst(self.T[1], "a", branch="issue-7/feat"), asst(self.T[2], "b", branch="feat/8-x")],
                     cfg_patch=patch, field="by_issue")
        self.assertEqual(sorted(got), ["#7", "(none)"])

    def test_branch_regex_shapes(self):
        rx = et.branch_regex("{type}/{issue}-{slug}")
        self.assertEqual(rx.fullmatch("feat/12-demo").group("issue"), "12")
        self.assertIsNone(rx.fullmatch("feat/0-demo"))
        self.assertIsNone(et.branch_regex("{type}/x"))

    def test_subagent_inherits_parent_skill_and_issue_by_timestamp(self):
        parent = [usr(self.T[1], cmd("alpha"), "feat/5-x"), asst(self.T[2], "p1", branch="feat/5-x"),
                  usr(self.T[10], cmd("beta"), "feat/6-y"), asst(self.T[11], "p2", branch="feat/6-y")]
        early = [asst(self.T[5], "c1", U(10), side=True)]
        late = [asst(self.T[20], "c2", U(100), side=True)]
        skills = labels(parent, subagent_recs=[early, late])
        issues = labels(parent, subagent_recs=[early, late], field="by_issue")
        self.assertEqual((skills["alpha"]["input"], skills["beta"]["input"]), (1000 + 10, 1000 + 100))
        self.assertEqual((issues["#5"]["input"], issues["#6"]["input"]), (1000 + 10, 1000 + 100))

    def test_orphan_subagent_is_none(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "t"
            write(root / "p" / "ghost" / "subagents" / "a.jsonl", jsonl([asst(self.T[5], "c1", U(10), side=True)]))
            code, data, _ = jrun(["report", "--since", SINCE, "--repo-path", REPO, "--root", str(root),
                                  "--pricing-file", PRICING])
        self.assertEqual(code, 0)
        self.assertEqual(list(data["by_skill"]), ["(none)"])
        self.assertEqual(list(data["by_issue"]), ["(none)"])

    def test_issue_drill_down(self):
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = report(build_root(Path(d)), ["--issue", "12"])
        self.assertEqual(list(data["by_issue"]), ["#12"])
        self.assertEqual(data["totals"]["usd_priced"], 0.067)
        self.assertEqual(data["messages"], 4)


class ParityTests(unittest.TestCase):
    def spend(self, root, config_root=BASE_CFG, extra=()):
        return jrun(["spend", "--since", SINCE, "--repo-path", REPO, "--root", str(root), *extra], config_root=config_root) \
            if False else None

    def run_spend(self, root, extra, config_root=BASE_CFG):
        out, err = io.StringIO(), io.StringIO()
        full = ["--config-root", str(config_root), "spend", "--since", SINCE, "--repo-path", REPO,
                "--root", str(root), *extra]
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ct.main(full)
        self.assertEqual(code, 0, err.getvalue())
        return json.loads(out.getvalue())

    def assert_same(self, spend, rep):
        keep = ("input", "output", "cache_write", "cache_read", "usd")
        self.assertEqual({k: {f: v.get(f) for f in keep} for k, v in spend["by_model"].items()},
                         {k: {f: v.get(f) for f in keep} for k, v in rep["by_model"].items()})
        self.assertEqual(spend["unpriced"], rep["unpriced"])
        self.assertEqual(spend["sessions"], rep["sessions"])
        self.assertEqual(spend["usd"], rep["totals"]["usd"])
        self.assertEqual(Decimal(str(sum(m["usd"] or 0 for m in spend["by_model"].values()))),
                         Decimal(str(rep["totals"]["usd_priced"])))

    def test_report_reproduces_spend_with_a_flat_rates_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            rates = write(Path(d) / "rates.json", json.dumps(PRICES))
            spend = self.run_spend(root, ["--rates-file", str(rates)])
            _, rep, _ = report(root)
        self.assert_same(spend, rep)

    def test_report_reproduces_spend_when_the_config_table_is_set(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            cfgd = config_dir(Path(d) / "c", {"budget.rates_usd_per_mtok": PRICES})
            spend = self.run_spend(root, [], config_root=cfgd)
            code, rep, _ = jrun(["report", "--since", SINCE, "--repo-path", REPO, "--root", str(root)], config_root=cfgd)
        self.assertEqual(code, 0)
        self.assertEqual(rep["pricing"]["source_file"], "config")
        self.assert_same(spend, rep)

    def test_config_table_overrides_the_pricing_file(self):
        cheap = {k: {f: 1 for f in et.RATE_FIELDS} for k in PRICES}
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            cfgd = config_dir(Path(d) / "c", {"budget.rates_usd_per_mtok": cheap})
            _, rep, _ = jrun(["report", "--since", SINCE, "--repo-path", REPO, "--root", str(root),
                              "--pricing-file", PRICING], config_root=cfgd)
        self.assertNotEqual(rep["by_model"]["claude-opus-x"]["usd"], 0.034)
        self.assertEqual(rep["by_model"]["claude-opus-x"]["usd"], 0.0039)

    def test_default_pricing_file_is_used_when_the_table_is_empty(self):
        with tempfile.TemporaryDirectory() as d:
            cfgd = config_dir(Path(d) / "c")
            shutil.copy(PRICING, write(cfgd / ".claude" / "context" / "pricing.json", "{}"))
            shutil.copy(PRICING, cfgd / ".claude" / "context" / "pricing.json")
            _, rep, _ = jrun(["report", "--since", SINCE, "--repo-path", REPO, "--root", str(build_root(Path(d)))],
                             config_root=cfgd)
        self.assertEqual(rep["pricing"]["source_file"], "default")
        self.assertEqual(rep["by_model"]["claude-opus-x"]["usd"], 0.034)


class PrivacyTests(unittest.TestCase):
    def test_no_canary_path_or_home_in_json_or_md(self):
        home = str(Path.home())
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d), other=True)
            for fmt in ("json", "md"):
                code, out, err = run(["report", "--since", SINCE, "--repo-path", REPO, "--root", str(root),
                                      "--pricing-file", PRICING, "--format", fmt])
                self.assertEqual(code, 0, err)
                for bad in (*CANARIES, home, home.replace("\\", "/"), "Users"):
                    self.assertNotIn(bad, out, f"{fmt}: {bad}")
                self.assertNotIn(d, out)

    def test_notes_are_redacted(self):
        self.assertEqual(rt.redact("x"), "x")
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = report(build_root(Path(d)), ["--max-bytes", "10"])
        for n in data["notes"]:
            self.assertEqual(rt.redact(n), n)


class InstrumentValidationTests(unittest.TestCase):
    def check_unmeasured(self, data):
        self.assertIsNone(data["totals"]["usd"])
        self.assertIsNone(data["totals"]["usd_priced"])
        self.assertEqual(data["sessions"], 0)
        self.assertTrue(any("cannot be measured" in n for n in data["notes"]))
        self.assertIn("oldest_record_at", data["coverage"])

    def test_absent_root(self):
        code, data, _ = jrun(["report", "--since", SINCE, "--repo-path", REPO, "--root", str(FIX / "nope"),
                              "--pricing-file", PRICING])
        self.assertEqual(code, 0)
        self.check_unmeasured(data)
        self.assertTrue(any("not found" in n for n in data["notes"]))

    def test_no_matching_session(self):
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = report(build_root(Path(d), main=False, agent=False, other=True))
        self.check_unmeasured(data)

    def test_oldest_scanned_record_after_window_start_is_noted(self):
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = jrun(["report", "--since", "2026-01-01T00:00:00Z", "--repo-path", REPO,
                               "--root", str(build_root(Path(d))), "--pricing-file", PRICING])
        self.assertTrue(any("unmeasured, not zero" in n for n in data["notes"]))


class FormatTests(unittest.TestCase):
    def test_top_folds_into_other_and_preserves_sums(self):
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = report(build_root(Path(d)), ["--top", "1"])
        self.assertEqual(sorted(data["by_skill"]), ["(other)", "dev-flow"])
        other = data["by_skill"]["(other)"]
        self.assertEqual((other["usd"], other["usd_priced"]), (None, 0.034))
        self.assertEqual(total_priced(data["by_skill"]), Decimal("0.078"))
        self.assertEqual(sum(b["input"] for b in data["by_skill"].values()), data["totals"]["input"])
        self.assertEqual(sorted(data["by_issue"]), ["#12", "(none)"])

    def test_md_and_json_carry_the_same_numbers(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            _, data, _ = report(root)
            code, md, _ = run(["report", "--since", SINCE, "--repo-path", REPO, "--root", str(root),
                               "--pricing-file", PRICING, "--format", "md"])
        self.assertEqual(code, 0)
        self.assertIn("estimated USD, from local transcripts, not an invoice", md)
        for dim in ("by_model", "by_day", "by_skill", "by_issue"):
            for name, b in data[dim].items():
                row = (f"| {name} | {b['input']} | {b['output']} | {b['cache_write']} | {b['cache_read']} | "
                       f"{et.fmt_usd(b['usd'])} | {et.fmt_usd(b['usd_priced'])} |")
                self.assertIn(row, md)
        t = data["totals"]
        self.assertIn(f"| {t['input']} | {t['output']} | {t['cache_write']} | {t['cache_read']} | unknown | 0.078000 |", md)
        self.assertLess(md.index("Alert: unpriced model"), md.index("## Totals"))

    def test_strict_exit_code(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            self.assertEqual(report(root, ["--strict"])[0], 6)
            self.assertEqual(report(root)[0], 0)


class PricingCheckTests(unittest.TestCase):
    NOW = "2026-03-04T00:00:00Z"

    def check(self, root, *extra, pricing=PRICING, config_root=BASE_CFG):
        argv = ["pricing-check", "--since", SINCE, "--repo-path", REPO, "--root", str(root), "--pricing-file", pricing]
        return jrun([*argv, *extra], config_root=config_root)

    def full_prices(self, d, **over):
        data = {"version": 1, "currency": "USD", "unit": "per_million_tokens", "as_of": "2026-03-01", "source": "fixture",
                "models": {**PRICES, "claude-haiku-x": {f: 1 for f in et.RATE_FIELDS}}}
        data.update(over)
        return str(write(Path(d) / "full.json", json.dumps(data)))

    def test_unpriced_models_listed_exit_6(self):
        with tempfile.TemporaryDirectory() as d:
            code, data, _ = self.check(build_root(Path(d)), "--now", self.NOW)
        self.assertEqual(code, 6)
        self.assertEqual(data["unpriced"], [{"model": "claude-haiku-x", "tokens": 400}])
        self.assertEqual((data["valid"], data["entries"], data["as_of"], data["age_days"], data["stale"]),
                         (True, 2, "2026-03-01", 3, False))

    def test_clean_run_exits_0(self):
        with tempfile.TemporaryDirectory() as d:
            code, data, _ = self.check(build_root(Path(d)), "--now", self.NOW, pricing=self.full_prices(d))
        self.assertEqual((code, data["unpriced"], data["stale"]), (0, [], False))

    def test_stale_exits_6(self):
        with tempfile.TemporaryDirectory() as d:
            root, full = build_root(Path(d)), self.full_prices(d)
            code, data, _ = self.check(root, "--now", "2026-12-01T00:00:00Z", pricing=full)
            self.assertEqual((code, data["stale"]), (6, True))
            self.assertEqual(self.check(root, "--now", "2026-03-05T00:00:00Z", "--max-age-days", "1", pricing=full)[0], 6)
            self.assertEqual(self.check(root, "--now", "2026-03-05T00:00:00Z", "--max-age-days", "30", pricing=full)[0], 0)

    def test_stale_threshold_comes_from_config(self):
        with tempfile.TemporaryDirectory() as d:
            cfgd = config_dir(Path(d) / "c", {"economy.pricing_stale_days": 2})
            code, data, _ = self.check(build_root(Path(d)), "--now", self.NOW, pricing=self.full_prices(d), config_root=cfgd)
        self.assertEqual((code, data["stale"]), (6, True))

    def test_invalid_pricing_files_exit_2(self):
        good = json.loads((FIX / "pricing.json").read_text(encoding="utf-8"))
        entry = {f: 1 for f in et.RATE_FIELDS}
        cases = {
            "duplicate key": '{"version": 1, "version": 1, "currency": "USD", "unit": "per_million_tokens", '
                             '"as_of": "2026-03-01", "source": "s", "models": {}}',
            "negative": json.dumps({**good, "models": {"m-1": {**entry, "input": -1}}}),
            "bool": json.dumps({**good, "models": {"m-1": {**entry, "input": True}}}),
            "wrong unit": json.dumps({**good, "unit": "per_token"}),
            "bad date": json.dumps({**good, "as_of": "2026-02-30"}),
            "extra key": json.dumps({**good, "extra": 1}),
            "bad model key": json.dumps({**good, "models": {"Opus": entry}}),
            "junk": "{nope",
        }
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            for label, text in cases.items():
                with self.subTest(label):
                    f = write(Path(d) / "bad.json", text)
                    self.assertEqual(self.check(root, "--now", self.NOW, pricing=str(f))[0], 2)
                    self.assertEqual(report(root, ["--pricing-file", str(f)], pricing=False)[0], 2)

    def test_missing_explicit_file_exits_2(self):
        self.assertEqual(self.check(FIX, pricing=str(FIX / "nope.json"))[0], 2)

    def test_no_default_file_lists_every_model_unpriced(self):
        with tempfile.TemporaryDirectory() as d:
            code, data, _ = jrun(["pricing-check", "--since", SINCE, "--repo-path", REPO,
                                  "--root", str(build_root(Path(d))), "--now", self.NOW])
        self.assertEqual(code, 6)
        self.assertEqual(data["entries"], 0)
        self.assertEqual(len(data["unpriced"]), 3)

    def test_shipped_pricing_file_loads(self):
        data = ct.load_pricing(ROOT / ".claude" / "context" / "pricing.json")
        self.assertIn("as_of", data)


class ContextTests(unittest.TestCase):
    NOW = "2026-03-01T10:10:00Z"

    def ctx(self, root, *extra, config_root=BASE_CFG):
        return jrun(["context", "--repo-path", REPO, "--root", str(root), "--now", self.NOW, *extra],
                    config_root=config_root)

    def one(self, tokens, **kw):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "t"
            write(root / "p" / "s1.jsonl", jsonl([asst("2026-03-01T10:05:00Z", "a", U(i=tokens - 30000, cw=10000, cr=20000),
                                                       branch="feat/12-demo", sid="abcdef123456")]))
            return self.ctx(root, **kw)

    def test_levels_at_the_thresholds(self):
        for tokens, pct, level in ((119999, 59.99, "ok"), (120000, 60.0, "propose"), (169999, 84.99, "propose"),
                                   (170000, 85.0, "urgent"), (10000 + 30000, 20.0, "ok")):
            with self.subTest(tokens):
                code, data, _ = self.one(tokens)
                self.assertEqual(code, 0)
                self.assertEqual((data["context_tokens"], data["pct"], data["level"]), (tokens, pct, level))
                self.assertEqual(data["window_tokens"], 200000)

    def test_session_issue_model_and_time(self):
        _, data, _ = self.one(120000)
        self.assertEqual((data["session"], data["issue"], data["last_turn_at"]), ("abcdef12", 12, "2026-03-01T10:05:00Z"))
        self.assertEqual(data["model"], "claude-sonnet-x")
        self.assertIn("parallel", data["note"])

    def test_window_and_thresholds_come_from_config(self):
        with tempfile.TemporaryDirectory() as d:
            cfgd = config_dir(Path(d) / "c", {"hygiene.window_tokens": 100000, "hygiene.propose_pct": 20,
                                              "hygiene.urgent_pct": 30})
            root = Path(d) / "t"
            write(root / "p" / "s1.jsonl", jsonl([asst("2026-03-01T10:05:00Z", "a", U(i=25000))]))
            _, data, _ = self.ctx(root, config_root=cfgd)
        self.assertEqual((data["window_tokens"], data["pct"], data["level"]), (100000, 25.0, "propose"))

    def test_sidechain_messages_are_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "t"
            write(root / "p" / "s1.jsonl", jsonl([asst("2026-03-01T10:05:00Z", "a", U(i=1000)),
                                                  asst("2026-03-01T10:06:00Z", "b", U(i=190000), side=True)]))
            _, data, _ = self.ctx(root)
        self.assertEqual((data["context_tokens"], data["level"]), (1000, "ok"))

    def test_older_than_the_cap_is_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "t"
            write(root / "p" / "s1.jsonl", jsonl([asst("2026-03-01T10:05:00Z", "a", U(i=190000))]))
            _, data, _ = self.ctx(root, "--max-age-minutes", "2")
            self.assertEqual(data["level"], "unknown")
            self.assertIn("minutes old", data["note"])
            _, data, _ = self.ctx(root, "--max-age-minutes", "10")
            self.assertEqual(data["level"], "urgent")

    def test_no_file_or_root_is_unknown(self):
        with tempfile.TemporaryDirectory() as d:
            for root in (Path(d) / "nope", Path(d)):
                code, data, _ = self.ctx(root)
                self.assertEqual((code, data["level"], data["context_tokens"]), (0, "unknown", None))
                self.assertIn("unknown", data["note"])

    def test_session_id_selects_a_file(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "t"
            old = write(root / "p" / "old.jsonl", jsonl([asst("2026-03-01T10:05:00Z", "a", U(i=130000), sid="old-sess")]))
            new = write(root / "p" / "new.jsonl", jsonl([asst("2026-03-01T10:06:00Z", "b", U(i=1000), sid="new-sess")]))
            os.utime(old, (1_000_000_000, 1_000_000_000))
            os.utime(new, (1_100_000_000, 1_100_000_000))
            _, newest, _ = self.ctx(root)
            _, chosen, _ = self.ctx(root, "--session-id", "old-sess")
            _, missing, _ = self.ctx(root, "--session-id", "nope")
        self.assertEqual(newest["context_tokens"], 1000)
        self.assertEqual((chosen["context_tokens"], chosen["level"]), (130000, "propose"))
        self.assertNotIn("parallel", chosen["note"])
        self.assertEqual(missing["context_tokens"], 1000)
        self.assertIn("not found", missing["note"])

    def test_session_id_comes_from_the_environment(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "t"
            old = write(root / "p" / "old.jsonl", jsonl([asst("2026-03-01T10:05:00Z", "a", U(i=130000), sid="old-sess")]))
            new = write(root / "p" / "new.jsonl", jsonl([asst("2026-03-01T10:06:00Z", "b", U(i=1000), sid="new-sess")]))
            os.utime(old, (1_000_000_000, 1_000_000_000))
            os.utime(new, (1_100_000_000, 1_100_000_000))
            with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "old-sess"}):
                _, data, _ = self.ctx(root)
        self.assertEqual(data["context_tokens"], 130000)

    def test_other_working_directory_is_not_matched(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d) / "t"
            write(root / "p" / "s1.jsonl", jsonl([{**asst("2026-03-01T10:05:00Z", "a", U(i=1000)), "cwd": "/work/elsewhere"}]))
            _, data, _ = self.ctx(root)
        self.assertEqual(data["level"], "unknown")


class BadInputTests(unittest.TestCase):
    def test_bad_inputs_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d))
            base = ["report", "--repo-path", REPO, "--root", str(root), "--pricing-file", PRICING]
            cases = [["--days", "0"], ["--days", "-1"], ["--days", "x"], ["--days", "99999"],
                     ["--days", "2", "--since", SINCE], ["--since", "yesterday"], ["--since", SINCE, "--until", "nope"],
                     ["--since", SINCE, "--until", SINCE], ["--issue", "abc"], ["--issue", "0"], ["--issue", "1.5"],
                     ["--top", "0"], ["--now", "soon", "--days", "1"], ["--format", "xml"]]
            for extra in cases:
                with self.subTest(extra):
                    code, out, err = run([*base, *extra])
                    self.assertEqual(code, 2)
                    self.assertEqual(out, "")
            self.assertEqual(run(["context", "--max-age-minutes", "0", "--root", str(root)])[0], 2)
            self.assertEqual(run(["pricing-check", "--days", "0", "--root", str(root), "--pricing-file", PRICING])[0], 2)

    def test_unreadable_config_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            write(Path(d) / "kingdom.config.json", "{nope")
            self.assertEqual(run(["context"], config_root=d)[0], 2)


class SharedHelperTests(unittest.TestCase):
    def test_guarded_import_reuses_shared_helpers(self):
        self.assertIsNone(et._IMPORT_ERROR)
        for name in ("emit", "fail", "parse_iso", "read_text", "redact", "resolve_root", "under"):
            self.assertIs(getattr(et, name), getattr(rt, name), name)
        for name in ("match_rate", "tok", "is_number", "load_pricing", "USAGE_FIELDS", "RATE_FIELDS"):
            self.assertIs(getattr(et, name), getattr(ct, name), name)

    def test_import_failure_is_reported_not_raised(self):
        with mock.patch.object(et, "_IMPORT_ERROR", ImportError("boom")):
            code, _, err = run(["context"])
        self.assertEqual(code, 2)
        self.assertIn("retro_tools", err)

    def test_registered_subcommands(self):
        subs = set()
        for action in et.build_parser()._subparsers._group_actions:
            subs.update(action.choices)
        self.assertEqual(subs, {"report", "pricing-check", "context"})
        src = (HERE / "economy_tools.py").read_text(encoding="utf-8")
        self.assertEqual(set(validate.ADD_PARSER.findall(src)), subs)

    def test_exit_code_constants(self):
        self.assertEqual((et.EXIT_OK, et.EXIT_BAD, et.EXIT_ALERT), (0, 2, 6))

    def test_helper_has_no_write_path(self):
        src = (HERE / "economy_tools.py").read_text(encoding="utf-8")
        for needle in ("write_text", "open(", ".write(", "atomic_write", "unlink", "mkdir", "os.remove"):
            if needle == ".write(":
                self.assertEqual(src.count(".write("), src.count("sys.stdout.write("))
            elif needle == "open(":
                self.assertNotRegex(src, r"(?<![\w.])open\(")
            else:
                self.assertNotIn(needle, src)

    def test_scripts_and_fixtures_are_lf(self):
        for name in ("economy_tools.py", "test_economy_tools.py", "onboard_tools.py"):
            self.assertNotIn(b"\r", (HERE / name).read_bytes(), name)
        for f in sorted(FIX.iterdir()):
            raw = f.read_bytes()
            with self.subTest(f.name):
                self.assertNotIn(b"\r", raw)
                text = raw.decode("ascii")
                self.assertEqual(rt.redact(text), text, "fixture holds a secret-shaped string")


# --- static contract (needs the instruction-file slice) --------------------------------------------------

SKILL = ROOT / ".claude" / "skills" / "economy" / "SKILL.md"
CTX = ROOT / ".claude" / "context" / "economy"
CMDS = ROOT / ".claude" / "commands"
NEW_COMMANDS = ("economy-report", "auto-cleanup")


def doc_files():
    claude = ROOT / ".claude"
    return [*sorted((claude / "commands").glob("*.md")), *sorted((claude / "skills").glob("*/SKILL.md")),
            *sorted((claude / "agents").glob("*.md")), *sorted((claude / "context").rglob("*.md"))]


class ModelIdSanitiseTests(unittest.TestCase):
    """Printed model ids are restricted to a safe alphabet; pricing still matches on the raw id."""
    BAD = "claude-sonnet-x`"+chr(10)+"| evil |"
    BAD_UNPRICED = "bad`id"+chr(10)+"|x"

    def root(self, d, recs):
        root = Path(d) / "t"
        write(root / "p" / "s1.jsonl", jsonl(recs))
        return root

    def test_safe_model_unit(self):
        self.assertEqual(et.safe_model("claude-sonnet-4.5:beta/x_1"), "claude-sonnet-4.5:beta/x_1")
        for bad in ("a`b", "a"+chr(10)+"b", "a|b", "", "x" * 81, "sp ace"):
            self.assertEqual(et.safe_model(bad), "<invalid-model-id>", repr(bad))
        self.assertEqual(et.safe_model("x" * 80), "x" * 80)

    def test_report_json_and_md_never_print_the_raw_id_and_still_count_tokens(self):
        recs = [asst("2026-03-01T10:00:00Z", "m1", U(1000), model=self.BAD),
                asst("2026-03-01T10:01:00Z", "m2", U(500), model=self.BAD_UNPRICED)]
        with tempfile.TemporaryDirectory() as d:
            root = self.root(d, recs)
            code, data, _ = report(root)
            _, md, _ = run(["report", "--since", SINCE, "--repo-path", REPO, "--root", str(root),
                            "--pricing-file", PRICING, "--format", "md"])
        self.assertEqual(code, 0)
        self.assertEqual(list(data["by_model"]), ["<invalid-model-id>"])
        self.assertEqual(data["by_model"]["<invalid-model-id>"]["input"], 1500)
        self.assertEqual(data["totals"]["input"], 1500)
        self.assertEqual(data["unpriced"], ["<invalid-model-id>"])
        self.assertEqual(data["alerts"][0]["model"], "<invalid-model-id>")
        blob = json.dumps(data) + md
        for raw in ("evil", "bad`id", "claude-sonnet-x`"):
            self.assertNotIn(raw, blob)
        self.assertNotIn("`<invalid", md.replace("`<invalid-model-id>`", ""))

    def test_priced_by_raw_id_even_though_printed_as_invalid(self):
        recs = [asst("2026-03-01T10:00:00Z", "m1", U(1000), model=self.BAD)]
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = report(self.root(d, recs))
        self.assertEqual(data["unpriced"], [])
        self.assertEqual(data["by_model"]["<invalid-model-id>"]["usd"], 0.002)

    def test_pricing_check_lists_the_label(self):
        recs = [asst("2026-03-01T10:00:00Z", "m1", U(700), model=self.BAD_UNPRICED)]
        with tempfile.TemporaryDirectory() as d:
            root = self.root(d, recs)
            code, data, _ = jrun(["pricing-check", "--since", SINCE, "--repo-path", REPO, "--root", str(root),
                                  "--pricing-file", PRICING, "--now", "2026-03-04T00:00:00Z"])
        self.assertEqual(code, 6)
        self.assertEqual(data["unpriced"], [{"model": "<invalid-model-id>", "tokens": 700}])


class StaticContractTests(unittest.TestCase):
    """Every test here is marked sliceA: it reads files that only exist once the instruction-file slice is merged."""

    def need(self, path: Path) -> str:
        self.assertTrue(path.is_file(), f"missing {path.relative_to(ROOT).as_posix()}")
        return path.read_text(encoding="utf-8")

    def test_sliceA_cited_subcommands_and_flags_are_registered(self):
        choices = et.build_parser()._subparsers._group_actions[0].choices
        cite = re.compile(r"economy_tools\.py\s+([a-z][a-z-]*)([^`]*)")
        seen = 0
        for f in doc_files():
            for span in validate.SPAN.findall(f.read_text(encoding="utf-8")):
                for sub, rest in cite.findall(span):
                    seen += 1
                    self.assertIn(sub, choices, f"{f.name}: {span}")
                    flags = set(choices[sub]._option_string_actions)
                    for flag in re.findall(r"(?<![\w-])(--[a-z][a-z-]*)", rest):
                        self.assertIn(flag, flags | {"--config-root"}, f"{f.name}: {flag} not a flag of {sub}")
        self.assertGreater(seen, 3)

    def test_sliceA_skill_phase_headings_in_order(self):
        heads = re.findall(r"(?m)^## (.+?)\s*$", self.need(SKILL))
        picked = [h for h in heads if h in ("Report", "Pricing", "Context pressure")]
        self.assertEqual(picked, ["Report", "Pricing", "Context pressure"])

    def test_sliceA_every_context_file_is_referenced_by_the_skill(self):
        text = self.need(SKILL)
        files = sorted(CTX.glob("*.md"))
        self.assertEqual({f.name for f in files}, {"attribution.md", "cleanup.md", "pricing.md", "report-format.md"})
        for f in files:
            self.assertIn(f"`.claude/context/economy/{f.name}`", text, f.name)

    def test_sliceA_skill_is_within_the_size_limit(self):
        self.assertLessEqual(SKILL.stat().st_size, CFG["limits"]["skill_max_kb"] * 1024)

    def test_sliceA_commands_have_no_write_or_shell_tools(self):
        for name in NEW_COMMANDS:
            fm = validate.frontmatter(CMDS / f"{name}.md")
            self.assertIsNotNone(fm, name)
            tools = {t.strip() for t in fm["allowed-tools"].split(",")}
            self.assertEqual(tools & {"Bash", "Write", "Edit"}, set(), name)
        self.assertEqual(validate.frontmatter(CMDS / "economy-report.md")["argument-hint"].strip('"'),
                         "[--days <n> | --since <iso>] [--until <iso>] [--issue <n>] [--all-repos]")
        self.assertEqual(validate.frontmatter(CMDS / "auto-cleanup.md")["argument-hint"].strip('"'), "[--force]")

    def test_sliceA_no_backticked_harness_commands(self):
        files = [CMDS / f"{n}.md" for n in NEW_COMMANDS] + [SKILL, *sorted(CTX.glob("*.md"))]
        for f in files:
            text = self.need(f)
            self.assertNotRegex(text, r"`/(?:compact|loop)\b", f.name)

    def test_sliceA_report_format_schema_table_matches_the_helper(self):
        text = self.need(CTX / "report-format.md")
        sect = text.split("## Output: `economy-report/v1`", 1)[1].split("\n## ", 1)[0]
        keys = re.findall(r"(?m)^\| `([a-z_]+)` \|", sect)
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = report(build_root(Path(d)))
        self.assertEqual(sorted(keys), sorted(data))
        self.assertEqual(list(data["pricing"]), ["as_of", "stale", "source", "source_file"])

    def test_sliceA_exit_code_table_matches_the_constants(self):
        text = self.need(CTX / "report-format.md")
        sect = text.split("## Exit codes", 1)[1]
        rows = re.findall(r"(?m)^\| ([0-9, ]+) \|", sect)
        self.assertEqual(rows, [str(et.EXIT_OK), str(et.EXIT_BAD), str(et.EXIT_ALERT), "1, 3, 4, 5, 7"])

    def test_sliceA_config_keys_cited_exist(self):
        files = [SKILL, *sorted(CTX.glob("*.md")), *(CMDS / f"{n}.md" for n in NEW_COMMANDS)]
        cited = set()
        for f in files:
            cited.update(re.findall(r"`((?:economy|hygiene)\.[a-z_]+)`", self.need(f)))
        self.assertTrue(cited)
        for key in cited:
            self.assertIsNot(et.config_resolver.get(CFG, key, KeyError), KeyError, key)

    def test_sliceA_economy_commands_exist_and_are_not_planned(self):
        for name in NEW_COMMANDS:
            self.assertTrue((CMDS / f"{name}.md").is_file(), name)
            self.assertNotIn(name, CFG["planned"]["commands"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
