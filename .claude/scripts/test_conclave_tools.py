#!/usr/bin/env python3
"""Tests for conclave_tools.py and the Conclave static contract (stdlib unittest).

Run: python .claude/scripts/test_conclave_tools.py

StaticContractTests read instruction files owned by the instruction-file slice (skill, agents, commands,
context docs, edits to inspect/roll-up/CLAUDE.md/PLAN/FEATURES). Their names carry the marker `sliceA`; they
need that slice merged and only pass on the merged tree. Every other class is self-contained.
"""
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
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIX = HERE / "fixtures" / "conclave"
sys.path.insert(0, str(HERE))
import conclave_tools as ct  # noqa: E402
import retro_tools as rt  # noqa: E402
import validate  # noqa: E402

CFG = ct.config_resolver.load(ROOT, local=False)
NOW = "2026-03-02T10:00:00Z"
SINCE = "2026-03-02T09:30:00Z"
REPO = "/work/demo-repo"

# Fabricated secret-shaped strings are assembled at runtime, never written as literals.
FAKE_TOKEN = "gh" + "p_" + "A" * 36
FAKE_EMAIL = "octocat" + "@" + "example" + ".invalid"
FAKE_HOME = "C:\\Users\\" + "octocat" + "\\notes.txt"
LEGACY_WORD = "ake" + "larre"


def run(argv, stdin_text=None, config_root=None):
    """Run conclave_tools.main in-process; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    real_in = sys.stdin
    if stdin_text is not None:
        sys.stdin = io.TextIOWrapper(io.BytesIO(stdin_text.encode("utf-8")), encoding="utf-8")
    full = (["--config-root", str(config_root)] if config_root else []) + list(argv)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ct.main(full)
    except SystemExit as e:  # argparse rejects a malformed command line with exit 2
        code = e.code
    finally:
        sys.stdin = real_in
    return code, out.getvalue(), err.getvalue()


def jrun(argv, **kw):
    code, out, err = run(argv, **kw)
    return code, (json.loads(out) if out.strip().startswith(("{", "[")) else None), err


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def config_dir(tmp: Path, patch=None, drop=None) -> Path:
    cfg = copy.deepcopy(CFG)
    for dotted, value in (patch or {}).items():
        cur = cfg
        *parents, leaf = dotted.split(".")
        for p in parents:
            cur = cur[p]
        cur[leaf] = value
    write(tmp / "kingdom.config.json", json.dumps(cfg, indent=2))
    return tmp


GOOD = (FIX / "plan_good.md").read_text(encoding="utf-8")


def lint(text, max_tasks=None):
    return ct.lint_plan(text, CFG, max_tasks)


def mutate(old, new, text=GOOD):
    assert old in text, f"mutation anchor not found: {old!r}"
    return text.replace(old, new, 1)


# --- scope -----------------------------------------------------------------------------------------------

class ScopeTests(unittest.TestCase):
    def scope(self, value):
        return jrun(["scope", "--value", value, "--now", NOW])

    def test_units(self):
        for value, days in (("1d", 1), ("2w", 14), ("3m", 90), ("10d", 10)):
            code, data, _ = self.scope(value)
            self.assertEqual(code, 0, value)
            self.assertEqual(data["days"], days)
            self.assertEqual(data["value"], value)

    def test_exact_dates_from_now(self):
        _, data, _ = self.scope("2w")
        self.assertEqual((data["start"], data["end"]), ("2026-03-02", "2026-03-16"))

    def test_rejected_values(self):
        for bad in ("0d", "-1d", "1y", "w", "1.5d", "01d", "91d", "", "d1", "1 d"):
            code, _, err = run(["scope", "--value", bad, "--now", NOW])
            self.assertEqual(code, 2, f"{bad!r} should be exit 2")
            self.assertTrue(err)

    def test_default_scope_when_absent(self):
        code, data, _ = jrun(["scope", "--now", NOW])
        self.assertEqual(code, 0)
        self.assertEqual(data["value"], CFG["conclave"]["default_scope"])
        self.assertEqual(data["days"], 7)

    def test_cap_comes_from_config(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d), {"conclave.max_scope_days": 10})
            self.assertEqual(run(["scope", "--value", "10d", "--now", NOW], config_root=root)[0], 0)
            self.assertEqual(run(["scope", "--value", "11d", "--now", NOW], config_root=root)[0], 2)

    def test_bad_now(self):
        self.assertEqual(run(["scope", "--value", "1d", "--now", "yesterday"])[0], 2)


# --- parse-args ------------------------------------------------------------------------------------------

class ParseArgsTests(unittest.TestCase):
    def parse(self, text, **kw):
        return jrun(["parse-args", "--text", text], **kw)

    def test_flag_forms(self):
        for text in ("--plan-scope 2w ship parser", "--plan-scope=2w ship parser"):
            code, data, _ = self.parse(text)
            self.assertEqual(code, 0, text)
            self.assertEqual(data["scope"]["value"], "2w")
            self.assertEqual(data["interests"], [{"id": "I1", "text": "ship parser"}])

    def test_default_scope_without_flag(self):
        code, data, _ = self.parse("just one interest")
        self.assertEqual(code, 0)
        self.assertEqual(data["scope"]["value"], CFG["conclave"]["default_scope"])

    def test_non_leading_flag_is_text(self):
        code, data, _ = self.parse("ship parser --plan-scope 2w")
        self.assertEqual(code, 0)
        self.assertEqual(data["scope"]["value"], CFG["conclave"]["default_scope"])
        self.assertEqual(data["interests"][0]["text"], "ship parser --plan-scope 2w")

    def test_split_on_semicolon_and_newline_with_dedup(self):
        code, data, _ = self.parse("alpha;  beta\ngamma ;alpha;\n\n beta")
        self.assertEqual(code, 0)
        self.assertEqual([i["text"] for i in data["interests"]], ["alpha", "beta", "gamma"])
        self.assertEqual([i["id"] for i in data["interests"]], ["I1", "I2", "I3"])

    def test_bad_inputs_exit_2(self):
        for text in ("", "   ", "--plan-scope 1d", "--plan-scope", "--plan-scope=", "--plan-scope 1y x",
                     "--plan-scope 91d x", "--plan-scope --other x", "; ;"):
            self.assertEqual(self.parse(text)[0], 2, f"{text!r}")

    def test_interest_cap(self):
        nine = ";".join(f"interest {i}" for i in range(9))
        self.assertEqual(self.parse(nine)[0], 0)
        self.assertEqual(self.parse(nine + ";interest 10")[0], 2)
        self.assertEqual(self.parse(nine + ";interest 0")[0], 0, "a duplicate does not count toward the cap")

    def test_stdin(self):
        code, out, _ = run(["parse-args", "--text", "-"], stdin_text="--plan-scope 3d one\ntwo\n")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(data["scope"]["days"], 3)
        self.assertEqual(len(data["interests"]), 2)


# --- ceiling ---------------------------------------------------------------------------------------------

class CeilingTests(unittest.TestCase):
    def ceiling(self, patch=None, extra=()):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d), patch)
            return jrun(["ceiling", *extra], config_root=root)

    def test_shipped_default_is_no_allowance(self):
        code, data, _ = jrun(["ceiling"])
        self.assertEqual(code, 0)
        self.assertEqual(data["mode"], "none")
        self.assertIsNone(data["ceiling_usd"])
        self.assertIsNone(data["allowance_usd"])
        self.assertIn("conclave.max_rounds", data["note"])

    def test_hard_ceiling(self):
        code, data, _ = self.ceiling({"budget.allowance_usd": 100, "budget.ceiling_pct": 90})
        self.assertEqual((code, data["mode"], data["ceiling_usd"], data["allowance_usd"]), (0, "hard", 90.0, 100))

    def test_full_percentage(self):
        _, data, _ = self.ceiling({"budget.allowance_usd": 12.5, "budget.ceiling_pct": 100})
        self.assertEqual(data["ceiling_usd"], 12.5)

    def test_override_can_only_lower(self):
        patch = {"budget.allowance_usd": 100}
        code, data, _ = self.ceiling(patch, ["--override-usd", "40"])
        self.assertEqual((code, data["ceiling_usd"]), (0, 40.0))
        self.assertEqual(self.ceiling(patch, ["--override-usd", "90"])[0], 0, "equal to the ceiling is allowed")
        self.assertEqual(self.ceiling(patch, ["--override-usd", "90.01"])[0], 2)
        self.assertEqual(self.ceiling(patch, ["--override-usd", "0"])[0], 2)
        self.assertEqual(self.ceiling(patch, ["--override-usd", "-3"])[0], 2)

    def test_override_with_no_allowance_sets_hard(self):
        code, data, _ = self.ceiling(None, ["--override-usd", "2.5"])
        self.assertEqual((code, data["mode"], data["ceiling_usd"]), (0, "hard", 2.5))
        self.assertIsNone(data["allowance_usd"])

    def test_invalid_allowances_exit_2(self):
        for bad in (0, -5, True, "5", [], 1e999):
            code, _, _ = self.ceiling({"budget.allowance_usd": bad})
            self.assertEqual(code, 2, f"allowance {bad!r}")

    def test_invalid_percentage_exit_2(self):
        for bad in (0, -1, 101, True, "90"):
            self.assertEqual(self.ceiling({"budget.allowance_usd": 10, "budget.ceiling_pct": bad})[0], 2, repr(bad))


# --- spend -----------------------------------------------------------------------------------------------

def build_root(tmp: Path, main=True, dups=False, sub=False, other=False) -> Path:
    root = tmp / "projects"
    root.mkdir()
    if main:
        shutil.copy(FIX / "transcript_main.jsonl", root / "proj-a" / "main.jsonl") if (root / "proj-a").is_dir() \
            else (write(root / "proj-a" / "main.jsonl", (FIX / "transcript_main.jsonl").read_text(encoding="utf-8")))
    if dups:
        write(root / "proj-a" / "dups.jsonl", (FIX / "transcript_dup_ids.jsonl").read_text(encoding="utf-8"))
    if sub:
        write(root / "proj-a" / "sess-1" / "subagents" / "agent-1.jsonl",
              (FIX / "transcript_subagent.jsonl").read_text(encoding="utf-8"))
    if other:
        write(root / "proj-b" / "other.jsonl", (FIX / "transcript_other_repo.jsonl").read_text(encoding="utf-8"))
    return root


class SpendTests(unittest.TestCase):
    def spend(self, root, rates=True, extra=()):
        argv = ["spend", "--since", SINCE, "--repo-path", REPO, "--root", str(root)]
        if rates:
            argv += ["--rates-file", str(FIX / "rates.json")]
        return jrun([*argv, *extra])

    def test_sums_by_model_and_prices(self):
        with tempfile.TemporaryDirectory() as d:
            code, data, _ = self.spend(build_root(Path(d)))
        self.assertEqual(code, 0)
        self.assertEqual(data["sessions"], 1)
        opus = data["by_model"]["claude-opus-x"]
        self.assertEqual({k: opus[k] for k in ("input", "output", "cache_write", "cache_read")},
                         {"input": 100, "output": 50, "cache_write": 10, "cache_read": 1000})
        self.assertAlmostEqual(opus["usd"], 0.004625, places=9)
        self.assertEqual(data["by_model"]["claude-sonnet-x"]["input"], 200)
        self.assertAlmostEqual(data["usd"], 0.005325, places=9)
        self.assertEqual(data["unpriced"], [])
        self.assertEqual(data["since"], SINCE)

    def test_since_filter_synthetic_and_malformed_lines(self):
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = self.spend(build_root(Path(d)))
        self.assertNotIn(999, [v for m in data["by_model"].values() for v in m.values() if v])
        self.assertNotIn("<synthetic>", data["by_model"])

    def test_dedup_keeps_the_maximum_per_id(self):
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = self.spend(build_root(Path(d), main=False, dups=True))
        opus = data["by_model"]["claude-opus-x"]
        self.assertEqual((opus["input"], opus["output"]), (10, 30))

    def test_dedup_across_files_of_one_run(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d), main=False, dups=True)
            write(root / "proj-a" / "again.jsonl", (FIX / "transcript_dup_ids.jsonl").read_text(encoding="utf-8"))
            _, data, _ = self.spend(root)
        self.assertEqual(data["by_model"]["claude-opus-x"]["output"], 30)

    def test_subagent_file_counted_when_present(self):
        with tempfile.TemporaryDirectory() as d:
            _, without, _ = self.spend(build_root(Path(d)))
        with tempfile.TemporaryDirectory() as d:
            _, withsub, _ = self.spend(build_root(Path(d), sub=True))
        self.assertEqual(withsub["by_model"]["claude-sonnet-x"]["input"], without["by_model"]["claude-sonnet-x"]["input"] + 40)
        self.assertEqual(withsub["sessions"], without["sessions"] + 1)

    def test_other_repo_sessions_excluded(self):
        with tempfile.TemporaryDirectory() as d:
            _, base, _ = self.spend(build_root(Path(d)))
        with tempfile.TemporaryDirectory() as d:
            _, data, _ = self.spend(build_root(Path(d), other=True))
        self.assertEqual(data, base)

    def test_repo_path_repeatable(self):
        with tempfile.TemporaryDirectory() as d:
            root = build_root(Path(d), other=True)
            _, data, _ = self.spend(root, extra=["--repo-path", "/work/elsewhere"])
        self.assertEqual(data["sessions"], 2)
        self.assertEqual(data["by_model"]["claude-opus-x"]["input"], 100 + 5000)

    def test_unpriced_model_gives_null_usd(self):
        with tempfile.TemporaryDirectory() as d:
            rates = write(Path(d) / "r.json", json.dumps({"opus": {"input": 1, "output": 1, "cache_write": 1, "cache_read": 1}}))
            root = build_root(Path(d))
            code, data, _ = jrun(["spend", "--since", SINCE, "--repo-path", REPO, "--root", str(root),
                                  "--rates-file", str(rates)])
        self.assertEqual(code, 0)
        self.assertIsNone(data["usd"])
        self.assertEqual(data["unpriced"], ["claude-sonnet-x"])
        self.assertIsNone(data["by_model"]["claude-sonnet-x"]["usd"])
        self.assertIsNotNone(data["by_model"]["claude-opus-x"]["usd"])

    def test_empty_rates_give_null(self):
        with tempfile.TemporaryDirectory() as d:
            code, data, _ = self.spend(build_root(Path(d)), rates=False)
        self.assertEqual(code, 0)
        self.assertIsNone(data["usd"])
        self.assertEqual(data["unpriced"], ["claude-opus-x", "claude-sonnet-x"])

    def test_rate_matching_exact_beats_substring(self):
        a = {"input": 1, "output": 1, "cache_write": 1, "cache_read": 1}
        b = {"input": 2, "output": 2, "cache_write": 2, "cache_read": 2}
        self.assertIs(ct.match_rate("claude-sonnet-x", {"claude-sonnet-x": a, "sonnet": b}), a)
        self.assertIs(ct.match_rate("claude-sonnet-x", {"sonnet": b}), b)
        self.assertIs(ct.match_rate("claude-sonnet-x", {"son": a, "sonnet": b}), b, "longest substring wins")
        self.assertIsNone(ct.match_rate("claude-haiku-x", {"sonnet": b}))

    def test_output_never_holds_message_text(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = run(["spend", "--since", SINCE, "--repo-path", REPO, "--root", str(build_root(Path(d), dups=True, sub=True)),
                                "--rates-file", str(FIX / "rates.json")])
        self.assertEqual(code, 0)
        self.assertNotIn("PROSE-CANARY", out)
        self.assertNotIn("demo-repo", out)

    def test_absent_root_gives_empty_result(self):
        code, data, _ = jrun(["spend", "--since", SINCE, "--root", str(FIX / "nope")])
        self.assertEqual(code, 0)
        self.assertEqual((data["sessions"], data["by_model"], data["usd"]), (0, {}, None))
        self.assertIn("not found", data["note"])

    def test_no_matching_session_is_unmeasurable(self):
        with tempfile.TemporaryDirectory() as d:
            code, data, _ = self.spend(build_root(Path(d), main=False, other=True))
        self.assertEqual((code, data["sessions"], data["usd"]), (0, 0, None))
        self.assertIn("cannot be measured", data["note"])

    def test_bad_inputs_exit_2(self):
        self.assertEqual(run(["spend", "--since", "soon"])[0], 2)
        with tempfile.TemporaryDirectory() as d:
            bad = write(Path(d) / "r.json", json.dumps({"opus": {"input": 1}}))
            neg = write(Path(d) / "n.json", json.dumps({"opus": {"input": -1, "output": 1, "cache_write": 1, "cache_read": 1}}))
            junk = write(Path(d) / "j.json", "{nope")
            for f in (bad, neg, junk):
                self.assertEqual(run(["spend", "--since", SINCE, "--root", d, "--rates-file", str(f)])[0], 2, f.name)

    def test_oversized_file_skipped_with_note(self):
        with tempfile.TemporaryDirectory() as d:
            code, data, _ = self.spend(build_root(Path(d)), extra=["--max-bytes", "10"])
        self.assertEqual(code, 0)
        self.assertIn("over the 10-byte cap", data["note"])
        self.assertEqual(data["sessions"], 0)


# --- gate ------------------------------------------------------------------------------------------------

class GateTests(unittest.TestCase):
    def gate(self, ceiling, spent, rnd, **kw):
        argv = ["gate", "--ceiling-usd", str(ceiling), "--spent-usd", str(spent), "--round", str(rnd)]
        for key, val in kw.items():
            argv += [f"--{key.replace('_', '-')}", str(val)]
        return jrun(argv)

    def test_rounds_stop(self):
        code, data, _ = self.gate(10, 1, 4)
        self.assertEqual((code, data["decision"], data["reason"]), (5, "stop", "rounds"))
        self.assertEqual(self.gate(10, 1, 3)[0], 0)
        self.assertEqual(self.gate(10, 1, 3, max_rounds=2)[0], 5)

    def test_rounds_stop_wins_even_with_no_allowance(self):
        self.assertEqual(self.gate("none", "unknown", 4)[1]["reason"], "rounds")

    def test_unmeasurable_asks(self):
        code, data, _ = self.gate(10, "unknown", 1)
        self.assertEqual((code, data["decision"], data["reason"], data["remaining_usd"]), (6, "ask", "unmeasurable", None))

    def test_ceiling_stop_and_boundary(self):
        code, data, _ = self.gate(10, 12, 1)
        self.assertEqual((code, data["decision"], data["reason"]), (5, "stop", "ceiling"))
        self.assertEqual(self.gate(10, 10, 1)[1]["reason"], "ceiling", "spent == ceiling stops")
        self.assertEqual(self.gate(10, 9.999, 1)[0], 0)

    def test_projected_stop(self):
        code, data, _ = self.gate(10, 8, 1, batch_costs="1,2.5")
        self.assertEqual((code, data["reason"]), (5, "projected"))
        self.assertEqual(self.gate(10, 8, 1, batch_costs="1,2")[0], 0, "spent + max == ceiling continues")

    def test_batch_costs_takes_the_max(self):
        self.assertEqual(self.gate(10, 5, 1, batch_costs="0.1,5.5,0.2")[0], 5)
        self.assertEqual(self.gate(10, 5, 1, batch_costs="0.1,4.9,0.2")[0], 0)

    def test_no_allowance_continues(self):
        for spent in ("unknown", "0", "9999"):
            code, data, _ = self.gate("none", spent, 1, batch_costs="5")
            self.assertEqual((code, data["decision"], data["reason"]), (0, "continue", "no-allowance"), spent)

    def test_ok_and_remaining(self):
        code, data, _ = self.gate(10, 3.5, 2)
        self.assertEqual((code, data["decision"], data["reason"], data["remaining_usd"]), (0, "continue", "ok", 6.5))

    def test_bad_inputs_exit_2(self):
        for ceiling, spent, rnd in (("abc", 1, 1), (10, "abc", 1), (-1, 1, 1), (10, -1, 1), (10, 1, 0), ("nan", 1, 1)):
            self.assertEqual(self.gate(ceiling, spent, rnd)[0], 2, f"{ceiling} {spent} {rnd}")
        self.assertEqual(self.gate(10, 1, 1, batch_costs="x")[0], 2)
        self.assertEqual(self.gate(10, 1, 1, max_rounds=0)[0], 2)

    def test_decide_is_pure(self):
        self.assertEqual(ct.decide(5.0, 1.0, 1, 3, [1.0]), ({"decision": "continue", "reason": "ok", "remaining_usd": 4.0}, 0))


class CeilingStopScenario(unittest.TestCase):
    """Offline proof of the exit criterion: a tiny allowance stops the run and nothing spawns afterwards."""

    def simulate(self, allowance, batch_costs, max_rounds, project):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d), {"budget.allowance_usd": allowance, "budget.ceiling_pct": 90})
            _, ceil, _ = jrun(["ceiling"], config_root=root)
        spent, spawns, log = 0.0, [], []
        for rnd, cost in enumerate(batch_costs, 1):
            result, code = ct.decide(ceil["ceiling_usd"], round(spent, 6), rnd, max_rounds,
                                     [cost] if project else [])
            log.append((rnd, code, result["reason"]))
            if code != 0:
                break
            spawns.append(rnd)
            spent += cost
        return spawns, log

    def test_projected_rule_stops_before_the_overshoot(self):
        spawns, log = self.simulate(1.0, [0.4, 0.4, 0.4, 0.4], 5, True)
        self.assertEqual(spawns, [1, 2])
        self.assertEqual(log[-1], (3, 5, "projected"))
        self.assertEqual(len(log), 3, "no gate call and no spawn after the stop")

    def test_without_projection_one_batch_overshoots_then_stops(self):
        spawns, log = self.simulate(1.0, [0.4, 0.4, 0.4, 0.4], 5, False)
        self.assertEqual(spawns, [1, 2, 3])
        self.assertEqual(log[-1], (4, 5, "ceiling"))

    def test_tiny_allowance_stops_at_the_first_measured_batch(self):
        spawns, log = self.simulate(0.01, [0.5, 0.5], 3, False)
        self.assertEqual(spawns, [1])
        self.assertEqual(log[-1], (2, 5, "ceiling"))

    def test_round_cap_stops_a_generous_run(self):
        spawns, log = self.simulate(1000.0, [0.1] * 6, 3, True)
        self.assertEqual(spawns, [1, 2, 3])
        self.assertEqual(log[-1], (4, 5, "rounds"))


# --- plan lint, tasks, finalize --------------------------------------------------------------------------

class PlanLintTests(unittest.TestCase):
    def test_good_plan_passes(self):
        self.assertEqual(lint(GOOD), [])
        code, out, _ = run(["lint-plan", "--body-file", str(FIX / "plan_good.md")])
        self.assertEqual((code, out.strip()), (0, "OK: plan body conforms"))

    def test_good_plan_via_stdin(self):
        self.assertEqual(run(["lint-plan", "--body-file", "-"], stdin_text=GOOD)[0], 0)

    def test_crlf_input_is_tolerated(self):
        self.assertEqual(lint(GOOD.replace("\n", "\r\n")), [])

    MUTATIONS = [
        ("marker not first", lambda: "intro line\n" + GOOD, "FIRST line"),
        ("marker malformed", lambda: GOOD.replace("v1 scope", "v1 scop", 1), "marker line is malformed"),
        ("marker bad status", lambda: mutate("status=complete", "status=done"), "marker status"),
        ("marker bad scope", lambda: mutate("scope=1d", "scope=1y"), "marker scope invalid"),
        ("marker scope over cap", lambda: mutate("scope=1d", "scope=91d"), "marker scope invalid"),
        ("marker window out of order", lambda: mutate("2026-03-02..2026-03-03", "2026-03-04..2026-03-03"), "window dates"),
        ("marker impossible date", lambda: mutate("2026-03-02..2026-03-03", "2026-13-02..2026-13-03"), "not a real date"),
        ("section missing", lambda: mutate("## Dissent and open points\nnone\n\n", ""), "missing section '## Dissent and open points'"),
        ("section duplicated", lambda: mutate("## Children", "## Summary\nx\n\n## Children"), "appears 2 times"),
        ("section unexpected", lambda: mutate("## Children", "## Extras\nx\n\n## Children"), "unexpected section '## Extras'"),
        ("sections out of order",
         lambda: mutate("## Children\n- [ ] #12\n\n", "").replace("## Plan view", "## Children\n- [ ] #12\n\n## Plan view", 1),
         "out of order"),
        ("duplicate task id", lambda: mutate("T2 | Add", "T1 | Add"), "sequential"),
        ("task ids skip", lambda: mutate("T3 | Document", "T4 | Document"), "sequential"),
        ("task field wrong order", lambda: mutate("prio:P2 | deps:T1", "deps:T1 | prio:P2"), "expected in position"),
        ("task with a missing field", lambda: mutate(" | size:M | serves:-", " | size:M"), "needs 8 fields"),
        ("bad dep", lambda: mutate("deps:T1,T2", "deps:T1,T9"), "dep T9 does not exist"),
        ("self dep", lambda: mutate("prio:P2 | deps:T1", "prio:P2 | deps:T2"), "depends on itself"),
        ("dep cycle", lambda: mutate("prio:P1 | deps:-", "prio:P1 | deps:T3"), "cycle"),
        ("unknown interest in serves", lambda: mutate("serves:I2", "serves:I7"), "unknown interest I7"),
        ("interest uncovered", lambda: mutate("| I2 | satisfied | T3 | note:2.1 |\n", ""), "I2: must appear exactly once"),
        ("interest listed twice",
         lambda: mutate("| I2 | satisfied | T3 | note:2.1 |\n", "| I2 | satisfied | T3 | note:2.1 |\n| I2 | satisfied | T3 | note:2.1 |\n"),
         "I2: must appear exactly once"),
        ("interest unsatisfied", lambda: mutate("| I2 | satisfied | T3 |", "| I2 | unsatisfied | T3 |"), "unsatisfied"),
        ("interest invalid status", lambda: mutate("| I2 | satisfied | T3 |", "| I2 | done | T3 |"), "status 'done'"),
        ("interest tasks mismatch", lambda: mutate("| I1 | satisfied | T1 |", "| I1 | satisfied | T2 |"), "do not match the serves"),
        ("interest deferred without reason",
         lambda: mutate("| I2 | satisfied | T3 | note:2.1 |", "| I2 | deferred | - | later |"), "needs 'reason:'"),
        ("interests not numbered", lambda: mutate("- I2: Keep", "- I3: Keep"), "numbered I1..In"),
        ("bad prio", lambda: mutate("prio:P2", "prio:P9"), "prio 'P9'"),
        ("bad kind", lambda: mutate("kind:docs", "kind:ship"), "kind 'ship'"),
        ("bad size", lambda: mutate("size:M", "size:XL"), "size 'XL'"),
        ("bad issue field", lambda: mutate("issue:#12", "issue:12"), "issue must be"),
        ("duplicate adopted issue", lambda: mutate("issue:new | prio:P2", "issue:#12 | prio:P2"), "unique"),
        ("children mismatch", lambda: mutate("- [ ] #12", "- [ ] #13"), "'## Children' must list exactly"),
        ("children missing line", lambda: mutate("- [ ] #12", "_none yet_"), "'## Children' must list exactly"),
        ("uncited agree", lambda: mutate("| scribe | agree | note:3.1 |", "| scribe | agree | looks fine |"), "scribe: agree needs"),
        ("malformed citation", lambda: mutate("note:3.1", "note:three"), "scribe: agree needs"),
        ("verdict invalid", lambda: mutate("| scribe | agree |", "| scribe | maybe |"), "not agree or dissent"),
        ("verdict row missing", lambda: mutate("| scribe | agree | note:3.1 |\n", ""), "exactly one row for scribe"),
        ("dissent without a line", lambda: mutate("| scribe | agree | note:3.1 |", "| scribe | dissent | note:3.1 |"), "no matching line"),
        ("plan view drift", lambda: mutate("| new | P2 |", "| new | P0 |"), "Plan view differs"),
        ("plan view markers missing",
         lambda: mutate("<!-- kingdom-conclave:view -->\n", ""), "Plan view needs exactly one view marker pair"),
        ("run record status differs", lambda: mutate("status: complete", "status: rounds-stop"), "Run record status differs"),
        ("run record ceiling differs", lambda: mutate("ceiling-usd: 9", "ceiling-usd: none"), "Run record ceiling-usd differs"),
        ("run record malformed", lambda: mutate("rounds: 2 |", "rounds: two |"), "Run record needs"),
        ("ai note missing", lambda: mutate("[AI-assisted] authored with Claude; reviewed by the King before filing\n", ""), "AI note"),
        ("ai note without the tag", lambda: mutate("[AI-assisted] authored", "authored"), "configured tag"),
        ("secret in body", lambda: mutate("One-day plan", FAKE_TOKEN + " One-day plan"), "secret-shaped"),
        ("email in body", lambda: mutate("One-day plan", FAKE_EMAIL + " One-day plan"), "email address"),
        ("home path in body", lambda: mutate("One-day plan", FAKE_HOME + " One-day plan"), "home-directory path"),
        ("checkbox outside children", lambda: mutate("## Summary\n", "## Summary\n- [ ] T1 tidy up\n"), "checkbox line outside"),
        ("checked box outside children", lambda: mutate("## Summary\n", "## Summary\n- [x] done already\n"), "checkbox line outside"),
        ("body over the cap", lambda: mutate("## Summary\n", "## Summary\n" + "x" * 61000 + "\n"), "over the 60000 cap"),
        ("one very long line", lambda: mutate("## Summary" + chr(10), "## Summary" + chr(10) + "x" * 2500 + chr(10)), "2000-char line cap"),
        ("summary too long", lambda: mutate("## Summary\n", "## Summary\n" + "line\n" * 7), "Summary has"),
        ("no tasks block", lambda: re.sub(r"<!-- kingdom-conclave:tasks -->.*?<!-- /kingdom-conclave:tasks -->\n", "", GOOD, flags=re.S),
         "exactly one tasks block"),
    ]

    def test_each_mutation_is_caught(self):
        for name, build, needle in self.MUTATIONS:
            with self.subTest(name):
                found = lint(build())
                self.assertTrue(any(needle in v for v in found), f"expected {needle!r} in {found}")

    def test_good_plan_has_exactly_one_violation_per_targeted_mutation_class(self):
        # one rule broken -> the violation list is short, i.e. mutations do not cascade into noise
        self.assertLessEqual(len(lint(mutate("prio:P2", "prio:P9"))), 2)

    def test_too_many_tasks(self):
        self.assertTrue(any("over the cap of 2" in v for v in lint(GOOD, max_tasks=2)))
        code, out, _ = run(["lint-plan", "--body-file", "-", "--max-tasks", "2"], stdin_text=GOOD)
        self.assertEqual(code, 1)
        self.assertIn("over the cap of 2", out)
        self.assertEqual(lint(GOOD, max_tasks=3), [])

    def test_max_tasks_default_comes_from_config(self):
        many = [f"T{i} | Task number {i} | issue:new | prio:P2 | deps:- | kind:docs | size:S | serves:-" for i in range(1, 14)]
        body = re.sub(r"(<!-- kingdom-conclave:tasks -->\n).*?(<!-- /kingdom-conclave:tasks -->)",
                      lambda m: m.group(1) + "\n".join(many) + "\n" + m.group(2), GOOD, flags=re.S)
        self.assertTrue(any("over the cap of 12" in v for v in lint(body)))

    def test_cli_exit_code_and_listing(self):
        code, out, _ = run(["lint-plan", "--body-file", "-"], stdin_text=mutate("prio:P2", "prio:P9"))
        self.assertEqual(code, 1)
        self.assertIn("prio 'P9'", out)

    def test_unreadable_body_exit_2(self):
        self.assertEqual(run(["lint-plan", "--body-file", str(FIX / "missing.md")])[0], 2)

    def test_dissent_with_matching_line_passes(self):
        text = mutate("| scribe | agree | note:3.1 |", "| scribe | dissent | note:3.1 |")
        text = mutate("## Dissent and open points\nnone\n", "## Dissent and open points\n- scribe: wants the helper split | note:3.2\n", text)
        self.assertEqual(lint(text), [])

    def test_deferred_with_reason_passes(self):
        text = mutate("| I2 | satisfied | T3 | note:2.1 |", "| I2 | deferred | - | reason: needs a decision |")
        self.assertEqual(lint(text), [])

    def test_partial_with_matching_tasks_passes(self):
        self.assertEqual(lint(mutate("| I2 | satisfied | T3 |", "| I2 | partial | T3 |")), [])

    def test_checkbox_only_allowed_under_children(self):
        self.assertTrue(re.search(r"(?m)^- \[ \] #12$", GOOD))
        outside = [ln for ln in GOOD.split("## Children")[0].splitlines() + GOOD.split("## Interest check")[1].splitlines()
                   if re.match(r"\s*[-*] \[[ xX]\]", ln)]
        self.assertEqual(outside, [])

    def test_no_adopted_issue_uses_none_yet(self):
        text = mutate("issue:#12", "issue:new").replace("- [ ] #12", "_none yet_")
        text = ct.finalize_body(text)
        self.assertEqual(lint(text), [])


class TasksAndFinalizeTests(unittest.TestCase):
    def test_tasks_json_shape(self):
        code, data, _ = jrun(["tasks", "--body-file", "-"], stdin_text=GOOD)
        self.assertEqual(code, 0)
        self.assertEqual(sorted(data), ["children", "interests", "marker", "tasks"])
        self.assertEqual(data["marker"], {"scope": "1d", "window": "2026-03-02..2026-03-03", "ceiling": 9.0,
                                          "status": "complete", "at": "2026-03-02T10:00:00Z"})
        self.assertEqual(data["children"], [12])
        self.assertEqual([i["id"] for i in data["interests"]], ["I1", "I2"])
        t1, t2, t3 = data["tasks"]
        self.assertEqual(list(t1), ["id", "title", "issue", "prio", "deps", "kind", "size", "serves"])
        self.assertEqual((t1["issue"], t2["issue"]), (12, None))
        self.assertEqual((t1["deps"], t3["deps"]), ([], ["T1", "T2"]))
        self.assertEqual((t2["serves"], t3["serves"]), ([], ["I2"]))

    def test_tasks_round_trip(self):
        _, first, _ = jrun(["tasks", "--body-file", "-"], stdin_text=GOOD)
        _, second, _ = jrun(["tasks", "--body-file", "-"], stdin_text=ct.finalize_body(GOOD))
        self.assertEqual(first, second)
        self.assertEqual(set(first["children"]), {t["issue"] for t in first["tasks"] if t["issue"]})

    def test_tasks_rejects_a_failing_body(self):
        code, out, _ = run(["tasks", "--body-file", "-"], stdin_text=mutate("prio:P2", "prio:P9"))
        self.assertEqual(code, 1)
        self.assertIn("prio 'P9'", out)

    def test_finalize_is_idempotent_and_matches_the_fixture(self):
        once = ct.finalize_body(GOOD)
        self.assertEqual(once, GOOD)
        self.assertEqual(ct.finalize_body(once), once)

    def test_finalize_replaces_a_stale_view(self):
        stale = mutate("| new | P2 |", "| new | P0 |")
        self.assertTrue(lint(stale))
        self.assertEqual(ct.finalize_body(stale), GOOD)

    def test_finalize_fills_empty_markers(self):
        empty = re.sub(r"(<!-- kingdom-conclave:view -->\n).*?(<!-- /kingdom-conclave:view -->)", r"\1\2", GOOD, flags=re.S)
        self.assertNotEqual(empty, GOOD)
        self.assertEqual(ct.finalize_body(empty), GOOD)

    def test_finalize_inserts_markers_when_absent(self):
        bare = re.sub(r"<!-- kingdom-conclave:view -->.*?<!-- /kingdom-conclave:view -->\n", "", GOOD, flags=re.S)
        fixed = ct.finalize_body(bare)
        self.assertEqual(lint(fixed), [])
        self.assertEqual(ct.finalize_body(fixed), fixed)

    def test_finalize_cli_prints_the_full_body(self):
        code, out, _ = run(["finalize", "--body-file", "-"], stdin_text=mutate("| new | P2 |", "| new | P0 |"))
        self.assertEqual((code, out), (0, GOOD))

    def test_finalize_bad_bodies_exit_2(self):
        cases = {
            "no tasks block": re.sub(r"<!-- kingdom-conclave:tasks -->.*?<!-- /kingdom-conclave:tasks -->\n", "", GOOD, flags=re.S),
            "malformed task line": mutate("| size:M | serves:-", "| size:M"),
            "unterminated block": mutate("<!-- /kingdom-conclave:tasks -->\n", ""),
            "no plan view heading": mutate("## Plan view\n", "## Elsewhere\n"),
            "half view markers": mutate("<!-- /kingdom-conclave:view -->\n", ""),
        }
        for name, body in cases.items():
            with self.subTest(name):
                code, out, err = run(["finalize", "--body-file", "-"], stdin_text=body)
                self.assertEqual(code, 2)
                self.assertEqual(out, "")


class SharedHelperTests(unittest.TestCase):
    def test_guarded_import_reuses_retro_tools(self):
        self.assertIsNone(ct._IMPORT_ERROR)
        for name in ("emit", "fail", "parse_iso", "read_text", "redact", "resolve_root", "under"):
            self.assertIs(getattr(ct, name), getattr(rt, name), name)

    def test_import_failure_is_reported_not_raised(self):
        with mock.patch.object(ct, "_IMPORT_ERROR", ImportError("boom")):
            code, _, err = run(["ceiling"])
        self.assertEqual(code, 2)
        self.assertIn("retro_tools", err)

    def test_unreadable_config_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            write(Path(d) / "kingdom.config.json", "{nope")
            self.assertEqual(run(["ceiling"], config_root=d)[0], 2)

    def test_registered_subcommands(self):
        subs = set()
        for action in ct.build_parser()._subparsers._group_actions:
            subs.update(action.choices)
        self.assertEqual(subs, {"scope", "parse-args", "ceiling", "spend", "gate", "finalize", "lint-plan", "tasks"})
        src = (HERE / "conclave_tools.py").read_text(encoding="utf-8")
        self.assertEqual(set(validate.ADD_PARSER.findall(src)), subs)

    def test_constants_are_frozen(self):
        self.assertEqual(ct.TASK_FIELDS, ("id", "title", "issue", "prio", "deps", "kind", "size", "serves"))
        self.assertEqual(ct.CITE_KINDS, ("file", "fact", "issue", "pr", "config", "note"))
        self.assertEqual(len(ct.SECTIONS), 9)

    def test_citation_grammar(self):
        ok = ["file:docs/PLAN.md:36", "fact:F3", "issue:#12", "pr:#7", "config:budget.ceiling_pct", "note:2.1"]
        for c in ok:
            self.assertTrue(ct.CITATION_RE.search(c), c)
        for bad in ("file:docs/PLAN.md", "fact:3", "issue:12", "pr:7", "config:budget", "note:2", "url:http://x"):
            self.assertFalse(ct.CITATION_RE.search(bad), bad)

    def test_shipped_config_validates_for_conclave(self):
        self.assertEqual(CFG["budget"]["rates_usd_per_mtok"], {})
        self.assertIsNone(CFG["budget"]["allowance_usd"])
        for agent in ("scribe", "budget-advisor", "readiness-advisor"):
            self.assertEqual(CFG["agent_tiers"][agent], "orchestrator")
        self.assertEqual({k: CFG["conclave"][k] for k in CFG["conclave"]},
                         {"default_scope": "1w", "max_scope_days": 90, "max_rounds": 3, "max_objection_cycles": 2, "max_tasks": 12})


# --- pricing precedence and loader/validator parity --------------------------------------------------------

ECONOMY_FIX = HERE / "fixtures" / "economy"
FLAT = {"input": 1, "output": 1, "cache_write": 1, "cache_read": 1}
PRICING_BASE = {"version": 1, "currency": "USD", "unit": "per_million_tokens", "as_of": "2026-03-01",
                "source": "fixture", "models": {"claude-opus-x": FLAT, "claude-sonnet-x": FLAT}}


class PricingPrecedenceTests(unittest.TestCase):
    """spend rate precedence: --rates-file > non-empty budget.rates_usd_per_mtok > pricing file."""

    def spend(self, d, config_root=None, *extra):
        return jrun(["spend", "--since", SINCE, "--repo-path", REPO, "--root", str(build_root(Path(d))), *extra],
                    config_root=config_root)

    def pricing_file(self, d, name="p.json", **over):
        return str(write(Path(d) / name, json.dumps({**PRICING_BASE, **over})))

    def test_pricing_file_prices_when_nothing_else_is_set(self):
        with tempfile.TemporaryDirectory() as d:
            code, data, _ = self.spend(d, None, "--pricing-file", self.pricing_file(d))
        self.assertEqual(code, 0)
        self.assertEqual(data["unpriced"], [])
        self.assertAlmostEqual(data["usd"], 0.00188, places=9)

    def test_config_table_beats_the_pricing_file(self):
        rich = {"claude-opus-x": {k: 100 for k in FLAT}, "claude-sonnet-x": {k: 100 for k in FLAT}}
        with tempfile.TemporaryDirectory() as d:
            cfgd = config_dir(Path(d) / "c", {"budget.rates_usd_per_mtok": rich})
            _, data, _ = self.spend(d, cfgd, "--pricing-file", self.pricing_file(d))
        self.assertAlmostEqual(data["usd"], 0.188, places=9)

    def test_rates_file_beats_both(self):
        rich = {"claude-opus-x": {k: 100 for k in FLAT}}
        with tempfile.TemporaryDirectory() as d:
            cfgd = config_dir(Path(d) / "c", {"budget.rates_usd_per_mtok": rich})
            _, data, _ = self.spend(d, cfgd, "--pricing-file", self.pricing_file(d), "--rates-file",
                                    str(FIX / "rates.json"))
        self.assertAlmostEqual(data["usd"], 0.005325, places=9)

    def test_default_pricing_file_beside_the_config_is_read(self):
        with tempfile.TemporaryDirectory() as d:
            cfgd = config_dir(Path(d) / "c")
            write(cfgd / ".claude" / "context" / "pricing.json", json.dumps(PRICING_BASE))
            _, data, _ = self.spend(d, cfgd)
        self.assertEqual(data["unpriced"], [])

    def test_missing_default_file_is_empty_but_missing_explicit_file_exits_2(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(self.spend(d, config_dir(Path(d) / "c"))[1]["usd"])
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.spend(d, None, "--pricing-file", str(Path(d) / "nope.json"))[0], 2)

    def test_duplicate_key_pricing_file_is_rejected(self):
        text = json.dumps(PRICING_BASE).replace('"version": 1', '"version": 1, "version": 1', 1)
        with tempfile.TemporaryDirectory() as d:
            f = write(Path(d) / "dup.json", text)
            self.assertEqual(self.spend(d, None, "--pricing-file", str(f))[0], 2)

    def test_shipped_pricing_keys_never_shadow_the_fixture_model_names(self):
        shipped = ct.load_pricing(ROOT / ".claude" / "context" / "pricing.json")["models"]
        for key in shipped:
            for fake in ("claude-opus-x", "claude-sonnet-x", "claude-haiku-x"):
                self.assertNotIn(key, fake, f"shipped key '{key}' would price the synthetic model {fake}")

    def test_economy_fixture_pricing_flattens_to_the_expected_rates(self):
        flat = ct.load_pricing(ECONOMY_FIX / "pricing.json")
        self.assertEqual(flat["as_of"], "2026-03-01")
        self.assertEqual(flat["models"], {
            "claude-opus-x": {"input": 10, "output": 50, "cache_write": 12.5, "cache_read": 1},
            "claude-sonnet-x": {"input": 2, "output": 10, "cache_write": 2.5, "cache_read": 0.2}})

    def test_loader_and_validator_reject_the_same_mutations(self):
        def drop(key):
            return {k: v for k, v in PRICING_BASE.items() if k != key}

        def with_model(entry, key="m-1"):
            return {**PRICING_BASE, "models": {key: entry}}
        cases = {
            "missing version": drop("version"), "version 2": {**PRICING_BASE, "version": 2},
            "version bool": {**PRICING_BASE, "version": True}, "currency": {**PRICING_BASE, "currency": "EUR"},
            "unit": {**PRICING_BASE, "unit": "per_token"}, "bad as_of": {**PRICING_BASE, "as_of": "2026-02-30"},
            "as_of format": {**PRICING_BASE, "as_of": "2026-3-1"}, "empty source": {**PRICING_BASE, "source": " "},
            "extra key": {**PRICING_BASE, "extra": 1}, "models list": {**PRICING_BASE, "models": []},
            "negative": with_model({**FLAT, "input": -1}), "bool rate": with_model({**FLAT, "input": True}),
            "string rate": with_model({**FLAT, "input": "1"}), "short entry": with_model({"input": 1}),
            "extra field": with_model({**FLAT, "extra": 1}), "upper key": with_model(FLAT, "Opus"),
            "empty key": with_model(FLAT, ""),
        }
        valid = {"valid": PRICING_BASE, "empty models": {**PRICING_BASE, "models": {}}}
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            target = root / ".claude" / "context" / "pricing.json"
            for label, data in {**cases, **valid}.items():
                with self.subTest(label):
                    write(target, json.dumps(data))
                    try:
                        ct.load_pricing(target)
                        loader_ok = True
                    except (ct.InputError, ValueError):
                        loader_ok = False
                    self.assertEqual(loader_ok, label in valid, "loader")
                    self.assertEqual(not validate.pricing_errors(root), label in valid, "validator")
            dup = json.dumps(PRICING_BASE).replace('"source"', '"source": "x", "source"', 1)
            write(target, dup)
            with self.assertRaises((ct.InputError, ValueError)):
                ct.load_pricing(target)
            self.assertTrue(validate.pricing_errors(root))


# --- fixture hygiene -------------------------------------------------------------------------------------

class FixtureHygieneTests(unittest.TestCase):
    def test_fixtures_are_lf_ascii_and_synthetic(self):
        for f in sorted(FIX.iterdir()):
            raw = f.read_bytes()
            with self.subTest(f.name):
                self.assertNotIn(b"\r", raw)
                self.assertEqual(rt.redact(raw.decode("utf-8")), raw.decode("utf-8"), "fixture holds a secret-shaped string")

    def test_scripts_are_lf(self):
        for name in ("conclave_tools.py", "test_conclave_tools.py"):
            self.assertNotIn(b"\r", (HERE / name).read_bytes(), name)


# --- static contract (needs the instruction-file slice) --------------------------------------------------

SKILL = ROOT / ".claude" / "skills" / "conclave" / "SKILL.md"
CTX = ROOT / ".claude" / "context" / "conclave"
CMDS = ROOT / ".claude" / "commands"
AGENTS = ROOT / ".claude" / "agents"
ADVISORS = ("scribe", "budget-advisor", "readiness-advisor")


class StaticContractTests(unittest.TestCase):
    """Every test here is marked sliceA: it reads files that only exist once the instruction-file slice is merged."""

    def need(self, path: Path):
        self.assertTrue(path.is_file(), f"required file missing: {path.relative_to(ROOT).as_posix()}")
        return path.read_text(encoding="utf-8")

    def doc_files(self):
        return [*sorted(CMDS.glob("*.md")), *sorted((ROOT / ".claude" / "skills").glob("*/SKILL.md")),
                *sorted(AGENTS.glob("*.md")), *sorted((ROOT / ".claude" / "context").rglob("*.md"))]

    def test_sliceA_skill_phases_in_order_and_checkpoints(self):
        text = self.need(SKILL)
        heads = [ln for ln in text.splitlines() if ln.startswith("## Phase ")]
        names = ["Convene", "Opening round", "Draft", "Agree or object", "Deliberation", "Resolution", "File and hand off"]
        self.assertEqual(heads, [f"## Phase {n} {name}" for n, name in enumerate(names)])
        for cp in ("C1", "C2", "C3"):
            self.assertIn(cp, text)

    def test_sliceA_skill_size_limit(self):
        self.assertLessEqual(len(self.need(SKILL).encode("utf-8")), 25 * 1024)

    def test_sliceA_every_context_file_is_referenced(self):
        skill = self.need(SKILL)
        files = sorted(CTX.glob("*.md"))
        self.assertTrue(files, "no context files under .claude/context/conclave")
        for f in files:
            self.assertIn(f"`.claude/context/conclave/{f.name}`", skill, f"{f.name} not referenced by the skill")

    def test_sliceA_agents_conform(self):
        for name in ADVISORS:
            f = AGENTS / f"{name}.md"
            text = self.need(f)
            fm = validate.frontmatter(f)
            with self.subTest(name):
                self.assertEqual(fm["name"], name)
                self.assertEqual(fm["model"], "opus")
                self.assertEqual(CFG["agent_tiers"][name], "orchestrator")
                tools = {t.strip() for t in fm["tools"].split(",") if t.strip()}
                self.assertTrue(tools and tools <= {"Read", "Grep", "Glob"}, tools)
                self.assertIn("## Agent report", text)

    def test_sliceA_command_and_alias_match(self):
        conclave, deliberate = CMDS / "conclave.md", CMDS / "deliberate.md"
        self.need(conclave)
        text = self.need(deliberate)
        a, b = validate.frontmatter(conclave), validate.frontmatter(deliberate)
        for key in ("description", "argument-hint", "allowed-tools"):
            self.assertEqual(a[key], b[key], key)
        self.assertIn(".claude/commands/conclave.md", text)
        self.assertNotRegex(text, r"(?m)^\d+\.")
        self.assertNotIn("Bash", a["allowed-tools"])

    def test_sliceA_plan_issue_format_headings_equal_sections(self):
        text = self.need(CTX / "plan-issue-format.md")
        self.assertEqual([ln[3:].strip() for ln in text.splitlines() if ln.startswith("## ")], ct.SECTIONS)

    def test_sliceA_plan_issue_format_names_the_grammar_markers(self):
        text = self.need(CTX / "plan-issue-format.md")
        for token in (ct.MARKER_PREFIX.strip(), ct.TASKS_OPEN, ct.TASKS_CLOSE, ct.VIEW_OPEN, ct.VIEW_CLOSE):
            self.assertIn(token, text)
        for field in ct.TASK_FIELDS[2:]:
            self.assertIn(f"{field}:", text)

    def test_sliceA_citation_kinds_equal_cite_kinds(self):
        text = self.need(CTX / "advisor-contract.md")
        found = re.findall(r"`(file|fact|issue|pr|config|note):", text)
        self.assertEqual(sorted(set(found)), sorted(ct.CITE_KINDS))

    def test_sliceA_helper_subcommands_named_in_docs_are_registered(self):
        registered = set(validate.ADD_PARSER.findall((HERE / "conclave_tools.py").read_text(encoding="utf-8")))
        seen = set()
        for f in self.doc_files():
            for span in validate.SPAN.findall(f.read_text(encoding="utf-8")):
                for sub in validate.HELPER_SUB.findall(span):
                    seen.add(sub)
                    with self.subTest(f"{f.name}: {sub}"):
                        self.assertIn(sub, registered)
        self.assertTrue(seen, "no helper subcommand is cited anywhere")

    def test_sliceA_inspect_names_the_helper(self):
        self.assertIn("conclave_tools.py", self.need(ROOT / ".claude" / "context" / "git-manager-ops" / "inspect.md"))

    def test_sliceA_config_keys_cited_exist(self):
        key = re.compile(r"(?:conclave|budget)\.[a-z_]+(?:\.[a-z_]+)*")
        files = [SKILL, *sorted(CTX.glob("*.md")), *(AGENTS / f"{n}.md" for n in ADVISORS)]
        cited = 0
        for f in files:
            for span in validate.SPAN.findall(self.need(f)):
                if key.fullmatch(span):
                    cited += 1
                    with self.subTest(f"{f.name}: {span}"):
                        self.assertIsNot(ct.cfg_get(CFG, span, KeyError), KeyError, f"{span} is not in kingdom.config.json")
        self.assertGreater(cited, 0)

    def test_sliceA_claude_md_council_row_is_built(self):
        rows = [ln for ln in self.need(ROOT / "CLAUDE.md").splitlines() if ln.startswith("| Council |")]
        self.assertEqual(len(rows), 1)
        self.assertNotIn("planned", rows[0])
        self.assertIn("built", rows[0])

    def test_sliceA_legacy_name_scan(self):
        hits = []
        for dirpath, dirnames, filenames in os.walk(ROOT):
            dirnames[:] = [d for d in dirnames if d not in validate.SKIP_DIRS and d != "tmp"]
            for fn in filenames:
                p = Path(dirpath) / fn
                if p.suffix not in validate.TEXT_SUFFIXES:
                    continue
                if LEGACY_WORD in p.read_text(encoding="utf-8", errors="ignore").lower():
                    hits.append(p.relative_to(ROOT).as_posix())
        self.assertEqual(hits, [], "the retired workshop name still appears")

    def test_sliceA_phase_artifacts_named_consistently(self):
        corpus = self.need(SKILL) + "".join(f.read_text(encoding="utf-8") for f in sorted(CTX.glob("*.md")))
        for artifact in ("CONCLAVE-STATE", "ADVISOR-POSITION", "SCRIBE-NOTES", "PLAN-DRAFT"):
            self.assertIn(artifact, corpus, artifact)
        state = self.need(CTX / "autonomy-contract.md")
        for field in ("phase:", "round:", "objection-cycles:", "started-at:", "scope:", "ceiling:", "interests:",
                      "agenda:", "draft:", "notes:", "verdicts:", "spend:", "batch-costs:", "approvals:"):
            self.assertIn(field, state, f"CONCLAVE-STATE field {field} missing from autonomy-contract.md")

    def test_sliceA_rollup_forward_contract(self):
        rollup = self.need(ROOT / ".claude" / "context" / "retrospective" / "conclave-rollup.md")
        self.assertIn("plan-issue-format.md", rollup)
        self.assertNotIn("The future Conclave phase must preserve this", rollup)
        kids = [int(n) for n in re.findall(r"(?m)^- \[ \] #(\d+)\s*$", GOOD)]
        self.assertEqual(kids, [12])
        broken = mutate("## Summary\n", "## Summary\n- [ ] T1 tidy up\n")
        self.assertTrue(any("checkbox line outside" in v for v in lint(broken)))

    def test_sliceA_no_checkbox_task_lines_in_plan_issue_format_examples(self):
        text = self.need(CTX / "plan-issue-format.md")
        self.assertNotRegex(text, r"(?m)^\s*[-*] \[[ xX]\] T\d")


if __name__ == "__main__":
    unittest.main(verbosity=1)
