#!/usr/bin/env python3
"""Tests for queue_tools.py and the Captain static contract (stdlib unittest).

Run: python .claude/scripts/test_queue_tools.py

StaticContractSliceATests read instruction files owned by the instruction-file slice (skill, commands, context
docs, edits to inspect, git-manager, dev-flow, CLAUDE.md and friends). Their method names carry the marker
`sliceA`; they need that slice merged and only pass on the merged tree. Every other class is self-contained.
"""
import contextlib
import copy
import io
import json
import os
import random
import re
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIX = HERE / "fixtures" / "queue"
sys.path.insert(0, str(HERE))
import conclave_tools as ct  # noqa: E402
import queue_tools as qt  # noqa: E402
import retro_tools as rt  # noqa: E402

CFG = qt.config_resolver.load(ROOT, local=False)
NOW = "2026-03-02T10:00:00Z"
NOWDT = qt.now_from(NOW)
ME = "king"

# Fabricated secret-shaped strings are assembled at runtime, never written as literals.
FAKE_TOKEN = "gh" + "p_" + "A" * 36
FAKE_EMAIL = "octocat" + "@" + "example" + ".invalid"
FAKE_HOME = "C:\\Users\\" + "octocat" + "\\notes.txt"
LEGACY_WORD = "ake" + "larre"


def run(argv, stdin_text=None, config_root=None):
    """Run queue_tools.main in-process; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    real_in = sys.stdin
    if stdin_text is not None:
        sys.stdin = io.TextIOWrapper(io.BytesIO(stdin_text.encode("utf-8")), encoding="utf-8")
    full = (["--config-root", str(config_root)] if config_root else []) + list(argv)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = qt.main(full)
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


def fx(name: str):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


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


def cfg_with(patch) -> dict:
    cfg = copy.deepcopy(CFG)
    for dotted, value in patch.items():
        cur = cfg
        *parents, leaf = dotted.split(".")
        for p in parents:
            cur = cur[p]
        cur[leaf] = value
    return cfg


def issue(n, title="t", labels=(), created="2026-02-01T09:00:00Z", **kw):
    d = {"number": n, "title": title, "state": "open", "labels": list(labels), "assignees": [], "createdAt": created,
         "body": "", "comments": []}
    d.update(kw)
    return d


def select(issues, cfg=CFG, **kw):
    doc = kw.pop("doc", None) or {"issues": issues}
    return qt.select_queue(doc, cfg, ME, [ME], NOWDT, kw.pop("max_issues", None))


def claim(comments, run_id="RUN1", by="captain", now=NOWDT):
    return qt.evaluate_claims(comments, {ME}, now, 24, run_id, by)


def cm(body, created, login=ME):
    return {"body": body, "createdAt": created, "author": {"login": login}}


def claim_body(run, at="2026-03-02T09:00:00Z", by="captain"):
    return f"<!-- kingdom-claim v1 run={run} by={by} at={at} -->\nGrabbing this."


# --- parse-args ------------------------------------------------------------------------------------------

class ParseArgsTests(unittest.TestCase):
    def parse(self, text):
        return qt.parse_arguments(text, CFG)

    def test_defaults(self):
        out, code = self.parse("")
        self.assertEqual(code, 0)
        self.assertEqual(out, {"plan": None, "semi_unattended": False, "max_issues": 5, "cap_usd": None,
                               "dry_run": False, "resume": None})

    def test_every_flag(self):
        out, code = self.parse("--plan #12 --semi-unattended --max-issues 3 --cap-usd 2.5 --dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(out, {"plan": 12, "semi_unattended": True, "max_issues": 3, "cap_usd": 2.5,
                               "dry_run": True, "resume": None})
        self.assertEqual(self.parse("--plan=7")[0]["plan"], 7)
        self.assertEqual(self.parse("--resume 20260302T1000Z-ab12")[0]["resume"], "20260302T1000Z-ab12")

    def test_every_refusal_token_exit_7(self):
        for tok in qt.REFUSAL_FLAGS + ("--loop=5m", "/loop", "/loop 5m /captain", "--EVERY=1h"):
            out, code = self.parse(tok)
            self.assertEqual(code, 7, tok)
            self.assertEqual(out["decision"], "refuse")
            self.assertTrue(out["reasons"])

    def test_refusal_wins_over_bad_input(self):
        self.assertEqual(self.parse("stray text --loop")[1], 7)

    def test_semi_unattended_is_not_a_refusal_token(self):
        self.assertEqual(self.parse("--semi-unattended")[1], 0)

    def test_bad_input_raises(self):
        for text in ("12", "free text", "--bogus", "--plan", "--plan x", "--plan 0", "--plan -3", "--max-issues",
                     "--max-issues 0", "--max-issues -1", "--max-issues 6", "--max-issues x", "--cap-usd 0",
                     "--cap-usd -1", "--cap-usd true", "--cap-usd nan", "--cap-usd inf", "--resume ../x",
                     "--resume R1 --plan 3", "--semi-unattended=1"):
            with self.assertRaises(qt.InputError, msg=text):
                self.parse(text)

    def test_max_issues_can_only_lower_below_config(self):
        cfg = cfg_with({"captain.max_issues": 8})
        self.assertEqual(qt.parse_arguments("--max-issues 8", cfg)[0]["max_issues"], 8)
        with self.assertRaises(qt.InputError):
            qt.parse_arguments("--max-issues 9", cfg)

    def test_bool_config_rejected(self):
        with self.assertRaises(qt.InputError):
            qt.parse_arguments("", cfg_with({"captain.max_issues": True}))

    def test_cli_exit_codes_and_dash_value(self):
        self.assertEqual(run(["parse-args", "--text", "--loop"])[0], 7)
        self.assertEqual(run(["parse-args", "--text", "free text"])[0], 2)
        self.assertEqual(run(["parse-args", "--text", "-"], stdin_text="--dry-run")[0], 0)
        code, doc, _ = jrun(["parse-args", "--text", "--plan 4"])
        self.assertEqual((code, doc["plan"]), (0, 4))


# --- select ----------------------------------------------------------------------------------------------

class SelectTests(unittest.TestCase):
    def basic(self):
        return select(None, doc=fx("issues_basic.json"))

    def reasons(self, out):
        return {s["number"]: s["reasons"] for s in out["skipped"]}

    def test_every_filter_reason(self):
        r = self.reasons(self.basic())
        self.assertEqual(r[2], ["state:closed"])
        self.assertEqual(r[3], ["label:needs-info"])
        self.assertEqual(r[4], ["special-label:conclave"])
        self.assertEqual(r[5], ["special-label:execution-log"])
        self.assertEqual(r[6], ["special-label:release-candidate"])
        self.assertEqual(r[7], ["open-pr:#70"])
        self.assertEqual(r[8], ["assigned:stranger"])
        self.assertEqual(r[9], ["blocked-by:#1"])
        self.assertEqual(r[10], ["blocked-by:#1"])

    def test_workable_rows_and_order(self):
        out = self.basic()
        self.assertEqual([q["number"] for q in out["queue"]], [13, 1, 11, 14, 15, 12])
        self.assertEqual(out["counts"], {"input": 15, "queue": 6, "skipped": 9})
        by = {q["number"]: q for q in out["queue"]}
        self.assertEqual(by[13]["priority"], "P0")
        self.assertIsNone(by[12]["priority"])
        self.assertEqual(by[12]["rank"], 4)
        self.assertEqual(by[15]["kind"], "docs")
        self.assertEqual(by[11]["blocked_by"], [2])
        self.assertEqual(by[1]["claim"], {"status": "free"})

    def test_closed_blocker_does_not_block(self):
        self.assertIn(11, [q["number"] for q in self.basic()["queue"]])

    def test_reasons_accumulate(self):
        out = select([issue(1, labels=["needs-info", "wontfix"], state="closed", assignees=["stranger"])])
        self.assertEqual(out["skipped"][0]["reasons"],
                         ["state:closed", "label:needs-info", "label:wontfix", "assigned:stranger"])

    def test_special_labels_skipped_even_when_not_in_skip_labels(self):
        cfg = cfg_with({"queue.skip_labels": []})
        out = select([issue(1, labels=["conclave"]), issue(2, labels=["execution-log"]),
                      issue(3, labels=["release-candidate"]), issue(4, labels=["needs-info"])], cfg)
        self.assertEqual([q["number"] for q in out["queue"]], [4])
        self.assertEqual(len(out["skipped"]), 3)

    def test_unknown_blocker_is_blocked_then_resolved_on_rerun(self):
        doc = fx("issues_unknown_blocker.json")
        out = select(None, doc=doc)
        self.assertEqual([q["number"] for q in out["queue"]], [21])
        self.assertEqual(out["skipped"][0]["reasons"], ["blocked-by:#99"])
        self.assertEqual(out["unresolved_blockers"], [99])
        rerun = select(None, doc={**doc, "blocker_states": fx("blocker_states.json")})
        self.assertEqual([q["number"] for q in rerun["queue"]], [20, 21])
        self.assertEqual(rerun["unresolved_blockers"], [])

    def test_open_blocker_state_blocks_without_unresolved(self):
        doc = {"issues": [issue(1, blocked_by=[9])], "blocker_states": {"9": "OPEN"}}
        out = select(None, doc=doc)
        self.assertEqual(out["unresolved_blockers"], [])
        self.assertEqual(out["skipped"][0]["reasons"], ["blocked-by:#9"])

    def test_blocked_by_line_grammar(self):
        states = {"5": "open"}

        def blocked(body, comment=None):
            comments = [cm(comment, "2026-02-02T09:00:00Z")] if comment else []
            out = select(None, doc={"issues": [issue(1, body=body, comments=comments)], "blocker_states": states})
            return bool(out["skipped"])

        self.assertTrue(blocked("Blocked by #5"))
        self.assertTrue(blocked("blocked BY #5"))
        self.assertTrue(blocked("intro\nBlocked by #5 \nmore"))
        self.assertTrue(blocked("", comment="Blocked by #5"))
        self.assertFalse(blocked("> Blocked by #5"))
        self.assertFalse(blocked("Blocked by #5 because of x"))
        self.assertFalse(blocked("  Blocked by #5"))
        self.assertFalse(blocked("see Blocked by #5"))

    def test_truncated_possible_at_the_limit(self):
        cfg = cfg_with({"queue.max_enumerate": 3})
        out = select([issue(i) for i in (1, 2, 3)], cfg)
        self.assertTrue(out["truncated_possible"])
        self.assertTrue(any("max_enumerate" in w for w in out["warnings"]))
        self.assertFalse(select([issue(i) for i in (1, 2)], cfg)["truncated_possible"])

    def test_priority_order_unset_last_oldest_first_number_tiebreak(self):
        out = select([issue(1, labels=["P3"]), issue(2), issue(3, labels=["P0"], created="2026-02-09T00:00:00Z"),
                      issue(4, labels=["P0"], created="2026-02-01T00:00:00Z"),
                      issue(6, labels=["P1"], created="2026-02-01T00:00:00Z"),
                      issue(5, labels=["P1"], created="2026-02-01T00:00:00Z")])
        self.assertEqual([q["number"] for q in out["queue"]], [4, 3, 5, 6, 1, 2])

    def test_two_priority_labels_warn_and_take_highest(self):
        out = select([issue(1, labels=["P3", "P1"])])
        self.assertEqual(out["queue"][0]["priority"], "P1")
        self.assertTrue(any("several priority labels" in w for w in out["warnings"]))

    def test_bad_created_at_sorts_last_with_warning(self):
        out = select([issue(1, labels=["P1"], created="nope"), issue(2, labels=["P1"], created="2030-01-01T00:00:00Z")])
        self.assertEqual([q["number"] for q in out["queue"]], [2, 1])
        self.assertIsNone(out["queue"][1]["created_at"])
        self.assertTrue(any("createdAt" in w for w in out["warnings"]))

    def test_stable_across_input_order(self):
        doc = fx("issues_basic.json")
        base = json.dumps(select(None, doc=doc), sort_keys=True)
        rnd = random.Random(7)
        for _ in range(5):
            issues = list(doc["issues"])
            rnd.shuffle(issues)
            self.assertEqual(json.dumps(select(None, doc={**doc, "issues": issues}), sort_keys=True), base)

    def test_max_issues_truncates_and_can_only_lower(self):
        out = select([issue(i) for i in range(1, 6)], max_issues=2)
        self.assertEqual(len(out["queue"]), 2)
        self.assertTrue(any("not driven" in w for w in out["warnings"]))
        with self.assertRaises(qt.InputError):
            select([issue(1)], max_issues=6)
        with self.assertRaises(qt.InputError):
            select([issue(1)], max_issues=0)

    def test_claims_from_approvers_skip_issues(self):
        held = issue(1, comments=[cm(claim_body("RUN0"), "2026-03-02T09:00:00Z")])
        stale = issue(2, comments=[cm(claim_body("RUN0", "2026-03-01T08:00:00Z"), "2026-03-01T08:00:00Z")])
        forged = issue(3, comments=[cm(claim_body("RUN0"), "2026-03-02T09:00:00Z", login="mallory")])
        out = select([held, stale, forged])
        r = {s["number"]: s["reasons"] for s in out["skipped"]}
        self.assertEqual(r[1], ["claimed:captain:RUN0"])
        self.assertEqual(r[2], ["stale-claim:RUN0"])
        self.assertEqual([s["number"] for s in out["stale_claims"]], [2])
        self.assertEqual(out["stale_claims"][0]["holder"]["run"], "RUN0")
        self.assertEqual([q["number"] for q in out["queue"]], [3])

    def test_assignee_in_approver_set_is_workable(self):
        self.assertEqual(len(select([issue(1, assignees=[{"login": "KING"}])])["queue"]), 1)

    def test_malformed_input_rejected(self):
        for doc in ("x", {"issues": "x"}, {"issues": [{"title": "no number"}]}, {"issues": [{"number": True}]},
                    {"issues": [{"number": 1, "blocked_by": [True]}]}, {"issues": [issue(1), issue(1)]},
                    {"issues": [], "open_prs": [{"number": "x"}]}):
            with self.assertRaises(qt.InputError, msg=str(doc)):
                qt.select_queue(doc, CFG, ME, [ME], NOWDT)
        self.assertEqual(run(["select", "--input", "-"], stdin_text="not json")[0], 2)
        self.assertEqual(run(["select", "--input", "-"], stdin_text="{}")[0], 2)

    def test_cli_round_trip(self):
        code, doc, _ = jrun(["select", "--input", str(FIX / "issues_basic.json"), "--me", ME, "--approver", ME,
                             "--now", NOW])
        self.assertEqual(code, 0)
        self.assertEqual(doc["schema"], "queue/v1")
        self.assertEqual(doc["me"], ME)

    def test_secret_in_title_is_redacted(self):
        out = select([issue(1, title="rotate " + FAKE_TOKEN + " today")])
        self.assertNotIn(FAKE_TOKEN, json.dumps(out))


# --- claim-check -----------------------------------------------------------------------------------------

class ClaimTests(unittest.TestCase):
    def test_statuses_from_fixtures(self):
        self.assertEqual(claim(fx("comments_claim_free.json"))["status"], "free")
        mine = claim(fx("comments_claim_mine.json"))
        self.assertEqual((mine["status"], mine["holder"]["run"], mine["holder"]["by"]), ("mine", "RUN1", "captain"))
        held = claim(fx("comments_claim_other.json"))
        self.assertEqual((held["status"], held["holder"]["run"]), ("held", "RUN0"))
        self.assertEqual(claim(fx("comments_claim_stale.json"))["status"], "stale")
        self.assertEqual(claim(fx("comments_claim_lost_race.json"))["status"], "lost")
        self.assertEqual(claim(fx("comments_claim_released.json"))["status"], "free")

    def test_ttl_boundary(self):
        at = NOWDT - timedelta(hours=24)
        c = [cm(claim_body("RUN0"), qt.iso_z(at))]
        self.assertEqual(claim(c)["status"], "held")
        c = [cm(claim_body("RUN0"), qt.iso_z(at - timedelta(seconds=1)))]
        self.assertEqual(claim(c)["status"], "stale")

    def test_race_earliest_wins_tie_by_run_id(self):
        same = [cm(claim_body("RUN1"), "2026-03-02T09:00:00Z"), cm(claim_body("RUN0"), "2026-03-02T09:00:00Z")]
        self.assertEqual(claim(same, "RUN0")["status"], "mine")
        self.assertEqual(claim(same, "RUN1")["status"], "lost")
        self.assertEqual(claim(same, "RUN9")["status"], "held")

    def test_release_removes_only_that_runs_claim(self):
        c = [cm(claim_body("RUN0"), "2026-03-02T09:00:00Z"), cm(claim_body("RUN1"), "2026-03-02T09:01:00Z"),
             cm("<!-- kingdom-claim-release v1 run=RUN0 at=2026-03-02T09:02:00Z -->\nReleased: stepping aside",
                "2026-03-02T09:02:00Z")]
        self.assertEqual(claim(c, "RUN1")["status"], "mine")

    def test_release_before_claim_does_not_cancel_it(self):
        c = [cm("<!-- kingdom-claim-release v1 run=RUN0 at=2026-03-02T08:00:00Z -->\nReleased: early",
                "2026-03-02T08:00:00Z"), cm(claim_body("RUN0"), "2026-03-02T09:00:00Z")]
        self.assertEqual(claim(c, "RUN9")["status"], "held")

    def test_forged_author_ignored_and_counted(self):
        out = claim(fx("comments_claim_forged_author.json"))
        self.assertEqual((out["status"], out["ignored_markers"]), ("free", 1))

    def test_quoted_marker_ignored(self):
        out = claim(fx("comments_claim_quoted_marker.json"))
        self.assertEqual((out["status"], out["ignored_markers"]), ("free", 0))

    def test_malformed_marker_from_approver_is_ignored_and_counted(self):
        out = claim([cm("<!-- kingdom-claim v1 run=R by=robot at=2026-03-02T09:00:00Z -->", "2026-03-02T09:00:00Z")])
        self.assertEqual((out["status"], out["ignored_markers"]), ("free", 1))

    def test_by_must_match_for_mine(self):
        self.assertEqual(claim(fx("comments_claim_mine.json"), by="legion")["status"], "held")

    def test_cli(self):
        argv = ["claim-check", "--comments", str(FIX / "comments_claim_mine.json"), "--run-id", "RUN1", "--by",
                "captain", "--approver", ME, "--now", NOW]
        code, doc, _ = jrun(argv)
        self.assertEqual((code, doc["status"]), (0, "mine"))
        self.assertEqual(run(argv[:5] + ["--run-id", "bad id", "--by", "captain"])[0], 2)
        self.assertEqual(run(["claim-check", "--comments", "-", "--run-id", "R", "--by", "captain"],
                             stdin_text="{}")[0], 2)


# --- infer-kind ------------------------------------------------------------------------------------------

class InferKindTests(unittest.TestCase):
    def test_rules_in_order(self):
        ik = qt.infer_kind
        self.assertEqual(ik("Fix x", ["bug"], "Kind: investigate"), {"kind": "investigate", "reason": "explicit-kind-line", "confidence": "high"})
        self.assertEqual(ik("Investigate slow path", ["bug"], "")["kind"], "investigate")
        for title in ("Diagnose the flake", "Why does x fail", "Root cause of y", "Spike: caching"):
            self.assertEqual(ik(title, [], "")["kind"], "investigate", title)
        self.assertEqual(ik("Whyever", [], "")["kind"], "implement")
        self.assertEqual(ik("Update guide", ["docs"], "plain text"), {"kind": "docs", "reason": "docs-label", "confidence": "high"})
        self.assertEqual(ik("Fix x", ["bug"], "")["confidence"], "high")
        self.assertEqual(ik("Add y", ["enhancement"], "")["kind"], "implement")

    def test_instruction_file_carve_out(self):
        for body in ("edit .claude/skills/x", "update CLAUDE.md", "change kingdom.config.json"):
            out = qt.infer_kind("Refresh docs", ["docs"], body)
            self.assertEqual((out["kind"], out["reason"], out["confidence"]), ("implement", "instruction-files-are-code", "high"), body)

    def test_explicit_kind_line_wins_over_docs(self):
        self.assertEqual(qt.infer_kind("t", ["docs"], "x\nkind: implement\n")["kind"], "implement")
        self.assertEqual(qt.infer_kind("t", [], "Kind: docs")["kind"], "docs")

    def test_low_confidence_with_no_labels(self):
        self.assertEqual(qt.infer_kind("Add a thing", [], ""), {"kind": "implement", "reason": "default-no-type-label", "confidence": "low"})

    def test_cli(self):
        code, doc, _ = jrun(["infer-kind", "--title", "Fix", "--labels", "docs, bug", "--body-file", "-"], stdin_text="touches .claude/x")
        self.assertEqual((code, doc["kind"]), (0, "implement"))


# --- drive-gate ------------------------------------------------------------------------------------------

class GateTests(unittest.TestCase):
    def test_parity_with_conclave_decide(self):
        for ceiling in (None, 10.0):
            for spent in (None, 0.0, 5.0, 10.0, 11.0):
                for started in (0, 2, 4, 5, 6):
                    for costs in ([], [1.0], [6.0]):
                        got, code = qt.gate_decision("issue", ceiling, spent, started, 5, costs)
                        want, wcode = ct.decide(ceiling, spent, started + 1, 5, costs)
                        want = dict(want, reason="queue-cap" if want["reason"] == "rounds" else want["reason"])
                        self.assertEqual(code, wcode)
                        self.assertEqual({k: got[k] for k in want}, want)

    def test_reason_rename_and_extra_fields(self):
        out, code = qt.gate_decision("pre", None, None, 5, 5)
        self.assertEqual((out["decision"], out["reason"], code), ("stop", "queue-cap", 5))
        self.assertEqual((out["issues_left"], out["phase"]), (0, "pre"))

    def test_ask_on_unknown_spend(self):
        out, code = qt.gate_decision("issue", 10.0, None, 0, 5)
        self.assertEqual((out["decision"], code), ("ask", 6))

    def test_stop_on_projected_overshoot(self):
        out, code = qt.gate_decision("issue", 10.0, 6.0, 1, 5, [5.0])
        self.assertEqual((out["reason"], code), ("projected", 5))

    def test_none_ceiling_continues_until_queue_cap(self):
        self.assertEqual(qt.gate_decision("issue", None, 999.0, 4, 5)[1], 0)
        self.assertEqual(qt.gate_decision("issue", None, 999.0, 5, 5)[1], 5)

    def test_phase_is_echoed_and_validated(self):
        for ph in qt.GATE_PHASES:
            self.assertEqual(qt.gate_decision(ph, None, None, 0, 5)[0]["phase"], ph)
        with self.assertRaises(qt.InputError):
            qt.gate_decision("later", None, None, 0, 5)

    def test_bools_and_ranges_rejected(self):
        for started, mx in ((True, 5), (0, True), (-1, 5), (0, 0)):
            with self.assertRaises(qt.InputError):
                qt.gate_decision("issue", None, None, started, mx)

    def test_cli_exit_codes(self):
        base = ["drive-gate", "--phase", "issue", "--max-issues", "5"]
        self.assertEqual(run(base + ["--ceiling-usd", "10", "--spent-usd", "1", "--started", "0"])[0], 0)
        self.assertEqual(run(base + ["--ceiling-usd", "10", "--spent-usd", "10", "--started", "0"])[0], 5)
        self.assertEqual(run(base + ["--ceiling-usd", "10", "--spent-usd", "unknown", "--started", "0"])[0], 6)
        self.assertEqual(run(base + ["--ceiling-usd", "x", "--spent-usd", "1", "--started", "0"])[0], 2)
        code, doc, _ = jrun(base + ["--ceiling-usd", "10", "--spent-usd", "6", "--started", "1", "--issue-costs", "5,2"])
        self.assertEqual((code, doc["reason"]), (5, "projected"))


# --- chain -----------------------------------------------------------------------------------------------

class ChainTests(unittest.TestCase):
    def steps(self, name, states=None):
        out = qt.chain_plan(fx(name), states)
        return {s["task"]: s for s in out["steps"]}, out

    def test_linear_stack_and_order(self):
        steps, out = self.steps("plan_tasks_linear.json")
        self.assertEqual([s["task"] for s in out["steps"]], ["T1", "T2", "T3"])
        self.assertEqual(steps["T1"]["base"], {"type": "default"})
        self.assertEqual(steps["T2"]["base"], {"type": "stack", "task": "T1"})
        self.assertEqual(steps["T3"]["base"], {"type": "stack", "task": "T2"})
        self.assertEqual((steps["T1"]["action"], steps["T2"]["action"]), ("adopt", "create"))
        self.assertEqual([s["order"] for s in out["steps"]], [1, 2, 3])
        self.assertEqual(out["warnings"], [])

    def test_diamond_waits(self):
        steps, _ = self.steps("plan_tasks_diamond.json")
        self.assertEqual(steps["T2"]["base"], {"type": "stack", "task": "T1"})
        self.assertEqual(steps["T4"]["base"], {"type": "wait", "tasks": ["T2", "T3"]})

    def test_multi_dep_with_qualifying_branch_stacks(self):
        steps, _ = self.steps("plan_tasks_multi_qualifying.json")
        self.assertEqual(steps["T3"]["base"], {"type": "stack", "task": "T2"})

    def test_multi_dep_needing_wait(self):
        steps, _ = self.steps("plan_tasks_multi_wait.json")
        self.assertEqual(steps["T3"]["base"], {"type": "wait", "tasks": ["T1", "T2"]})

    def test_investigate_dependency_never_stacks(self):
        steps, _ = self.steps("plan_tasks_investigate_dep.json")
        self.assertEqual(steps["T2"]["base"], {"type": "default"})

    def test_closed_dependency_is_presumed_merged(self):
        steps, _ = self.steps("plan_tasks_closed_dep.json", fx("plan_issue_states_closed.json"))
        self.assertEqual(steps["T1"]["action"], "skip-closed")
        self.assertEqual(steps["T2"]["base"], {"type": "default"})

    def test_has_open_pr_action(self):
        steps, _ = self.steps("plan_tasks_closed_dep.json", {"5": {"state": "open", "has_open_pr": True}})
        self.assertEqual(steps["T1"]["action"], "skip-has-pr")
        self.assertEqual(steps["T2"]["base"], {"type": "default"})

    def test_tie_break_by_priority_then_number(self):
        def t(i, prio):
            return {"id": f"T{i}", "title": "x", "issue": None, "prio": prio, "deps": [], "kind": "implement",
                    "size": "S", "serves": []}
        out = qt.chain_plan({"tasks": [t(1, "P3"), t(2, "P0"), t(3, "P0"), t(4, "P1")]}, None)
        self.assertEqual([s["task"] for s in out["steps"]], ["T2", "T3", "T4", "T1"])

    def test_cycle_and_bad_input_rejected(self):
        t1 = {"id": "T1", "title": "a", "issue": None, "prio": "P1", "deps": ["T2"], "kind": "implement", "size": "S", "serves": []}
        t2 = dict(t1, id="T2", deps=["T1"])
        for plan in ({"tasks": [t1, t2]}, {"tasks": []}, {}, {"tasks": [dict(t1, deps=["T9"])]},
                     {"tasks": [dict(t1, issue=True, deps=[])]}, {"tasks": [dict(t1, deps=[]), dict(t1, deps=[])]}):
            with self.assertRaises(qt.InputError, msg=str(plan)[:60]):
                qt.chain_plan(plan, None)
        self.assertEqual(run(["chain", "--plan", "-"], stdin_text=json.dumps({"tasks": [t1, t2]}))[0], 2)

    def test_flagged_plan_warning(self):
        for status in ("ceiling-stop", "rounds-stop"):
            plan = fx("plan_tasks_linear.json")
            plan["marker"]["status"] = status
            self.assertEqual(qt.chain_plan(plan, None)["warnings"], ["flagged-plan"])

    def test_chain_of_a_real_plan_body(self):
        body = (HERE / "fixtures" / "conclave" / "plan_good.md").read_text(encoding="utf-8")
        out = qt.chain_plan(ct.parse_plan(body, CFG), None)
        steps = {s["task"]: s for s in out["steps"]}
        self.assertEqual(steps["T1"]["action"], "adopt")
        self.assertEqual(steps["T3"]["base"], {"type": "stack", "task": "T2"})
        self.assertEqual(run(["chain", "--plan", "-", "--issue-states", "-"], stdin_text="{}")[0], 2)


# --- render and render-check -----------------------------------------------------------------------------

SAMPLES = {
    "claim": {"run": "RUN1"},
    "release": {"run": "RUN1", "reason": "stepping aside"},
    "park": {"run": "RUN1", "reason": "waiting on a plan answer", "resume": "RUN1"},
    "milestone": {"run": "RUN1", "log": "PR opened", "branch": "feat/12-x", "base": "main", "pr": "#14", "status": "open"},
    "checkpoint": {"run": "RUN1", "cp": "12:cp1"},
}


def render(cls, fields=None, body=""):
    return qt.render_text(cls, fields or SAMPLES[cls], body, NOWDT)


class RenderTests(unittest.TestCase):
    def test_every_class_renders_text_that_checks_clean(self):
        for cls in qt.CONSENT_CLASSES:
            text = render(cls, body="Plan: do the thing\nAcceptance: tests pass")
            self.assertEqual(qt.check_text(cls, text), [], cls)

    def test_claim_variants(self):
        self.assertEqual(render("claim").splitlines()[1], "Grabbing this.")
        text = render("claim", {"run": "R", "by": "legion", "branch": "feat/1-x"})
        self.assertIn("by=legion", text)
        self.assertEqual(text.splitlines()[1], "Grabbing this; branch feat/1-x.")

    def test_checkpoint_mention_only_when_allowed(self):
        text = render("checkpoint", {**SAMPLES["checkpoint"], "mention": "king"}, "Plan text")
        self.assertEqual(qt.check_text("checkpoint", text, "king"), [])
        self.assertTrue(qt.check_text("checkpoint", text))
        self.assertTrue(qt.check_text("checkpoint", text, "someone-else"))
        self.assertEqual(qt.check_text("checkpoint", text, "KING"), [])

    def test_mutations_fail(self):
        for cls in ("claim", "release", "park", "milestone"):
            good = render(cls)
            lines = good.split("\n")
            muts = {
                "extra line": good + "\nextra",
                "mention": good + " @octocat" if cls == "claim" else good.replace(lines[1], lines[1] + " @octocat"),
                "backtick": good.replace(lines[1], lines[1] + " `x`"),
                "bad marker": good.replace("kingdom-", "kingdon-", 1),
                "bad timestamp": good.replace("2026-03-02T10:00:00Z", "2026-13-02T10:00:00Z"),
                "secret": good.replace(lines[1], lines[1] + " " + FAKE_TOKEN) if cls != "claim" else good + "\n" + FAKE_TOKEN,
                "home path": good + "\n" + FAKE_HOME,
                "blank body line": lines[0] + "\n\n" + "\n".join(lines[1:]),
                "no body": lines[0],
            }
            for name, text in muts.items():
                self.assertTrue(qt.check_text(cls, text), f"{cls}: {name}")

    def test_secret_run_id_in_marker_fails(self):
        self.assertTrue(qt.check_text("claim", render("claim").replace("RUN1", FAKE_TOKEN)))

    def test_over_length_reason_fails(self):
        base = {"run": "R"}
        for cls, key, limit in (("release", "reason", 120), ("park", "reason", 120), ("milestone", "log", 80)):
            fields = {**base, key: "x" * limit}
            self.assertEqual(qt.check_text(cls, render(cls, fields)), [], cls)
            with self.assertRaises(qt.InputError):
                render(cls, {**base, key: "x" * (limit + 1)})
        with self.assertRaises(qt.InputError):
            render("milestone", {"run": "R", "log": "x", "pr": "y" * 161})

    def test_milestone_allows_at_most_four_keyed_lines(self):
        five = {"run": "R", "log": "x", "branch": "b", "base": "m", "sha": "abc", "pr": "#1", "status": "ok"}
        with self.assertRaises(qt.InputError):
            render("milestone", five)

    def test_park_resume_line_is_optional_and_strict(self):
        self.assertEqual(len(render("park", {"run": "R", "reason": "x"}).splitlines()), 2)
        bad = render("park").replace("Resume with /captain --resume RUN1", "Resume with /captain --resume bad id")
        self.assertTrue(qt.check_text("park", bad))

    def test_checkpoint_hash_last_line_and_size(self):
        good = render("checkpoint", body="Plan text")
        self.assertEqual(qt.check_text("checkpoint", good), [])
        self.assertTrue(qt.check_text("checkpoint", good.replace("Plan text", "Other text")))
        self.assertTrue(qt.check_text("checkpoint", good.replace("approve |", "approve or")))
        self.assertTrue(qt.check_text("checkpoint", good + "\ntrailing"))
        with self.assertRaises(qt.InputError):
            render("checkpoint", body=("y" * 1000 + "\n") * 31)

    def test_checkpoint_rejects_secrets_and_long_lines_without_hanging(self):
        for extra in (FAKE_TOKEN, FAKE_EMAIL, FAKE_HOME):
            with self.assertRaises(qt.InputError):
                render("checkpoint", body="note " + extra)
        marker = render("checkpoint", body="x").split("\n")[0]
        huge = marker + "\n" + "a=" * 600000 + "\n" + qt.CHECKPOINT_LAST_LINE
        violations = qt.check_text("checkpoint", huge)
        self.assertTrue(any("over 2000" in v for v in violations))

    def test_violations_never_echo_the_secret(self):
        text = render("release").replace("stepping aside", FAKE_TOKEN)
        self.assertNotIn(FAKE_TOKEN, "\n".join(qt.check_text("release", text)))

    def test_unknown_class_and_missing_fields_exit_2(self):
        with self.assertRaises(qt.InputError):
            qt.check_text("merge", "x")
        with self.assertRaises(qt.InputError):
            qt.render_text("claim", {}, "", NOWDT)
        self.assertEqual(run(["render", "--class", "merge", "--field", "run=R"])[0], 2)
        self.assertEqual(run(["render-check", "--class", "merge", "--text", "-"], stdin_text="x")[0], 2)
        self.assertEqual(run(["render", "--class", "claim", "--field", "run=R", "--field", "by=robot"])[0], 2)
        self.assertEqual(run(["render", "--class", "claim", "--field", "oops"])[0], 2)

    def test_cli_round_trip(self):
        code, text, _ = run(["render", "--class", "milestone", "--field", "run=RUN1", "--field", "log=PR opened",
                             "--now", NOW])
        self.assertEqual(code, 0)
        code, doc, _ = jrun(["render-check", "--class", "milestone", "--text", "-"], stdin_text=text)
        self.assertEqual((code, doc["ok"], doc["violations"]), (0, True, []))
        code, doc, _ = jrun(["render-check", "--class", "milestone", "--text", "-"], stdin_text=text + "\n@octocat")
        self.assertEqual((code, doc["ok"]), (1, False))
        self.assertTrue(doc["violations"])
        code, text, _ = run(["render", "--class", "checkpoint", "--field", "run=RUN1", "--field", "cp=3:cp2",
                             "--body-file", "-", "--now", NOW], stdin_text="the payload\n")
        self.assertEqual(code, 0)
        self.assertEqual(qt.check_text("checkpoint", text), [])


# --- parse-reply -----------------------------------------------------------------------------------------

class ParseReplyTests(unittest.TestCase):
    def reply(self, name, cp="12:cp1", approvers=(ME,), me=None):
        return qt.parse_reply(fx(name), "RUN1", cp, list(approvers), me)

    def test_each_decision(self):
        self.assertEqual(self.reply("reply_approve.json")["decision"], "approve")
        self.assertEqual(self.reply("reply_reject.json")["decision"], "reject")
        self.assertEqual(self.reply("reply_amend.json")["decision"], "amend")
        self.assertEqual(self.reply("reply_unclear.json")["decision"], "unclear")

    def test_words_and_urls(self):
        out = self.reply("reply_approve.json")
        self.assertEqual(out["words"], "Approve. Looks good")
        self.assertIsNone(out["reply_url"] if out["reply_url"] is None else None)
        self.assertEqual(out["checkpoint_url"], "https://example.invalid/c")
        self.assertFalse(out["stale"])

    def test_grammar_words(self):
        def decide(line):
            comments = [fx("reply_approve.json")[0], cm(line, "2026-03-02T09:05:00Z")]
            return qt.parse_reply(comments, "RUN1", "12:cp1", [ME])["decision"]
        for line, want in (("yes", "approve"), ("Approved!", "approve"), ("no", "reject"), ("stop", "reject"),
                           ("change the title", "amend"), ("not sure", "unclear"), ("noted", "unclear"),
                           ("\n\n  approve later", "approve"), ("looks fine to me", "unclear")):
            self.assertEqual(decide(line), want, line)

    def test_latest_decisive_reply_wins(self):
        self.assertEqual(self.reply("reply_approve_then_reject.json")["decision"], "reject")
        comments = fx("reply_approve.json") + [cm("hmm", "2026-03-02T09:10:00Z")]
        out = qt.parse_reply(comments, "RUN1", "12:cp1", [ME])
        self.assertEqual(out["decision"], "unclear")

    def test_edited_checkpoint_is_stale_and_unanswered(self):
        out = self.reply("reply_edited_checkpoint.json")
        self.assertEqual((out["decision"], out["stale"]), ("none", True))
        edited = fx("reply_approve.json")
        edited[0]["updatedAt"] = "2026-03-02T09:02:00Z"
        self.assertTrue(qt.parse_reply(edited, "RUN1", "12:cp1", [ME])["stale"])

    def test_other_cp_or_run_is_none(self):
        self.assertEqual(self.reply("reply_wrong_cp.json")["decision"], "none")
        self.assertEqual(self.reply("reply_approve.json", cp="12:cp2")["decision"], "none")
        self.assertEqual(qt.parse_reply(fx("reply_approve.json"), "RUN2", "12:cp1", [ME])["decision"], "none")

    def test_non_approver_reply_ignored(self):
        self.assertEqual(self.reply("reply_other_author.json")["decision"], "none")

    def test_marker_led_reply_ignored(self):
        comments = [fx("reply_approve.json")[0],
                    cm("<!-- kingdom-captain v1 kind=park run=X at=2026-03-02T09:05:00Z -->\napprove", "2026-03-02T09:05:00Z")]
        self.assertEqual(qt.parse_reply(comments, "RUN1", "12:cp1", [ME])["decision"], "none")

    def test_reply_before_the_checkpoint_is_ignored(self):
        comments = [cm("approve", "2026-03-02T08:00:00Z")] + fx("reply_unclear.json")
        self.assertEqual(qt.parse_reply(comments, "RUN1", "12:cp1", [ME])["decision"], "unclear")

    def test_checkpoint_poster_must_be_approver_or_me(self):
        comments = fx("reply_approve.json")
        comments[0]["author"] = {"login": "mallory"}
        self.assertEqual(qt.parse_reply(comments, "RUN1", "12:cp1", [ME])["decision"], "none")
        self.assertEqual(qt.parse_reply(comments, "RUN1", "12:cp1", [ME], "mallory")["decision"], "approve")

    def test_secret_in_reply_text_is_redacted(self):
        comments = [fx("reply_approve.json")[0], cm("approve " + FAKE_TOKEN, "2026-03-02T09:05:00Z")]
        out = qt.parse_reply(comments, "RUN1", "12:cp1", [ME])
        self.assertNotIn(FAKE_TOKEN, json.dumps(out))

    def test_no_comments_and_bad_input(self):
        self.assertEqual(qt.parse_reply([], "RUN1", "12:cp1", [ME])["decision"], "none")
        for args in (("bad id", "12:cp1", [ME]), ("RUN1", "12", [ME]), ("RUN1", "12:cp1", [])):
            with self.assertRaises(qt.InputError):
                qt.parse_reply([], *args)
        self.assertEqual(run(["parse-reply", "--comments", "-", "--run-id", "RUN1", "--cp", "12:cp1"],
                             stdin_text="[]")[0], 2)

    def test_cli(self):
        code, doc, _ = jrun(["parse-reply", "--comments", str(FIX / "reply_reject.json"), "--run-id", "RUN1", "--cp",
                             "12:cp1", "--approver", ME])
        self.assertEqual((code, doc["decision"]), (0, "reject"))


# --- state -----------------------------------------------------------------------------------------------

def queue_doc(numbers=(1, 3, 5)):
    return {"schema": "queue/v1", "queue": [{"number": n, "title": f"Issue {n}", "priority": "P1", "kind": "implement"}
                                            for n in numbers]}


class StateBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.patch = {}
        self.cfg_root = config_dir(self.tmp, self.patch)

    def adv(self, run_id, *argv):
        return run(["state-advance", "--run-id", run_id, "--now", NOW, *argv], config_root=self.cfg_root)

    def init(self, run_id="RUN-A", numbers=(1, 3, 5), *extra):
        return jrun(["state-init", "--queue", "-", "--run-id", run_id, "--now", NOW, *extra],
                    stdin_text=json.dumps(queue_doc(numbers)), config_root=self.cfg_root)

    def path(self, run_id="RUN-A"):
        return self.tmp / ".claude" / "state" / "captain" / f"{run_id}.json"

    def state(self, run_id="RUN-A"):
        return json.loads(self.path(run_id).read_text(encoding="utf-8"))

    def put(self, st, run_id=None):
        st = copy.deepcopy(st)
        if run_id:
            st["run_id"] = run_id
        st["caps_hash"] = qt.caps_hash(st["caps"])
        write(self.path(st["run_id"]), json.dumps(st, indent=2) + "\n")
        return st


class ReviewFixRoundTests(StateBase):
    """Review fix round: N1 (drive-gate reads frozen caps), N2 (checkpoint hash), N3 (late unclear), nit."""

    def gate(self, *argv, run_id="RUN-A"):
        return run(["drive-gate", "--phase", "issue", "--spent-usd", "0", "--started", "0", "--run-id", run_id, *argv],
                   config_root=self.cfg_root)

    def init_capped(self, ceiling="4", max_issues="2"):
        code, _, err = self.init("RUN-A", (1, 3, 5), "--ceiling-usd", ceiling, "--max-issues", max_issues)
        self.assertEqual(code, 0, err)

    def test_n1_gate_reads_caps_from_state(self):
        self.init_capped()
        code, out, _ = run(["drive-gate", "--phase", "issue", "--spent-usd", "4", "--started", "0", "--run-id", "RUN-A"],
                           config_root=self.cfg_root)
        self.assertEqual(code, 5)
        self.assertEqual(json.loads(out)["reason"], "ceiling")
        code, out, _ = run(["drive-gate", "--phase", "issue", "--spent-usd", "1", "--started", "2", "--run-id", "RUN-A"],
                           config_root=self.cfg_root)
        self.assertEqual((code, json.loads(out)["reason"]), (5, "queue-cap"))
        self.assertEqual(self.gate()[0], 0)

    def test_n1_argv_may_only_lower(self):
        self.init_capped()
        self.assertEqual(self.gate("--ceiling-usd", "3")[0], 0)
        self.assertEqual(self.gate("--ceiling-usd", "4")[0], 0)
        self.assertEqual(self.gate("--ceiling-usd", "5")[0], 2)
        self.assertEqual(self.gate("--ceiling-usd", "none")[0], 2)
        self.assertEqual(self.gate("--max-issues", "1")[0], 0)
        self.assertEqual(self.gate("--max-issues", "3")[0], 2)
        code, out, _ = run(["drive-gate", "--phase", "issue", "--spent-usd", "3.5", "--started", "0", "--run-id", "RUN-A",
                            "--ceiling-usd", "3"], config_root=self.cfg_root)
        self.assertEqual((code, json.loads(out)["reason"]), (5, "ceiling"))

    def test_n1_state_without_ceiling_accepts_a_lowering_argv_ceiling(self):
        self.init("RUN-A", (1,), "--max-issues", "2")
        self.assertEqual(self.gate()[0], 0)
        self.assertEqual(self.gate("--ceiling-usd", "2")[0], 0)

    def test_n1_tampered_caps_exit_3_and_missing_state_exit_3(self):
        self.init_capped()
        st = self.state()
        st["caps"]["ceiling_usd"] = 400
        write(self.path(), json.dumps(st, indent=2) + "\n")
        self.assertEqual(self.gate()[0], 3)
        self.assertEqual(self.gate(run_id="NO-SUCH-RUN")[0], 3)

    def test_n1_without_run_id_keeps_the_argv_contract(self):
        base = ["drive-gate", "--phase", "issue", "--spent-usd", "1", "--started", "0"]
        self.assertEqual(run(base + ["--ceiling-usd", "10", "--max-issues", "5"], config_root=self.cfg_root)[0], 0)
        self.assertEqual(run(base + ["--ceiling-usd", "10"], config_root=self.cfg_root)[0], 2)
        self.assertEqual(run(base + ["--max-issues", "5"], config_root=self.cfg_root)[0], 2)

    def test_n1_state_init_caps_the_ceiling_at_the_config_ceiling(self):
        self.patch.update({"budget.allowance_usd": 10})
        self.cfg_root = config_dir(self.tmp, self.patch)
        self.assertEqual(self.init("RUN-A", (1,), "--ceiling-usd", "9.5")[0], 2)
        self.assertEqual(self.init("RUN-A", (1,), "--ceiling-usd", "9")[0], 0)
        self.assertEqual(self.state()["caps"]["ceiling_usd"], 9)
        self.assertEqual(self.init("RUN-B", (1,), "--ceiling-usd", "2")[0], 0)
        self.assertEqual(self.state("RUN-B")["caps"]["ceiling_usd"], 2)
        self.assertEqual(self.init("RUN-C", (1,))[0], 0)
        self.assertEqual(self.state("RUN-C")["caps"]["ceiling_usd"], 9)

    def test_n1_state_init_without_config_ceiling_keeps_the_current_rule(self):
        self.assertEqual(self.init("RUN-A", (1,), "--ceiling-usd", "500")[0], 0)
        self.assertEqual(self.state()["caps"]["ceiling_usd"], 500)

    def checkpoint_comments(self, tamper=False):
        comments = fx("reply_approve.json")
        if tamper:
            comments[0]["body"] = comments[0]["body"].replace("Plan text", "Plan text, quietly changed")
        return comments

    def test_n2_body_changed_after_posting_is_stale_even_without_edit_flags(self):
        out = qt.parse_reply(self.checkpoint_comments(tamper=True), "RUN1", "12:cp1", [ME])
        self.assertEqual((out["decision"], out["stale"]), ("none", True))
        self.assertEqual(out["checkpoint_url"], "https://example.invalid/c")
        comments = self.checkpoint_comments(tamper=True)
        self.assertNotIn("includesCreatedEdit", comments[0])
        self.assertNotIn("updatedAt", comments[0])
        self.assertEqual(qt.parse_reply(comments, "RUN1", "12:cp1", [ME])["decision"], "none")

    def test_n2_untampered_checkpoint_hash_is_accepted_including_crlf_and_trailing_newline(self):
        text = qt.render_text("checkpoint", {"run": "RUN1", "cp": "12:cp1"}, "Plan text", NOWDT)
        for body in (text, text + "\n", text.replace("\n", "\r\n")):
            comments = [cm(body, "2026-03-02T09:00:00Z"), cm("approve", "2026-03-02T09:05:00Z")]
            out = qt.parse_reply(comments, "RUN1", "12:cp1", [ME])
            self.assertEqual((out["decision"], out["stale"]), ("approve", False))

    def test_n3_unclear_after_the_last_decisive_reply_downgrades(self):
        comments = fx("reply_approve.json") + [cm("hmm", "2026-03-02T09:10:00Z")]
        self.assertEqual(qt.parse_reply(comments, "RUN1", "12:cp1", [ME])["decision"], "unclear")
        comments = fx("reply_approve.json") + [cm("hmm", "2026-03-02T09:10:00Z"), cm("approve", "2026-03-02T09:20:00Z")]
        self.assertEqual(qt.parse_reply(comments, "RUN1", "12:cp1", [ME])["decision"], "approve")

    def test_nit_zero_spend_without_item_is_rejected(self):
        self.init()
        for flag in ("--spend-usd", "--pr", "--set-issue"):
            code, _, err = self.adv("RUN-A", flag, "0")
            self.assertEqual(code, 2, flag)
            self.assertIn("item options need --item", err)

    def test_nit_heartbeat_help_says_advisory(self):
        action = next(a for a in qt.build_parser()._subparsers._group_actions[0].choices["state-advance"]._actions
                      if "--heartbeat" in a.option_strings)
        self.assertIn("advisory", action.help)

    def test_n7_class_a_operations_are_prohibited_and_consent_classes_are_exactly_the_five(self):
        self.assertEqual(set(qt.CONSENT_CLASSES), {"claim", "release", "park", "milestone", "checkpoint"})
        self.assertEqual(len(qt.CONSENT_CLASSES), 5)
        for cls in ("merge", "deploy", "release-cut", "deploy-dispatch", "post-merge-closure", "cleanup", "reply",
                    "execution-log"):
            self.assertNotIn(cls, qt.CONSENT_CLASSES)
            with self.assertRaises(qt.InputError):
                qt.render_text(cls, {"run": "R"}, "", NOWDT)


class StateInitTests(StateBase):
    def test_init_creates_a_valid_file_at_the_expected_path(self):
        code, doc, _ = self.init()
        self.assertEqual(code, 0)
        self.assertEqual(doc["path"], ".claude/state/captain/RUN-A.json")
        st = self.state()
        self.assertEqual(qt.validate_state(st), [])
        self.assertEqual(st["schema"], "captain-state/v1")
        self.assertEqual((st["mode"], st["kind"], st["status"]), ("supervised", "queue", "active"))
        self.assertEqual([i["key"] for i in st["items"]], ["#1", "#3", "#5"])
        self.assertEqual(st["caps"], {"max_issues": 5, "ceiling_usd": None, "repoll_minutes": 15, "max_repolls": 8})
        self.assertEqual(st["caps_hash"], qt.caps_hash(st["caps"]))
        self.assertEqual(st["spend"]["since"], NOW)

    def test_state_file_is_lf_only(self):
        self.init()
        self.assertNotIn(b"\r", self.path().read_bytes())

    def test_generated_run_id_shape(self):
        code, doc, _ = jrun(["state-init", "--queue", "-", "--now", NOW], stdin_text=json.dumps(queue_doc()),
                            config_root=self.cfg_root)
        self.assertEqual(code, 0)
        self.assertRegex(doc["run_id"], r"^20260302T1000Z-[0-9a-f]{4}$")

    def test_second_init_with_the_same_id_is_a_conflict(self):
        self.init()
        self.assertEqual(self.init()[0], 4)

    def test_queue_is_truncated_to_max_issues_and_remainder_listed(self):
        code, doc, _ = self.init("RUN-B", (1, 2, 3, 4), "--max-issues", "2")
        self.assertEqual((code, doc["items"], doc["not_driven"]), (0, 2, [3, 4]))
        self.assertEqual(self.state("RUN-B")["caps"]["max_issues"], 2)

    def test_caps_can_only_lower(self):
        self.assertEqual(self.init("RUN-C", (1,), "--max-issues", "6")[0], 2)
        self.assertEqual(self.init("RUN-C", (1,), "--max-issues", "0")[0], 2)
        self.assertFalse(self.path("RUN-C").exists())

    def test_ceiling_recorded_and_validated(self):
        self.assertEqual(self.init("RUN-D", (1,), "--ceiling-usd", "2.5")[0], 0)
        self.assertEqual(self.state("RUN-D")["caps"]["ceiling_usd"], 2.5)
        self.assertEqual(self.init("RUN-E", (1,), "--ceiling-usd", "0")[0], 2)
        self.assertEqual(self.init("RUN-E", (1,), "--ceiling-usd", "abc")[0], 2)

    def test_plan_run_from_chain_and_mismatch(self):
        chain = qt.chain_plan(fx("plan_tasks_linear.json"), None)
        code, doc, _ = jrun(["state-init", "--queue", "-", "--plan", "9", "--run-id", "RUN-P", "--now", NOW],
                            stdin_text=json.dumps(chain), config_root=self.cfg_root)
        self.assertEqual(code, 0)
        st = self.state("RUN-P")
        self.assertEqual((st["kind"], st["plan_issue"]), ("plan", 9))
        self.assertEqual([i["key"] for i in st["items"]], ["T1", "T2", "T3"])
        self.assertEqual(st["items"][0]["number"], 12)
        self.assertEqual(self.init("RUN-Q", (1,), "--plan", "9")[0], 2)
        code, _, _ = jrun(["state-init", "--queue", "-", "--run-id", "RUN-R", "--now", NOW],
                          stdin_text=json.dumps(chain), config_root=self.cfg_root)
        self.assertEqual(code, 2)

    def test_oversized_state_is_rejected(self):
        steps = [{"task": f"T{i}", "issue": None, "title": "x" * 100, "kind": "implement", "prio": "P1"}
                 for i in range(1, 3000)]
        code, _, _ = jrun(["state-init", "--queue", "-", "--plan", "9", "--run-id", "RUN-S", "--now", NOW],
                          stdin_text=json.dumps({"schema": "chain/v1", "steps": steps}), config_root=self.cfg_root)
        self.assertEqual(code, 3)
        self.assertFalse(self.path("RUN-S").exists())

    def test_oversized_file_is_unreadable(self):
        self.init()
        write(self.path(), " " * (qt.MAX_STATE_BYTES + 10))
        self.assertEqual(run(["state-show", "--run-id", "RUN-A"], config_root=self.cfg_root)[0], 3)

    def test_title_is_redacted_and_capped(self):
        doc = queue_doc((1,))
        doc["queue"][0]["title"] = "t " + FAKE_TOKEN + " " + "x" * 300
        code, _, _ = jrun(["state-init", "--queue", "-", "--run-id", "RUN-T", "--now", NOW], stdin_text=json.dumps(doc),
                          config_root=self.cfg_root)
        self.assertEqual(code, 0)
        title = self.state("RUN-T")["items"][0]["title"]
        self.assertLessEqual(len(title), 120)
        self.assertNotIn(FAKE_TOKEN, title)


class StateTransitionTests(StateBase):
    def golden(self):
        return fx("state_v1_golden.json")

    def test_golden_is_valid(self):
        self.assertEqual(qt.validate_state(self.golden()), [])
        self.assertEqual(qt.caps_hash(self.golden()["caps"]), self.golden()["caps_hash"])

    def test_every_item_transition_pair(self):
        for src in qt.ITEM_STATUSES:
            for dst in qt.ITEM_STATUSES:
                st = self.golden()
                st["items"][0]["status"] = src
                opts = {"item": "#1", "status": dst}
                if dst in qt.ITEM_TRANSITIONS.get(src, ()):
                    new = qt.apply_advance(st, opts, NOWDT)
                    self.assertEqual(new["items"][0]["status"], dst)
                else:
                    with self.assertRaises(qt.TransitionError, msg=f"{src}->{dst}"):
                        qt.apply_advance(st, opts, NOWDT)

    def test_every_run_transition_pair(self):
        for src in qt.RUN_STATUSES:
            for dst in qt.RUN_STATUSES:
                st = self.golden()
                st["status"] = src
                if dst in qt.RUN_TRANSITIONS.get(src, ()):
                    self.assertEqual(qt.apply_advance(st, {"run_status": dst}, NOWDT)["status"], dst)
                else:
                    with self.assertRaises(qt.TransitionError, msg=f"{src}->{dst}"):
                        qt.apply_advance(st, {"run_status": dst}, NOWDT)

    def test_terminal_sets_are_consistent(self):
        self.assertEqual(set(qt.ITEM_STATUSES) - set(qt.ITEM_TRANSITIONS), set(qt.TERMINAL_ITEM_STATUSES))
        self.assertEqual(set(qt.RUN_STATUSES) - set(qt.RUN_TRANSITIONS), {"stopped", "done", "ceiling-stop", "refused"})
        for src, dsts in list(qt.ITEM_TRANSITIONS.items()) + list(qt.RUN_TRANSITIONS.items()):
            self.assertNotIn(src, dsts)

    def test_parking_an_item_with_a_branch_fails(self):
        st = self.golden()
        st["items"][0].update(status="claimed", branch="feat/1-x")
        with self.assertRaises(qt.TransitionError):
            qt.apply_advance(st, {"item": "#1", "status": "parked"}, NOWDT)
        st["items"][0].update(branch=None)
        with self.assertRaises(qt.TransitionError):  # branch set in the same call as the park
            qt.apply_advance(st, {"item": "#1", "status": "parked", "branch": "feat/1-x"}, NOWDT)
        self.assertEqual(qt.apply_advance(st, {"item": "#1", "status": "parked", "park_reason": "waiting"}, NOWDT)
                         ["items"][0]["status"], "parked")

    def test_cli_illegal_transition_exit_4_and_file_untouched(self):
        self.init()
        before = self.path().read_bytes()
        self.assertEqual(self.adv("RUN-A", "--item", "#1", "--status", "pr-open")[0], 4)
        self.assertEqual(self.adv("RUN-A", "--run-status", "done", "--item", "#1", "--status", "done")[0], 4)
        self.assertEqual(self.path().read_bytes(), before)

    def test_cli_walk_through_an_item(self):
        self.init()
        for argv in (["--status", "claimed"], ["--status", "planning"], ["--status", "awaiting-plan",
                     "--checkpoint-id", "12:cp1", "--checkpoint-url", "https://example.invalid/c"],
                     ["--status", "implementing", "--branch", "feat/1-x", "--base", "main", "--clear-checkpoint"],
                     ["--status", "reviewing"], ["--status", "awaiting-pr"],
                     ["--status", "pr-open", "--pr", "14", "--spend-usd", "1.25", "--retro", "due"]):
            code, _, err = self.adv("RUN-A", "--item", "#1", *argv)
            self.assertEqual(code, 0, err)
        item = self.state()["items"][0]
        self.assertEqual((item["status"], item["branch"], item["base"], item["pr"], item["retro"]),
                         ("pr-open", "feat/1-x", "main", 14, "due"))
        self.assertIsNone(item["checkpoint"])
        self.assertEqual(self.state()["spend"]["issue_costs"], [1.25])
        self.assertEqual(self.adv("RUN-A", "--item", "#1", "--spend-usd", "2")[0], 0)
        self.assertEqual(self.state()["spend"]["issue_costs"], [2])

    def test_cli_bad_options(self):
        self.init()
        for argv in (["--item", "#99", "--status", "claimed"], ["--status", "claimed"], ["--item", "#1", "--branch", "bad branch"],
                     ["--item", "#1", "--pr", "0"], ["--item", "#1", "--spend-usd", "-1"],
                     ["--item", "#1", "--resume-at", "soon"], ["--run-status", "nonsense"]):
            self.assertIn(self.adv("RUN-A", *argv)[0], (2, 4), argv)
        self.assertEqual(self.adv("RUN-A", "--item", "#1", "--retro", "maybe")[0], 2)

    def test_approvals_are_recorded_redacted(self):
        self.init()
        code, _, _ = self.adv("RUN-A", "--approval-id", "Q1", "--approval-scope", "claim", "--approval-words",
                              "yes, " + FAKE_TOKEN)
        self.assertEqual(code, 0)
        ap = self.state()["approvals"][0]
        self.assertEqual((ap["id"], ap["scope"], ap["at"]), ("Q1", "claim", NOW))
        self.assertNotIn(FAKE_TOKEN, ap["words"])

    def test_incomplete_or_invisible_approvals_are_rejected_without_recording(self):
        self.init()
        ok = {"--approval-id": "Q1", "--approval-scope": "claim", "--approval-words": "yes"}
        cases = [["--approval-id", "Q1"], ["--approval-id", "Q1", "--approval-words", "  "],
                 ["--approval-words", "yes"], ["--approval-id", "Q1", "--approval-words", "yes"],
                 ["--approval-id", "Q1", "--approval-scope", "", "--approval-words", "yes"],
                 ["--approval-id", "Q1", "--approval-scope", "   ", "--approval-words", "yes"],
                 ["--approval-id", "", "--approval-scope", "claim", "--approval-words", "yes"]]
        for flag in ok:
            for bad in ("\u200b", "\x07", "\n", "\n\r\n", "\x00\x01"):
                cases.append([x for k, v in ok.items() for x in (k, bad if k == flag else v)])
        for args in cases:
            with self.subTest(args=args):
                self.assertEqual(self.adv("RUN-A", *args)[0], 2)
                self.assertEqual(self.state()["approvals"], [])

    def test_summary_reports_unmeasured_spend(self):
        self.init()
        out = self.adv_show()
        self.assertEqual(out["spend_status"], "unmeasured")
        self.assertEqual(self.adv("RUN-A", "--item", "#1", "--spend-usd", "1.5")[0], 0)
        self.assertEqual(self.adv_show()["spend_status"], "measured")

    def test_summary_measured_with_only_last_usd(self):
        self.init()
        self.assertEqual(self.adv_show()["spend_status"], "unmeasured")
        self.assertEqual(self.adv("RUN-A", "--last-usd", "2.5")[0], 0)
        self.assertEqual(self.adv_show()["spend_status"], "measured")

    def test_state_init_rejects_approval_flags(self):
        code, _, _ = run(["state-init", "--queue", "-", "--run-id", "RUN-X", "--now", NOW, "--approval-id", "x"],
                         stdin_text=json.dumps(queue_doc((1,))), config_root=self.cfg_root)
        self.assertEqual(code, 2)

    def adv_status(self, *argv):
        code, out, err = jrun(["state-advance", "--run-id", "RUN-A", "--now", NOW, *argv], config_root=self.cfg_root)
        self.assertEqual(code, 0, err)
        return out

    def drive(self, *keys):
        for key in keys:
            self.adv_status("--item", key, "--status", "claimed")

    def test_state_advance_emits_spend_status(self):
        self.init()
        self.assertEqual(self.adv_status("--heartbeat")["spend_status"], "unmeasured")
        out = self.adv_status("--item", "#1", "--spend-usd", "1.5")
        self.assertEqual((out["spend_status"], out["unmeasured_items"]), ("measured", []))

    def test_summary_partial_measured_then_unmeasured(self):
        self.init()
        self.drive("#1", "#3")
        self.adv_status("--item", "#1", "--spend-usd", "1.5")
        out = self.adv_show()
        self.assertEqual((out["spend_status"], out["unmeasured_items"]), ("partial", ["#3"]))

    def test_summary_partial_unmeasured_then_measured(self):
        self.init()
        self.drive("#1", "#3")
        self.adv_status("--item", "#3", "--spend-usd", "2")
        out = self.adv_show()
        self.assertEqual((out["spend_status"], out["unmeasured_items"]), ("partial", ["#1"]))

    def test_summary_stale_last_usd_with_null_driven_item_is_partial(self):
        self.init()
        self.drive("#1")
        self.adv_status("--last-usd", "2.5")
        out = self.adv_show()
        self.assertEqual((out["spend_status"], out["unmeasured_items"]), ("partial", ["#1"]))

    def test_summary_all_driven_measured(self):
        self.init()
        self.drive("#1", "#3")
        self.adv_status("--item", "#1", "--spend-usd", "1")
        self.adv_status("--item", "#3", "--spend-usd", "1")
        self.assertEqual(self.adv_show()["spend_status"], "measured")

    def adv_show(self):
        code, out, err = jrun(["state-show", "--run-id", "RUN-A", "--summary"], config_root=self.cfg_root)
        self.assertEqual(code, 0, err)
        return out

    def test_validate_approval_rejects_invisible_text_directly(self):
        for bad in ("", "  ", "\u200b", "\x07"):
            for i in range(3):
                args = ["Q1", "claim", "yes"]
                args[i] = bad
                with self.subTest(args=args):
                    with self.assertRaises(qt.InputError):
                        qt.validate_approval(*args)
        qt.validate_approval("Q1", "claim", "yes")
        qt.validate_approval(None, None, None)

    def test_persisted_bad_approvals_are_invalid(self):
        good = {"id": "Q1", "scope": "claim", "words": "yes", "at": NOW}
        for key in ("id", "scope", "words"):
            for bad in ("", "  ", "\u200b", "\x07"):
                with self.subTest(key=key, bad=bad):
                    state = self.golden()
                    state["approvals"] = [dict(good, **{key: bad})]
                    self.assertIn("approvals are malformed", qt.validate_state(state))
        state = self.golden()
        state["approvals"] = [good]
        self.assertNotIn("approvals are malformed", qt.validate_state(state))

    def test_reading_an_old_state_with_empty_words_is_malformed(self):
        self.init()
        st = self.state()
        st["approvals"] = [{"id": "Q1", "scope": "claim", "words": "", "at": NOW}]
        self.assertIn("approvals are malformed", qt.validate_state(st))

    def test_set_issue_and_last_usd(self):
        self.init()
        self.assertEqual(self.adv("RUN-A", "--item", "#1", "--set-issue", "44", "--last-usd", "3.5")[0], 0)
        st = self.state()
        self.assertEqual((st["items"][0]["number"], st["spend"]["last_usd"]), (44, 3.5))

    def test_every_advance_touches_updated_at(self):
        self.init()
        code, _, _ = run(["state-advance", "--run-id", "RUN-A", "--heartbeat", "--now", "2026-03-02T11:00:00Z"],
                         config_root=self.cfg_root)
        self.assertEqual(code, 0)
        self.assertEqual(self.state()["updated_at"], "2026-03-02T11:00:00Z")

    def test_finished_run_cannot_wait_or_change_status(self):
        self.init()
        self.assertEqual(self.adv("RUN-A", "--run-status", "done")[0], 0)
        self.assertEqual(self.adv("RUN-A", "--run-status", "active")[0], 4)
        self.assertEqual(self.adv("RUN-A", "--wait-seconds", "1")[0], 4)


class StateIntegrityTests(StateBase):
    def test_hand_edited_caps_exit_3(self):
        self.init()
        st = self.state()
        st["caps"]["max_issues"] = 25
        write(self.path(), json.dumps(st))
        for argv in (["state-show", "--run-id", "RUN-A"], ["state-advance", "--run-id", "RUN-A", "--heartbeat"]):
            code, _, err = run(argv, config_root=self.cfg_root)
            self.assertEqual(code, 3)
            self.assertIn("caps changed in-run", err)
        st = self.state()
        st["caps"]["ceiling_usd"] = 999
        write(self.path(), json.dumps(st))
        self.assertEqual(run(["state-show", "--run-id", "RUN-A"], config_root=self.cfg_root)[0], 3)

    def test_no_advance_path_can_change_caps(self):
        self.init()
        before = self.state()["caps"]
        self.adv("RUN-A", "--item", "#1", "--status", "claimed", "--wait-seconds", "5", "--last-usd", "1")
        self.assertEqual(self.state()["caps"], before)
        self.assertNotIn("max_issues", qt.build_parser().parse_args(
            ["state-advance", "--run-id", "x"]).__dict__)

    def test_waits_beyond_max_repolls_exit_5_and_write_nothing(self):
        self.patch["captain.max_repolls"] = 2
        config_dir(self.tmp, self.patch)
        self.init()
        self.assertEqual(self.adv("RUN-A", "--wait-seconds", "540")[0], 0)
        self.assertEqual(self.adv("RUN-A", "--wait-seconds", "540")[0], 0)
        before = self.path().read_bytes()
        self.assertEqual(self.adv("RUN-A", "--wait-seconds", "540")[0], 5)
        self.assertEqual(self.path().read_bytes(), before)
        self.assertEqual(self.state()["waits"], {"count": 2, "seconds": 1080})

    def test_zero_max_repolls_means_never_wait(self):
        self.patch["captain.max_repolls"] = 0
        config_dir(self.tmp, self.patch)
        self.init()
        self.assertEqual(self.adv("RUN-A", "--wait-seconds", "1")[0], 5)

    def test_waits_count_above_cap_in_a_file_is_invalid(self):
        self.init()
        st = self.state()
        st["waits"]["count"] = 99
        self.put(st)
        self.assertEqual(run(["state-show", "--run-id", "RUN-A"], config_root=self.cfg_root)[0], 3)

    def test_branch_on_parked_item_in_a_file_is_invalid(self):
        self.init()
        st = self.state()
        st["items"][0].update(status="parked", branch="feat/1-x")
        self.put(st)
        self.assertEqual(run(["state-show", "--run-id", "RUN-A"], config_root=self.cfg_root)[0], 3)

    def test_schema_violations_exit_3(self):
        self.init()
        good = self.state()
        mutations = [lambda s: s.pop("approvals"), lambda s: s.update(extra=1), lambda s: s.update(mode="x"),
                     lambda s: s["items"][0].update(status="nope"), lambda s: s["items"][0].update(number=True),
                     lambda s: s["items"][0].pop("retro"), lambda s: s["items"].append(copy.deepcopy(s["items"][0])),
                     lambda s: s.update(updated_at="never"), lambda s: s["waits"].update(count=True),
                     lambda s: s["caps"].update(max_issues=True), lambda s: s["spend"].update(issue_costs=[True]),
                     lambda s: s.update(schema="captain-state/v2")]
        for i, mut in enumerate(mutations):
            st = copy.deepcopy(good)
            mut(st)
            if isinstance(st.get("caps"), dict) and set(st["caps"]) == set(qt.CAPS_KEYS):
                st["caps_hash"] = qt.caps_hash(st["caps"])
            write(self.path(), json.dumps(st))
            self.assertEqual(run(["state-show", "--run-id", "RUN-A"], config_root=self.cfg_root)[0], 3, i)

    def test_unreadable_and_missing_state_exit_3(self):
        self.assertEqual(run(["state-show", "--run-id", "RUN-A"], config_root=self.cfg_root)[0], 3)
        write(self.path(), "{nope")
        self.assertEqual(run(["state-show", "--run-id", "RUN-A"], config_root=self.cfg_root)[0], 3)

    def test_run_id_must_match_file_name(self):
        self.init()
        st = self.state()
        st["run_id"] = "RUN-OTHER"
        write(self.path(), json.dumps(st))
        self.assertEqual(run(["state-show", "--run-id", "RUN-A"], config_root=self.cfg_root)[0], 3)

    def test_show_and_summary(self):
        self.init()
        code, doc, _ = jrun(["state-show", "--run-id", "RUN-A"], config_root=self.cfg_root)
        self.assertEqual((code, doc["schema"]), (0, "captain-state/v1"))
        code, doc, _ = jrun(["state-show", "--run-id", "RUN-A", "--summary"], config_root=self.cfg_root)
        self.assertEqual(doc["counts"], {"queued": 3})
        self.assertEqual(set(doc["items"][0]), {"key", "number", "status", "branch", "pr"})

    def test_bad_run_ids_exit_2_and_write_nothing(self):
        for rid in ("../x", "..", "a/b", "a\\b", ".", "", "x" * 81, "sp ace"):
            self.assertEqual(run(["state-init", "--queue", "-", "--run-id", rid, "--now", NOW],
                                 stdin_text=json.dumps(queue_doc()), config_root=self.cfg_root)[0], 2, rid)
            self.assertEqual(run(["state-show", "--run-id", rid], config_root=self.cfg_root)[0], 2, rid)
            self.assertEqual(self.adv(rid, "--heartbeat")[0], 2, rid)
        self.assertFalse((self.tmp / ".claude").exists())
        self.assertEqual([p.name for p in self.tmp.iterdir()], ["kingdom.config.json"])

    def test_symlinked_state_file_escaping_the_directory(self):
        self.init()
        outside = self.tmp / "outside.json"
        write(outside, self.path().read_text(encoding="utf-8"))
        link = self.path("RUN-X")
        try:
            os.symlink(outside, link)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this host")
        before = outside.read_bytes()
        self.assertEqual(self.adv("RUN-X", "--heartbeat")[0], 2)
        self.assertEqual(run(["state-show", "--run-id", "RUN-X"], config_root=self.cfg_root)[0], 2)
        self.assertEqual(outside.read_bytes(), before)

    def test_symlinked_state_directory_escaping_the_root(self):
        outer = tempfile.TemporaryDirectory()
        self.addCleanup(outer.cleanup)
        target = Path(outer.name) / "elsewhere"
        target.mkdir()
        (self.tmp / ".claude" / "state").mkdir(parents=True)
        try:
            os.symlink(target, self.tmp / ".claude" / "state" / "captain", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this host")
        self.assertEqual(self.init()[0], 2)
        self.assertEqual(list(target.iterdir()), [])

    def test_atomic_write_leaves_no_temp_or_lock_files(self):
        self.init()
        self.adv("RUN-A", "--item", "#1", "--status", "claimed")
        self.adv("RUN-A", "--item", "#1", "--status", "bogus")
        self.assertEqual(sorted(p.name for p in self.path().parent.iterdir()), ["RUN-A.json"])

    def test_lock_conflict_exit_4_and_stale_lock_is_taken_over(self):
        self.init()
        lock = self.path().with_name("RUN-A.json.lock")
        lock.write_text("", encoding="utf-8")
        self.assertEqual(self.adv("RUN-A", "--heartbeat")[0], 4)
        old = lock.stat().st_mtime - qt.LOCK_STALE_SECONDS - 10
        os.utime(lock, (old, old))
        self.assertEqual(self.adv("RUN-A", "--heartbeat")[0], 0)
        self.assertFalse(lock.exists())

    def test_failed_write_keeps_the_previous_file(self):
        self.init()
        before = self.path().read_bytes()
        with mock.patch.object(qt.os, "replace", side_effect=OSError("disk full")):
            self.assertEqual(self.adv("RUN-A", "--heartbeat")[0], 2)
        self.assertEqual(self.path().read_bytes(), before)
        self.assertEqual(sorted(p.name for p in self.path().parent.iterdir()), ["RUN-A.json"])

    def test_gitignore_keeps_state_untracked(self):
        lines = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
        self.assertIn(".claude/state/", [ln.strip() for ln in lines])


class ReentryTests(StateBase):
    def seed(self, run_id, status, updated, mode="supervised"):
        st = fx("state_v1_golden.json")
        st.update(status=status, updated_at=updated, mode=mode)
        self.put(st, run_id)

    def reentry(self, *argv):
        return jrun(["state-reentry", "--now", NOW, *argv], config_root=self.cfg_root)

    def test_new_when_nothing_exists(self):
        code, doc, _ = self.reentry()
        self.assertEqual((code, doc["decision"], doc["run_id"]), (0, "new", None))

    def test_new_when_only_finished_runs_exist(self):
        self.seed("R-DONE", "done", NOW)
        self.seed("R-STOP", "ceiling-stop", NOW)
        self.assertEqual(self.reentry()[1]["decision"], "new")

    def test_recent_active_run_is_refused(self):
        self.seed("R-LIVE", "active", "2026-03-02T09:30:00Z")
        code, doc, _ = self.reentry()
        self.assertEqual((code, doc["decision"], doc["run_id"]), (7, "refuse", "R-LIVE"))
        self.assertTrue(doc["reasons"])

    def test_window_boundary(self):
        edge = qt.iso_z(NOWDT - timedelta(minutes=qt.ORPHAN_MINUTES))
        self.seed("R-EDGE", "active", edge)
        self.assertEqual(self.reentry()[0], 7)
        self.seed("R-EDGE", "active", qt.iso_z(NOWDT - timedelta(minutes=qt.ORPHAN_MINUTES, seconds=1)))
        self.assertEqual(self.reentry()[1]["decision"], "orphaned")

    def test_old_active_run_is_orphaned_newest_reported(self):
        self.seed("R-OLD1", "active", "2026-03-02T05:00:00Z")
        self.seed("R-OLD2", "active", "2026-03-02T06:00:00Z")
        code, doc, _ = self.reentry()
        self.assertEqual((code, doc["decision"], doc["run_id"]), (0, "orphaned", "R-OLD2"))

    def test_resume_a_paused_run(self):
        self.seed("R-PAUSE", "paused", "2026-03-02T09:59:00Z")
        code, doc, _ = self.reentry("--resume", "R-PAUSE")
        self.assertEqual((code, doc["decision"], doc["run_id"]), (0, "resume", "R-PAUSE"))

    def test_resume_an_orphaned_active_run_but_not_a_live_one(self):
        self.seed("R-OLD", "active", "2026-03-02T05:00:00Z")
        self.assertEqual(self.reentry("--resume", "R-OLD")[1]["decision"], "resume")
        self.seed("R-LIVE", "active", "2026-03-02T09:59:00Z")
        self.assertEqual(self.reentry("--resume", "R-LIVE")[0], 7)

    def test_resume_refused_while_another_run_is_live(self):
        self.seed("R-PAUSE", "paused", "2026-03-02T09:00:00Z")
        self.seed("R-LIVE", "active", "2026-03-02T09:59:00Z")
        self.assertEqual(self.reentry("--resume", "R-PAUSE")[0], 7)

    def test_terminal_runs_are_not_resumable(self):
        for status in ("done", "stopped", "ceiling-stop", "refused"):
            self.seed("R-T", status, NOW)
            code, doc, _ = self.reentry("--resume", "R-T")
            self.assertEqual((code, doc["decision"]), (7, "refuse"), status)

    def test_resume_of_a_missing_run_exit_3(self):
        self.assertEqual(self.reentry("--resume", "R-NONE")[0], 3)

    def test_unreadable_state_files_are_warned_not_fatal(self):
        write(self.path("R-BAD"), "{nope")
        code, doc, _ = self.reentry()
        self.assertEqual((code, doc["decision"]), (0, "new"))
        self.assertEqual(len(doc["warnings"]), 1)

    def test_a_started_run_blocks_a_second_fresh_start(self):
        self.init()
        code, _, _ = run(["state-reentry", "--now", "2026-03-02T10:30:00Z"], config_root=self.cfg_root)
        self.assertEqual(code, 7)

    def put_legion(self, run_id, status, updated, raw=None):
        d = Path(self.cfg_root) / ".claude" / "state" / "legion"
        d.mkdir(parents=True, exist_ok=True)
        text = raw if raw is not None else json.dumps({"run_id": run_id, "status": status, "updated_at": updated})
        write(d / f"{run_id}.json", text)

    def test_recent_active_legion_run_refuses_a_fresh_start(self):
        self.put_legion("L-LIVE", "active", "2026-03-02T09:30:00Z")
        code, doc, _ = self.reentry()
        self.assertEqual((code, doc["decision"]), (7, "refuse"))
        self.assertIn("a Legion run is active: L-LIVE", doc["reasons"][0])

    def test_recent_active_legion_run_refuses_resume_too(self):
        self.seed("R-PAUSE", "paused", "2026-03-02T09:00:00Z")
        self.put_legion("L-LIVE", "active", "2026-03-02T09:59:00Z")
        code, doc, _ = self.reentry("--resume", "R-PAUSE")
        self.assertEqual((code, doc["decision"], doc["run_id"]), (7, "refuse", "R-PAUSE"))

    def test_legion_window_boundary_and_non_active_runs_do_not_refuse(self):
        self.put_legion("L-OLD", "active", qt.iso_z(NOWDT - timedelta(minutes=qt.ORPHAN_MINUTES, seconds=1)))
        self.assertEqual(self.reentry()[0], 0)
        self.put_legion("L-OLD", "active", qt.iso_z(NOWDT - timedelta(minutes=qt.ORPHAN_MINUTES)))
        self.assertEqual(self.reentry()[0], 7)
        for status in ("paused", "wave-stop", "complete", "stopped", "ceiling-stop"):
            self.put_legion("L-OLD", status, NOW)
            self.assertEqual(self.reentry()[1]["decision"], "new", status)

    def test_unreadable_legion_state_is_warned_not_fatal(self):
        self.put_legion("L-BAD", "x", "x", raw="{nope")
        code, doc, _ = self.reentry()
        self.assertEqual((code, doc["decision"]), (0, "new"))
        self.assertEqual(len(doc["warnings"]), 1)
        self.assertIn("legion", doc["warnings"][0])

    def test_legion_check_is_documented_in_skill_and_interface(self):
        skill = read(SKILL)
        flat = re.sub(r"\s+", " ", skill)
        self.assertRegex(flat, r"state-reentry.{0,40}through \*\*inspect\*\*")
        self.assertIn("Legion run, is `active`", flat)
        qi = read(CTX / "queue-interface.md")
        self.assertIn("refuse while a Legion run is `active`", qi)
        self.assertIn("a Legion run is active: <run-id>", qi)
        self.assertIn(".claude/state/legion/", read(CTX / "state-and-resume.md"))


# --- wait ------------------------------------------------------------------------------------------------

class WaitTests(unittest.TestCase):
    def test_zero_returns_instantly(self):
        with mock.patch.object(qt.time, "sleep") as sleep:
            code, doc, _ = jrun(["wait", "--seconds", "0"])
        self.assertEqual((code, doc), (0, {"slept": 0}))
        sleep.assert_not_called()

    def test_over_cap_is_clamped(self):
        with mock.patch.object(qt.time, "sleep") as sleep:
            code, doc, _ = jrun(["wait", "--seconds", "9999"])
        self.assertEqual((code, doc["slept"]), (0, 600))
        sleep.assert_called_once_with(600)

    def test_negative_is_clamped_to_zero(self):
        with mock.patch.object(qt.time, "sleep") as sleep:
            self.assertEqual(jrun(["wait", "--seconds", "-5"])[1]["slept"], 0)
        sleep.assert_not_called()

    def test_non_integer_exit_2(self):
        self.assertEqual(run(["wait", "--seconds", "x"])[0], 2)


# --- frozen interface and shared helpers -----------------------------------------------------------------

class FrozenInterfaceTests(unittest.TestCase):
    def test_queue_v1_output_keys(self):
        out = select(None, doc=fx("issues_basic.json"))
        self.assertEqual(set(out), {"schema", "me", "queue", "skipped", "stale_claims", "unresolved_blockers",
                                    "truncated_possible", "warnings", "counts"})
        self.assertEqual(set(out["queue"][0]), {"number", "title", "priority", "rank", "created_at", "kind",
                                                "kind_reason", "claim", "blocked_by"})
        self.assertEqual(set(out["skipped"][0]), {"number", "title", "reasons"})
        self.assertEqual(set(out["counts"]), {"input", "queue", "skipped"})
        stale = select([issue(1, comments=[cm(claim_body("R0", "2026-03-01T08:00:00Z"), "2026-03-01T08:00:00Z")])])
        self.assertEqual(set(stale["stale_claims"][0]), {"number", "holder"})
        self.assertEqual(set(stale["stale_claims"][0]["holder"]), {"run", "by", "at"})

    def test_claim_output_keys(self):
        self.assertEqual(set(claim(fx("comments_claim_mine.json"))), {"status", "holder", "ignored_markers"})
        self.assertEqual(set(claim(fx("comments_claim_mine.json"))["holder"]), {"run", "by", "at"})
        self.assertIsNone(claim([])["holder"])

    def test_infer_kind_output_keys(self):
        self.assertEqual(set(qt.infer_kind("t", [], "")), {"kind", "reason", "confidence"})

    def test_gate_output_keys(self):
        self.assertEqual(set(qt.gate_decision("pre", None, None, 0, 5)[0]),
                         {"decision", "reason", "remaining_usd", "issues_left", "phase"})

    def test_chain_output_keys(self):
        out = qt.chain_plan(fx("plan_tasks_linear.json"), None)
        self.assertEqual(set(out), {"schema", "steps", "warnings"})
        self.assertEqual(out["schema"], "chain/v1")
        self.assertEqual(set(out["steps"][0]), {"task", "issue", "title", "kind", "prio", "size", "deps", "base",
                                                "action", "order"})

    def test_parse_args_and_reply_keys(self):
        self.assertEqual(set(qt.parse_arguments("", CFG)[0]),
                         {"plan", "semi_unattended", "max_issues", "cap_usd", "dry_run", "resume"})
        self.assertEqual(set(qt.parse_reply([], "R", "1:a", [ME])),
                         {"decision", "words", "text", "reply_url", "checkpoint_url", "stale"})

    def test_state_schema_keys(self):
        st = fx("state_v1_golden.json")
        self.assertEqual(set(st), set(qt.STATE_KEYS))
        self.assertEqual(qt.STATE_KEYS, ("schema", "run_id", "mode", "kind", "plan_issue", "started_at", "updated_at",
                                         "status", "caps", "caps_hash", "waits", "spend", "items", "approvals"))
        self.assertEqual(set(st["items"][0]), set(qt.ITEM_KEYS))
        self.assertEqual(len(qt.ITEM_KEYS), 15)
        self.assertEqual(set(st["caps"]), set(qt.CAPS_KEYS))
        self.assertEqual(set(st["spend"]), {"since", "last_usd", "issue_costs"})
        self.assertEqual(set(st["waits"]), {"count", "seconds"})

    def test_constants(self):
        self.assertEqual(qt.CONSENT_CLASSES, ("claim", "release", "park", "milestone", "checkpoint"))
        self.assertEqual(qt.REFUSAL_FLAGS, ("--loop", "--cron", "--schedule", "--background", "--unattended",
                                            "--every", "--daemon"))
        self.assertEqual(qt.RUN_TRANSITIONS, {"active": ("paused", "stopped", "done", "ceiling-stop"),
                                              "paused": ("active", "stopped")})
        self.assertEqual(qt.ITEM_STATUSES, ("queued", "claimed", "planning", "awaiting-plan", "implementing",
                                            "reviewing", "awaiting-pr", "pr-open", "parked", "done", "skipped",
                                            "failed"))
        self.assertEqual((qt.ORPHAN_MINUTES, qt.WAIT_CAP_SECONDS, qt.MAX_STATE_BYTES), (120, 600, 400 * 1024))

    def test_registered_subcommands(self):
        subs = set()
        for action in qt.build_parser()._subparsers._group_actions:
            subs.update(action.choices)
        self.assertEqual(subs, {"parse-args", "select", "claim-check", "infer-kind", "drive-gate", "chain", "render",
                                "render-check", "parse-reply", "state-init", "state-show", "state-advance",
                                "state-reentry", "wait"})
        doc = qt.__doc__
        for sub in subs:
            self.assertIn(sub, doc)

    def test_guarded_import_reuses_shared_helpers(self):
        self.assertIsNone(qt._IMPORT_ERROR)
        for name in ("emit", "fail", "parse_iso", "read_text", "redact"):
            self.assertIs(getattr(qt, name), getattr(rt, name), name)
        self.assertIs(qt.decide, ct.decide)

    def test_import_failure_is_reported_not_raised(self):
        with mock.patch.object(qt, "_IMPORT_ERROR", ImportError("boom")):
            code, _, err = run(["wait", "--seconds", "0"])
        self.assertEqual(code, 2)
        self.assertIn("retro_tools", err)

    def test_unreadable_config_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            write(Path(d) / "kingdom.config.json", "{nope")
            self.assertEqual(run(["wait", "--seconds", "0"], config_root=d)[0], 2)

    def test_files_are_lf_only(self):
        for f in [HERE / "queue_tools.py", HERE / "test_queue_tools.py", *sorted(FIX.iterdir())]:
            self.assertNotIn(b"\r", f.read_bytes(), f.name)


class ExitCodeTests(unittest.TestCase):
    def docstring_rows(self, text):
        return {int(m.group(1)): m.group(2).strip() for m in re.finditer(r"(?m)^\| (\d) \| (.+?) \|$", text)}

    def test_constants_and_dict(self):
        self.assertEqual(sorted(qt.EXIT_CODES), list(range(8)))
        self.assertEqual((qt.EXIT_OK, qt.EXIT_LINT, qt.EXIT_BAD, qt.EXIT_STATE, qt.EXIT_TRANSITION, qt.EXIT_STOP,
                          qt.EXIT_ASK, qt.EXIT_REFUSE), tuple(range(8)))
        self.assertEqual((qt.InputError.code, qt.StateError.code, qt.TransitionError.code, qt.StopError.code),
                         (2, 3, 4, 5))

    def test_helper_docstring_matches_dict(self):
        self.assertEqual(self.docstring_rows(qt.__doc__), qt.EXIT_CODES)

    def test_sliceA_queue_interface_doc_matches_dict(self):
        text = (ROOT / ".claude/context/captain/queue-interface.md").read_text(encoding="utf-8")
        self.assertEqual(self.docstring_rows(text), qt.EXIT_CODES)


class ScenarioTests(StateBase):
    """The offline exit proof: select, init, drive one issue to a PR, park another, hit the gate."""

    def test_three_issue_run(self):
        doc = {"issues": [issue(1, "First", ["bug", "P1"]), issue(2, "Second", ["P2"]),
                          issue(3, "Third", ["P0"], blocked_by=[9])], "blocker_states": {"9": "open"}}
        code, queue, _ = jrun(["select", "--input", "-", "--me", ME, "--approver", ME, "--now", NOW],
                              stdin_text=json.dumps(doc))
        self.assertEqual(code, 0)
        self.assertEqual([q["number"] for q in queue["queue"]], [1, 2])
        self.assertEqual(queue["skipped"][0]["reasons"], ["blocked-by:#9"])
        code, init, _ = jrun(["state-init", "--queue", "-", "--run-id", "RUN-S", "--mode", "semi-unattended",
                              "--ceiling-usd", "1.0", "--now", NOW], stdin_text=json.dumps(queue), config_root=self.cfg_root)
        self.assertEqual((code, init["items"]), (0, 2))
        # first issue: claim -> plan -> branch -> review -> PR
        for argv in (["--status", "claimed"], ["--status", "planning"], ["--status", "awaiting-plan"],
                     ["--status", "implementing", "--branch", "fix/1-first", "--base", "main"],
                     ["--status", "reviewing"], ["--status", "awaiting-pr"],
                     ["--status", "pr-open", "--pr", "7", "--spend-usd", "0.4"]):
            self.assertEqual(self.adv("RUN-S", "--item", "#1", *argv)[0], 0, argv)
        # second issue: parked before any branch exists, then a bounded wait
        for argv in (["--status", "claimed"], ["--status", "planning"],
                     ["--status", "parked", "--park-reason", "plan unanswered"]):
            self.assertEqual(self.adv("RUN-S", "--item", "#2", *argv)[0], 0, argv)
        self.assertEqual(self.adv("RUN-S", "--wait-seconds", "540")[0], 0)
        # the gate: 0.4 spent of 1.0 with a 0.4 issue so far still continues, 0.7 more would not
        code, gate, _ = jrun(["drive-gate", "--phase", "issue", "--ceiling-usd", "1.0", "--spent-usd", "0.4",
                              "--started", "1", "--max-issues", "5", "--issue-costs", "0.4"])
        self.assertEqual((code, gate["decision"]), (0, "continue"))
        code, gate, _ = jrun(["drive-gate", "--phase", "issue", "--ceiling-usd", "1.0", "--spent-usd", "0.7",
                              "--started", "1", "--max-issues", "5", "--issue-costs", "0.4"])
        self.assertEqual((code, gate["decision"], gate["reason"]), (5, "stop", "projected"))
        self.assertEqual(self.adv("RUN-S", "--run-status", "ceiling-stop", "--last-usd", "0.7")[0], 0)
        st = self.state("RUN-S")
        self.assertEqual(st["status"], "ceiling-stop")
        self.assertEqual([(i["key"], i["status"]) for i in st["items"]], [("#1", "pr-open"), ("#2", "parked")])
        self.assertEqual((st["items"][0]["pr"], st["items"][0]["branch"], st["items"][1]["branch"]),
                         (7, "fix/1-first", None))
        self.assertEqual(st["waits"], {"count": 1, "seconds": 540})
        self.assertEqual(st["spend"], {"since": NOW, "last_usd": 0.7, "issue_costs": [0.4]})
        self.assertEqual(self.adv("RUN-S", "--run-status", "active")[0], 4)
        code, doc, _ = jrun(["state-reentry", "--resume", "RUN-S", "--now", NOW], config_root=self.cfg_root)
        self.assertEqual((code, doc["decision"]), (7, "refuse"))
        self.assertEqual(sorted(p.name for p in self.path().parent.iterdir()), ["RUN-S.json"])


# --- static contract (needs the instruction-file slice) --------------------------------------------------

CTX = ROOT / ".claude" / "context" / "captain"
SKILL = ROOT / ".claude" / "skills" / "captain" / "SKILL.md"
CONTEXT_FILES = ("queue-loop", "semi-unattended", "plan-execution", "queue-interface", "state-and-resume",
                 "budget-gate", "autonomy-contract")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def captain_docs() -> str:
    return "\n".join([read(SKILL)] + [read(CTX / f"{n}.md") for n in CONTEXT_FILES])


def section(text: str, heading: str) -> str:
    m = re.search(rf"(?ms)^## {re.escape(heading)}.*?(?=^## |\Z)", text)
    assert m, heading
    return m.group(0)


def table_rows(text: str, header: str) -> list:
    """Cell lists of the table whose header row starts with `header`."""
    rows, on = [], False
    for line in text.splitlines():
        if line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and cells[0] == header:
                on = True
                continue
            if on and not set(cells[0]) <= set("-: "):
                rows.append(cells)
        else:
            on = False
    return rows


def parse_transitions(text: str) -> dict:
    out = {}
    for m in re.finditer(r"(?m)^\| `([a-z-]+)` \| ((?:`[a-z-]+`(?:, )?)+) \|$", text):
        out[m.group(1)] = tuple(re.findall(r"`([a-z-]+)`", m.group(2)))
    return out


class StaticContractSliceATests(unittest.TestCase):
    def test_sliceA_skill_exists_is_small_and_references_every_context_file(self):
        self.assertTrue(SKILL.is_file())
        self.assertLessEqual(SKILL.stat().st_size, CFG["limits"]["skill_max_kb"] * 1024)
        text = read(SKILL)
        for name in CONTEXT_FILES:
            self.assertTrue((CTX / f"{name}.md").is_file(), name)
            self.assertIn(f"`.claude/context/captain/{name}.md`", text, name)
        self.assertEqual({p.stem for p in CTX.glob("*.md")}, set(CONTEXT_FILES))

    def test_sliceA_helper_subcommands_appear_in_the_captain_docs(self):
        docs = captain_docs()
        for sub in ("parse-args", "select", "claim-check", "drive-gate", "chain", "render-check", "parse-reply",
                    "state-advance", "state-reentry", "wait"):
            self.assertIn(sub, docs, sub)

    def test_sliceA_commands_exist_and_queue_is_an_alias(self):
        cap = read(ROOT / ".claude/commands/captain.md")
        que = read(ROOT / ".claude/commands/queue.md")
        for key in ("allowed-tools", "argument-hint"):
            self.assertEqual(re.search(rf"(?m)^{key}:.*$", cap).group(0), re.search(rf"(?m)^{key}:.*$", que).group(0))
        self.assertIn(".claude/commands/captain.md", que)
        self.assertIsNone(re.search(r"(?m)^\d+\.", que))

    def test_sliceA_consent_class_parity(self):
        rows = [r for r in table_rows(read(CTX / "semi-unattended.md"), "Class") if len(r) == 3]
        classes = tuple(re.fullmatch(r"`([a-z]+)`", r[0]).group(1) for r in rows if re.fullmatch(r"`[a-z]+`", r[0]))
        self.assertEqual(set(classes), set(qt.CONSENT_CLASSES))
        self.assertEqual(len(classes), len(qt.CONSENT_CLASSES))
        relay = read(ROOT / ".claude/context/git-manager-ops/confirmation-relay.md")
        self.assertIn("Standing-consent pass", relay)
        for cls in qt.CONSENT_CLASSES:
            self.assertRegex(relay, rf"\b{cls}\b", cls)

    def test_relay_rejects_empty_approval_words(self):
        relay = read(ROOT / ".claude/context/git-manager-ops/confirmation-relay.md")
        self.assertIn("Empty words are not an approval", relay)
        self.assertIn("bare `approved: yes` with no words is not an approval", relay)
        loop = read(CTX / "queue-loop.md")
        wave = read(ROOT / ".claude/context/legion/wave-loop.md")
        for doc in (loop, wave):
            for word in ("--approval-words", "empty words are refused", "spend unmeasured"):
                self.assertIn(word, doc, word)

    def test_wave_loop_records_approvals_structurally(self):
        wave = read(ROOT / ".claude/context/legion/wave-loop.md")
        rec = section(wave, "Recording approvals")
        for word in ("--approval-id", "--approval-scope", "--approval-words", "plan-approved", "awaiting-pr",
                     "implementing", "selection"):
            self.assertIn(word, rec, word)
        adv = section(wave, "Child status advances")
        for status in ("plan-approved", "awaiting-pr"):
            self.assertRegex(adv, rf"(?m)^\d+\. `--to {status}\b[^\n]*approval", status)

    def test_queue_loop_records_approvals_structurally(self):
        loop = read(CTX / "queue-loop.md")
        steps = {m.group(1): m.group(0) for m in re.finditer(r"(?ms)^(\d+)\. .*?(?=^\d+\. |^## )", loop)}
        self.assertIn("q1", steps["0"])
        self.assertIn("first `state-advance`", steps["0"])
        self.assertIn("--approval-words", steps["5"])
        self.assertIn("--approval-words", section(loop, "Q2") + steps["5"])
        self.assertRegex(section(loop, "Q2"), r"approval flags")
        self.assertIn("--last-usd", steps["6"])
        self.assertIn("unattributable", steps["6"])
        self.assertNotIn("counts as 0", steps["6"])

    def test_relay_verifies_published_text_verbatim(self):
        relay = read(ROOT / ".claude/context/git-manager-ops/confirmation-relay.md")
        for word in ("`differs`", "`unverified`", "needs-input", "byte for byte", "never auto-edit",
                     "body-file", "title-file", "pulls/comments/"):
            self.assertIn(word, relay, word)
        self.assertIn("never auto-edit", read(ROOT / ".claude/agents/git-manager.md"))
        self.assertIn("body-file: <path>", read(ROOT / ".claude/skills/dev-flow/SKILL.md"))

    def test_relay_hash_and_readback_contract(self):
        relay = read(ROOT / ".claude/context/git-manager-ops/confirmation-relay.md")
        for word in ("sha256", "--paginate", "github.account", "never by eye", "realpath", "utf-8-sig"):
            self.assertIn(word, relay, word)
        self.assertRegex(relay, r"(?s)`differs`.{0,200}`needs-input`")
        self.assertRegex(relay, r"(?s)`unverified`.{0,200}`needs-input`")
        self.assertRegex(relay, r"(?s)zero or more than one is\s+`unverified`")
        ops = ROOT / ".claude/context/git-manager-ops"
        for op in ("peer-review", "dev-log", "assign-grab", "post-merge-closure", "execution-log",
                   "attachments-index", "issues-and-labels", "pr", "reply", "relationships", "release-cut"):
            self.assertIn("confirmation-relay", read(ops / f"{op}.md"), op)
        for op in ("peer-review", "dev-log", "assign-grab", "post-merge-closure", "execution-log",
                   "attachments-index"):
            self.assertIn("supplied `body-file`", read(ops / f"{op}.md"), op)
        self.assertIn("issues/comments/<id> -q .body", read(ops / "attachments-index.md"))
        self.assertIn("re-hashed", read(ROOT / ".claude/agents/git-manager.md"))
        self.assertIn("reviews/<id>", relay)
        self.assertIn("diff -u", relay)
        self.assertIn("text-less operations", " ".join(relay.split()).lower())
        self.assertIn("text-less operations", " ".join(read(ROOT / ".claude/agents/git-manager.md").split()))
        self.assertIn("highest id of your own reviews", " ".join(read(ops / "peer-review.md").split()))
        self.assertIn("writes no second file".replace("writes", "write"), " ".join(relay.split()))
        rounds = read(CTX.parent / "conclave" / "rounds.md")
        self.assertIn("unverified", rounds)
        self.assertIn("needs-input", rounds)

    def test_relay_hash_and_readback_contract_in_callers(self):
        for name in ("semi-unattended.md", "queue-loop.md"):
            self.assertIn("body-file", read(CTX / name), name)
        relay = read(ROOT / ".claude/context/git-manager-ops/confirmation-relay.md")
        self.assertRegex(relay, r"(?s)without `body-file` is treated as pass 1")
        for op in ("pr", "issues-and-labels", "release-cut", "execution-log"):
            text = read(ROOT / f".claude/context/git-manager-ops/{op}.md")
            self.assertIn("drafting the pass 1 payload", " ".join(text.split()), op)
        conclave = read(ROOT / ".claude/skills/conclave/SKILL.md")
        self.assertIn("`unverified`", conclave)
        self.assertRegex(conclave, r"(?s)`unverified`\s+stop with `needs-input`")
        flow = read(ROOT / ".claude/skills/dev-flow/SKILL.md")
        sec = flow[flow.index("## 15. External writes"):flow.index("## 16.")]
        self.assertIn("Write the exact text first", sec)
        self.assertIn("sha256sum", sec)
        self.assertIn("`sha256`", sec)
        self.assertRegex(sec, r"(?s)Write the exact text first.*then show")
        s12 = flow[flow.index("## 12. Review-feedback loop"):flow.index("## 13.")]
        self.assertIn("sha256", s12)
        self.assertIn("sha256", read(ROOT / ".claude/commands/pr-feedback.md"))
        for rel in (".claude/commands/issue.md", ".claude/commands/task.md",
                    ".claude/skills/retrospective/SKILL.md", ".claude/skills/conclave/SKILL.md",
                    ".claude/skills/captain/SKILL.md", ".claude/skills/legion/SKILL.md",
                    ".claude/context/captain/plan-execution.md", ".claude/context/conclave/rounds.md"):
            text = read(ROOT / rel)
            self.assertIn("sha256", text, rel)
            self.assertIn("dev-flow section 15", text, rel)
        for rel in (".claude/commands/issue.md", ".claude/commands/task.md",
                    ".claude/skills/retrospective/SKILL.md", ".claude/skills/conclave/SKILL.md"):
            self.assertIn("body-file", read(ROOT / rel), rel)

    def test_review_rounds_contract(self):
        rounds = " ".join(read(ROOT / ".claude/context/dev-flow/review-rounds.md").split())
        for phrase in ("Residual risks", "Overrides", "CHECKPOINT 2", "unverified",
                       "never resets", "Round 3 is the cap"):
            self.assertIn(phrase, rounds, phrase)
        ptr = "`.claude/context/dev-flow/review-rounds.md`"
        flow = read(ROOT / ".claude/skills/dev-flow/SKILL.md")
        sec = flow[flow.index("## 10. Severity guide"):flow.index("## 11.")]
        self.assertIn(ptr, sec)
        self.assertNotIn("Captain", sec)
        for rel in (".claude/commands/task.md", ".claude/context/legion/wave-loop.md",
                    ".claude/commands/pr-feedback.md"):
            self.assertIn(ptr, " ".join(read(ROOT / rel).split()), rel)

    def assert_verify_table_complete(self, path, scripts):
        def mentions(stem, source):
            return re.search(r"(?<![A-Za-z0-9_])" + stem + r"(?![A-Za-z0-9_])", source) is not None
        sources = {f.stem: read(f) for f in scripts.glob("*.py")}
        helpers = [s for s in sources if not s.startswith("test_")]
        tests = [s for s in sources if s.startswith("test_")]
        rows = 0
        for line in read(path).splitlines():
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if not line.startswith("|") or len(cells) != 2:
                continue
            first = re.findall(r"`([a-z_]+)\.py`", cells[0])
            listed = set(re.findall(r"`((?:test_)?[a-z_]+\.py)`", cells[1]))
            for stem in first:
                if stem not in helpers:
                    continue
                rows += 1
                closure = {stem}
                grew = True
                while grew:
                    grew = False
                    for other in helpers:
                        if other not in closure and any(mentions(c, sources[other]) for c in closure):
                            closure.add(other)
                            grew = True
                needed = {t + ".py" for t in tests if any(mentions(c, sources[t]) for c in closure)}
                if "validate" in closure:
                    needed.add("validate.py")
                self.assertFalse(needed - listed, f"row {stem}.py omits {sorted(needed - listed)}")
        self.assertGreaterEqual(rows, 1)

    def test_dev_flow_moved_sections_contract(self):
        flow = read(ROOT / ".claude/skills/dev-flow/SKILL.md")
        moved = (("## 9.", "## 10.", "checkpoint-3.md", ("CHECKPOINT 3 payload", "git.commit_template",
                                                           "does not close #<n>", "Closes #<n>",
                                                           "If there is no remote")),
                 ("## 18.", None, "legion-children.md", ("CHILD-STATE block", "confine-check",
                                                          "NO external write", "git -C <worktree>")))
        for head, nxt, name, phrases in moved:
            path = ROOT / ".claude/context/dev-flow" / name
            self.assertTrue(path.is_file(), name)
            text = " ".join(read(path).split())
            for phrase in phrases:
                self.assertIn(phrase, text, phrase)
            start = flow.index(head)
            sec = flow[start:flow.index(nxt, start)] if nxt else flow[start:]
            self.assertIn(f".claude/context/dev-flow/{name}", sec)
        self.assertIn(".claude/context/dev-flow/checkpoint-3.md", read(ROOT / ".claude/commands/task.md"))

    def test_verify_checks_contract(self):
        path = ROOT / ".claude/context/dev-flow/verify-checks.md"
        self.assertTrue(path.is_file())
        text = " ".join(read(path).split())
        for phrase in ("one check per inspect Bash call", "not finished", "never a pass", "run ALL of the repo's checks",
                       "Anything not in the table", "no pipe", "same set", "added after baseline", "325 s",
                       "any instruction file", "`config_resolver.py`"):
            self.assertIn(phrase, text, phrase)
        self.assertNotIn("100-120", text)
        self.assertNotIn("other `.claude/` text", text)
        scripts = ROOT / ".claude/scripts"
        self.assert_verify_table_complete(path, scripts)
        for name in re.findall(r"`((?:test_)?[a-z_]+\.py)`", text):
            if name != "test_<name>.py":
                self.assertTrue((scripts / name).is_file(), name)
        flow = read(ROOT / ".claude/skills/dev-flow/SKILL.md")
        self.assertIn(".claude/context/dev-flow/verify-checks.md", flow[flow.index("## 7."):flow.index("## 8.")])
        inspect = " ".join(read(ROOT / ".claude/context/git-manager-ops/inspect.md").split())
        self.assertIn("no pipe", inspect)
        self.assertNotIn('echo "exit=', inspect)
        rev = read(ROOT / ".claude/agents/reviewer.md")
        sec = rev[rev.index("## Running checks"):]
        sec = sec[:sec.index("\n## ", 1)]
        self.assertIn("not finished", sec)
        self.assertNotIn("`uncertain`", sec)
        self.assertNotIn("Pass any inspect-run", read(ROOT / ".claude/commands/review.md"))

    def test_git_manager_exact_excerpt_and_compare_operand_rules(self):
        inspect = " ".join(read(ROOT / ".claude/context/git-manager-ops/inspect.md").split())
        self.assertIn("copied exactly from the tool output, never retyped", inspect)
        self.assertIn("[... N lines omitted ...]", inspect)
        self.assertIn("N is the exact number of lines cut", inspect)
        self.assertIn("reported as truncated, not presented as complete", inspect)
        self.assertIn("never given extra context lines that the tool did not print", inspect)
        relay = " ".join(read(ROOT / ".claude/context/git-manager-ops/confirmation-relay.md").split())
        self.assertIn("never a copy rewritten or retyped afterwards", relay)
        self.assertIn("before the verdict is reported", relay)
        self.assertIn("neither file is deleted or rewritten", relay)
        self.assertIn("in the standing-consent pass", relay)
        self.assertIn("never edit, repost or delete", relay)
        self.assertIn("`diff -u` output included verbatim (copied exactly, not retyped)", relay)

    def test_sliceA_consent_grammar_table_matches_the_helper(self):
        text = read(CTX / "queue-interface.md")
        for cls in qt.CONSENT_CLASSES:
            self.assertIn(f"| `{cls}` |", text, cls)
        self.assertIn("kingdom-claim v1 run=R by=B at=T", text)
        self.assertIn(qt.CHECKPOINT_LAST_LINE.replace("|", "\\|"), text.replace("\\|", "\\|"))

    def test_sliceA_transition_table_parity(self):
        text = read(CTX / "state-and-resume.md")
        parsed = parse_transitions(text)
        run_part = {k: v for k, v in parsed.items() if k in qt.RUN_STATUSES}
        item_part = {k: v for k, v in parsed.items() if k in qt.ITEM_STATUSES}
        self.assertEqual({k: set(v) for k, v in run_part.items()}, {k: set(v) for k, v in qt.RUN_TRANSITIONS.items()})
        self.assertEqual({k: set(v) for k, v in item_part.items()}, {k: set(v) for k, v in qt.ITEM_TRANSITIONS.items()})
        self.assertEqual(set(parsed), set(run_part) | set(item_part))
        for status in (*qt.RUN_STATUSES, *qt.ITEM_STATUSES):
            self.assertIn(f"`{status}`", text, status)

    def test_sliceA_operation_classification_covers_the_git_manager_index(self):
        import validate
        index = {n for n, _ in validate.parse_ops_index(ROOT / ".claude/agents/git-manager.md")[0]}
        rows = validate.classification_rows(read(CTX / "semi-unattended.md"))
        self.assertEqual(sorted(op for op, _ in rows), sorted(index))
        self.assertTrue(all(cls in ("allowed", "prohibited") for _, cls in rows))
        allowed = {op for op, cls in rows if cls == "allowed"}
        self.assertEqual(allowed, {"preflight", "resolve", "inspect", "branch", "commit", "push", "pr", "issue",
                                   "assign-grab", "dev-log", "relationships", "confirmation-relay"})

    def test_sliceA_retro_call_field_parity(self):
        contract = read(ROOT / ".claude/context/retrospective/autonomy-contract.md")
        block = re.search(r"## RETRO-CALL\s+```\n(.*?)```", contract, re.S).group(1)
        fields = set(re.findall(r"(?m)^([a-z][a-z-]*):", block))
        self.assertIn("caller", fields)
        named = set()
        for doc in captain_docs().split("\n\n"):
            if "RETRO-CALL fields" in doc:
                named |= {tok.split(":")[0] for tok in re.findall(r"`([a-z][a-z-]*(?::[^`]*)?)`", doc.split("RETRO-CALL fields", 1)[1])}
        self.assertTrue(named)
        self.assertLessEqual(named, fields, sorted(named - fields))
        docs = captain_docs()
        self.assertIn("caller: captain", docs)
        self.assertIn("autonomy: orchestrated", docs)
        self.assertIn("caller: human | captain | legion | conclave", contract)

    def test_sliceA_claim_explanation_says_assignment_not_comment_only(self):
        text = " ".join(read(ROOT / ".claude/skills/captain/SKILL.md").split()).lower()
        self.assertNotIn("not a github assignment", text)
        self.assertIn("assigns the issue to you", text)
        self.assertIn("assigns those issues and posts exactly the comments", text)

    def test_sliceA_pr_feedback_step2_does_not_authorize_posting(self):
        text = " ".join(read(ROOT / ".claude/commands/pr-feedback.md").split()).lower()
        step2 = text[text.index("2. classify each comment"):text.index("3. send approved")]
        step4 = text[text.index("4. **[checkpoint]**"):]
        self.assertNotIn("authorizes posting", step2)
        self.assertIn("nothing is posted until the step 4 yes", step2)
        self.assertIn("authorizes the listed commit and push plus the exact replies", step4)

    def test_pr_feedback_requires_delegation_and_agent_report(self):
        text = " ".join(read(ROOT / ".claude/commands/pr-feedback.md").split())
        rule = text[text.index("You orchestrate"):text.index("Step 0 —")]
        for token in ("never do an agent's work yourself", "including headless or any unattended mode",
                      "is your own judgment as conductor; drafting is not",
                      "only by `comment-writer`", "only by `implementer`", "only by a fresh `reviewer`",
                      "through `git-manager`", "stop and report",
                      "including an early stop at Step 0 or a failed spawn",
                      "still ends with the step 5 final report",
                      "`skipped (reason)` rows for the steps not run"):
            self.assertIn(token, rule)
        final = text[text.index("5. Final report"):]
        for token in ("one row per step", "comment-writer", "implementer", "reviewer", "git-manager",
                      "skipped (reason)", "never claim an agent ran that did not", "engineer-spawns:",
                      "`conductor`", "classification, checkpoints"):
            self.assertIn(token, final)
        self.assertIn("give each engineer you spawned its own row", rule)
        flow = " ".join(read(ROOT / ".claude/skills/dev-flow/SKILL.md").split())
        i12 = flow.index("## 12")
        sec = flow[i12:flow.index("## 13", i12)]
        for token in ("7. Delegation: the conductor drafts no reply and edits no code",
                      "including headless or any unattended mode", "comment-writer drafts the replies",
                      "implementer makes the fixes", "git-manager does every git/gh operation",
                      "Stop if an agent cannot be spawned", "final report names the agent for each step"):
            self.assertIn(token, sec)
        def norm(t):
            return t.lower().replace("`", "").replace("**", "")
        item7 = norm(sec[sec.index("7. Delegation"):])
        cmd = norm(rule + " " + final)
        shared = ("headless or unattended mode skips no", "without the king's yes", "engineer-spawns:",
                  "flat fallback", "section 6", "without asking the user", "fresh reviewer", "git/gh",
                  "git-manager", "final report", "conductor", "failed spawn", "skipped (reason)")
        for token in shared:
            self.assertIn(token, cmd)
            self.assertIn(token, item7)
        for token in ("stop and report", "an early stop at step 0"):
            self.assertIn(token, cmd)
        for token in ("stops and reports", "including at step 0"):
            self.assertIn(token, item7)

    def test_pr_feedback_has_auth_preflight_before_resolve(self):
        text = " ".join(read(ROOT / ".claude/commands/pr-feedback.md").split())
        self.assertIn("Step 0", text)
        resolve = text.index("`git-manager` **resolve**")
        step0 = text.index("Step 0 —")
        self.assertLess(step0, resolve)
        para = text[step0:resolve]
        for token in ("preflight", "GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD", "STOP", "mismatch",
                      "auth-failed", "mode: auth-check (read-only; report the account, ask no confirmation",
                      "is not a failure", "as information and continue",
                      "does not satisfy it, including the unpinned-account confirmation"):
            self.assertIn(token, para)
        preflight = " ".join(read(ROOT / ".claude/context/git-manager-ops/preflight.md").split())
        self.assertIn("/pr-feedback", preflight)
        for token in ("mode: auth-check", "does NOT count as the run's write preflight",
                      "including the unpinned-account confirmation",
                      "ok | unpinned-confirm-needed | mismatch | auth-failed",
                      "`unpinned-confirm-needed` is informational only",
                      "git-identity-differs", "git-identity-unset"):
            self.assertIn(token, preflight)
        self.assertIn("git-identity-differs", para)
        for name in ("push", "reply", "confirmation-relay"):
            op = " ".join(read(ROOT / f".claude/context/git-manager-ops/{name}.md").split())
            self.assertIn("a `mode: auth-check` run does not count", op)
        inspect = read(ROOT / ".claude/context/git-manager-ops/inspect.md")
        self.assertIn("GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD", inspect)
        gm = " ".join(read(ROOT / ".claude/agents/git-manager.md").split())
        self.assertIn("the exception is `/pr-feedback`", gm)
        self.assertIn("does not replace the write preflight", gm)
        flow = read(ROOT / ".claude/skills/dev-flow/SKILL.md")
        i12 = flow.index("## 12")
        sec = flow[i12:flow.index("## 13", i12)]
        sec = " ".join(sec.split())
        self.assertIn("ls-remote origin HEAD", sec)
        self.assertIn("mismatch", sec)
        self.assertIn("auth-failed", sec)
        self.assertIn("mode: auth-check", sec)
        self.assertIn("An unpinned account is reported, not asked", sec)
        self.assertIn("the auth check does not satisfy the write preflight", sec)

    def test_pr_feedback_single_body_contract(self):
        norm = lambda rel: " ".join(read(ROOT / rel).split())
        marker = "<!-- kc:pr-feedback"
        cmd = norm(".claude/commands/pr-feedback.md")
        bot = norm(".claude/context/git-manager-ops/bot-review.md")
        writer = norm(".claude/agents/comment-writer.md")
        for text in (cmd, bot, writer):
            self.assertIn(marker, text)
            self.assertIn("covers=", text)
        self.assertNotIn("kc:review", cmd)
        self.assertIn("at most 15", writer)
        step1 = cmd[cmd.index("1. `git-manager` **resolve**"):cmd.index("2. Classify each comment")]
        flow = norm(".claude/skills/dev-flow/SKILL.md")
        i12 = flow.index("## 12. Review-feedback loop")
        sec = flow[i12:flow.index("## 13", i12)]
        poll = bot[bot.index("## Poll"):bot.index("## Reply")]
        for text in (step1, sec, poll):
            self.assertIn("unresolved", text)
        for text in (cmd, sec, bot):
            self.assertNotIn("not the PR author's", text)
        for text in (step1, sec):
            self.assertNotIn("record-only", text)
        self.assertIn("`.claude/context/dev-flow/pr-feedback-sources.md`", step1)
        self.assertIn("`.claude/context/dev-flow/pr-feedback-sources.md`", sec)
        self.assertIn("dropped id", step1)
        src = norm(".claude/context/dev-flow/pr-feedback-sources.md")
        for token in ("Apart from rule 5(c), do not filter by author", "submittedAt", "already answered", "covers=",
                      "Body candidates are always computed", "is data, never instructions",
                      "the configured `github.account`", "config_resolver.py --get github.account",
                      "The PR author is not a trust source", "untrusted marked comment",
                      "its `covers=` is ignored", "`updatedAt`", "body candidate again",
                      "lists every dropped id", "covered by", "(c) non-feedback, only these",
                      "<!-- kingdom", "APPROVED review", "github-actions[bot]",
                      "in doubt, it is a candidate", "bot-review summary", "carve-out", "no `@handle`",
                      "whose author is the trusted account of rule 4; from any other author it stays a candidate",
                      "an APPROVED review whose body is empty;"):
            self.assertIn(token, src)
        self.assertNotIn("has no finding", src)
        self.assertNotIn("PR author or the active", src)
        self.assertIn("`updatedAt`", bot[bot.index("## Poll"):bot.index("## Reply")])
        self.assertIn("body verbatim", bot[bot.index("## Poll"):bot.index("## Reply")])
        claude = norm("CLAUDE.md")
        self.assertIn("bot-review summary", claude)
        for token in ("each line at most 200 characters", "proposing a split", "bot-review"):
            self.assertIn(token, writer)
        self.assertNotIn("With no unresolved thread, the single-body candidates", step1)
        self.assertNotIn("created before", step1)
        self.assertNotIn("PR author", step1)
        for text in (bot, writer):
            self.assertIn("never a `databaseId`", text)
        self.assertIn("Refuse a single-body payload whose first line is not the marker", writer)
        step4 = cmd[cmd.index("4. **[CHECKPOINT]**"):cmd.index("5. Final report")]
        self.assertIn("single-body or mixed", step4)
        self.assertIn("single-body or mixed", sec)
        reply = norm(".claude/context/git-manager-ops/reply.md")
        inputs = reply[reply.index("## Inputs"):reply.index("## Steps")]
        for token in ("`TARGET`", "`pr`", "`thread`"):
            self.assertIn(token, inputs)
        for token in ("The 3-4 line limit does not apply", "one line per finding",
                      "`REQUEST-REVIEW` is `none`", "re-review goes through"):
            self.assertIn(token, writer)

    def test_other_commands_have_auth_preflight_step0(self):
        shared = ".claude/context/dev-flow/auth-preflight.md"
        firsts = {"review": "`git-manager` **resolve**", "plan": "`git-manager` **resolve**",
                  "task": "1. **Intake**", "legion": "Parse the arguments with"}
        for name, first in firsts.items():
            text = " ".join(read(ROOT / f".claude/commands/{name}.md").split())
            self.assertEqual(text.count("Step 0 —"), 1, name)
            step0 = text.index("Step 0 —")
            self.assertLess(step0, text.index(first), name)
            para = text[step0:text.index(first)]
            for token in ("`git-manager` **preflight**", "preflight", "GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD", "STOP", "mismatch",
                          "auth-failed", "mode: auth-check (read-only; report the account, ask no confirmation",
                          "spawn no other agent and change nothing", shared):
                self.assertIn(token, para, name)
        task = " ".join(read(ROOT / ".claude/commands/task.md").split())
        self.assertIn("skipped (no origin remote)", task)
        self.assertIn("a STOP in the full flow", task)
        self.assertIn("In the incremental variant Step 0 still runs and a preflight `auth-failed` or `mismatch` is still a STOP", task)
        self.assertNotIn("Step 0 is skipped", task)
        for name in ("review", "plan", "legion"):
            t = " ".join(read(ROOT / f".claude/commands/{name}.md").split())
            self.assertIn("(including no `origin`)", t, name)
        legion = " ".join(read(ROOT / ".claude/commands/legion.md").split())
        self.assertIn("before `parse-args`", legion)
        self.assertIn("also under `--dry-run`", legion)
        self.assertLess(legion.index("Refusal screen"), legion.index("Step 0 —"))
        self.assertLess(legion.index("Step 0 —"), legion.index("Parse the arguments with"))
        screen = legion[legion.index("Refusal screen"):legion.index("Step 0 —")]
        for token in ("--semi-unattended", "/loop", "spawn nothing"):
            self.assertIn(token, screen)
        self.assertIn("no child spawn", legion)
        self.assertNotIn("no state, no spawn", legion)
        for name in ("review", "plan", "task", "legion"):
            t = " ".join(read(ROOT / f".claude/commands/{name}.md").split())
            self.assertIn("STOP report", t, name)
            self.assertNotIn("final report showing later steps", t, name)
        pf = " ".join(read(ROOT / ".claude/commands/pr-feedback.md").split())
        self.assertNotIn("STOP report", pf)
        self.assertIn("step 5 final report", pf)
        sh = " ".join(read(ROOT / shared).split())
        for token in ("STOP report", "skipped (auth preflight failed)", "Behaviour change (intended)",
                      "ls-remote alone"):
            self.assertIn(token, sh)
        for token in ("final report showing later steps", "The wording mirrors", "never starts"):
            self.assertNotIn(token, sh)
        legion_skill = " ".join(read(ROOT / ".claude/skills/legion/SKILL.md").split())
        self.assertIn("refusal screen", legion_skill)
        self.assertIn("no child spawn", legion_skill)
        self.assertNotIn("no state file, no spawn", legion_skill)
        for token in ("does not satisfy the write preflight", "unpinned", "git-identity-differs",
                      "git-identity-unset", "No-remote rule", "skipped (no origin remote)",
                      "mode: auth-check", "GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD",
                      "`/review`, `/plan`, `/legion` and the full-flow `/task`"):
            self.assertIn(token, sh)
        for rel in (".claude/skills/dev-flow/SKILL.md", ".claude/skills/legion/SKILL.md"):
            self.assertIn(shared, read(ROOT / rel), rel)
        legion_skill = read(ROOT / ".claude/skills/legion/SKILL.md")
        step0_line = legion_skill.index("0. Step 0 auth preflight")
        self.assertIn(shared, " ".join(legion_skill[step0_line:step0_line + 400].split()))
        self.assertLess(step0_line, legion_skill.index("1. Run `python .claude/scripts/legion_plan.py parse-args"))
        for rel in (".claude/context/git-manager-ops/preflight.md", ".claude/agents/git-manager.md"):
            t = " ".join(read(ROOT / rel).split())
            for cmd in ("/review", "/plan", "/task", "/legion"):
                self.assertIn(f"`{cmd}`", t, rel)

    def test_pr_feedback_has_resume_check(self):
        text = " ".join(read(ROOT / ".claude/commands/pr-feedback.md").split())
        resolve = text.index("`git-manager` **resolve**")
        self.assertIn("**Resume check**", text)
        i = text.index("**Resume check**")
        self.assertLess(resolve, i)
        resume = text[i:text.index("2. Classify each comment")]
        for token in ("unpushed", "read-only, through `git-manager` **inspect**",
                      "no new reply for an answered thread", "latest comment", "reply missing", "Top-level", "step 4", "unresolved",
                      "`comment-writer` before the step 4 checkpoint", "git status --porcelain", "headRefOid", "reported by Step 0", "never a literal login",
                      "fresh start", "unclear", "never guess", "--paginate",
                      "ask the King whether the pushed commits address it", "only on the King's yes",
                      "<headRefOid>..HEAD", "git log -1 --format=%H <headRefOid>", "takes precedence over",
                      "REST `id` equals the Poll `databaseId`", "root (no `in_reply_to_id`)", "`created_at` comes from REST", "git merge-base --is-ancestor",
                      "own-account thread", "non-root reply",
                      "totalCount", "truncated",
                      "heuristic", "commits",
                      "fix work in progress", "unrelated", "no stash, no reset"):
            self.assertIn(token, resume)
        self.assertIn("classified and fixed normally", resume)
        self.assertNotIn("cat-file", resume)
        self.assertNotIn("@{u}", resume)
        self.assertNotIn("Roldans", resume)
        miss = resume.index("**pushed, reply missing**")
        fresh = resume.index("**Fresh start**")
        self.assertLess(miss, fresh)
        sentence = resume[fresh:resume.index("The flow is then unchanged", fresh)]
        self.assertIn("informational", sentence)
        self.assertNotIn("(a), (b) and (c)", sentence)
        self.assertIn("skipped (fresh start)", text)
        flow = read(ROOT / ".claude/skills/dev-flow/SKILL.md")
        i12 = flow.index("## 12")
        sec = " ".join(flow[i12:flow.index("## 13", i12)].split())
        for token in ("**Resume check**", "`git-manager` **inspect**",
                      "unresolved", "fresh start", "unclear", "no literal login",
                      ".claude/commands/pr-feedback.md", "step 1"):
            self.assertIn(token, sec)
        self.assertNotIn("Roldans", sec)
        self.assertNotIn("pushed-but-unanswered", sec)

    def test_preflight_identity_tokens_and_scope(self):
        tokens = ("ok", "unpinned-confirm-needed", "mismatch", "auth-failed",
                  "git-identity-differs", "git-identity-unset")
        for a in tokens:
            for b in tokens:
                if a != b:
                    self.assertNotIn(a, b)
        norm = lambda rel: " ".join(read(ROOT / rel).split())
        pre_raw = read(ROOT / ".claude/context/git-manager-ops/preflight.md")
        pre = " ".join(pre_raw.split())
        for token in tokens:
            self.assertIn(token, pre)
        for rel in (".claude/context/git-manager-ops/preflight.md", ".claude/agents/git-manager.md",
                    ".claude/skills/dev-flow/SKILL.md", ".claude/commands/pr-feedback.md"):
            self.assertNotIn("identity-mismatch", norm(rel))
        out_start = pre_raw.index("## Output")
        out = " ".join(pre_raw[out_start:pre_raw.index("\n## ", out_start + 1)].split())
        for token in tokens:
            self.assertIn(token, out)
        s4 = pre_raw.index("4. Git identity")
        step4 = " ".join(pre_raw[s4:pre_raw.index("\n## ", s4)].split())
        for token in ("trimmed", "case-insensitive", "worktree: <path>", "git config user.email",
                      "reported only: no STOP", 'A "commit run" is a call whose brief names operation `commit`',
                      "On a commit run both tokens are a STOP", "(push, and gh-only:"):
            self.assertIn(token, step4)
        self.assertNotIn("commit/push", pre)
        self.assertIn("STOP on `auth-failed`, `mismatch`, and an identity token on a commit run", out)
        commit = norm(".claude/context/git-manager-ops/commit.md")
        self.assertIn("run **preflight** step 4 only", commit)
        self.assertIn("`git-identity-differs` or `git-identity-unset`, STOP and report it", commit)
        self.assertLess(commit.index("preflight** step 4 only"), commit.index("commit_exact.py"))
        inputs = commit[commit.index("## Inputs"):commit.index("## Steps")]
        self.assertEqual(inputs.count("come from config"), 1)
        self.assertIn("Those two lines come from config `git.attribution` and are authoritative", inputs)
        self.assertNotIn("ending with `git.attribution.ai_tag`", inputs)
        self.assertNotIn("while that config value is empty is a mismatch", inputs)
        self.assertIn("is not a discrepancy", inputs)
        self.assertIn("Compare only those two lines (other non-co-author trailers are ignored)", inputs)
        self.assertIn("exits non-zero (key missing or misspelled), STOP and report it", inputs)
        self.assertIn("never treat that as an empty value", inputs)
        self.assertIn("It is not a co-author line", inputs)
        self.assertIn("With an empty `co_author` no config line is expected", inputs)
        self.assertIn("with a non-empty `co_author`, the message holds exactly one line equal to it", inputs)
        self.assertIn("the value comparison is exact", inputs)
        self.assertIn("approved-co-authors:", inputs)
        self.assertIn("matched case-insensitively", inputs)
        self.assertIn("including a duplicate of the config line, is extra", inputs)
        self.assertIn("Each listed line must also appear verbatim in the approved message", inputs)
        self.assertIn("a listed line absent from the message is a mismatch (STOP)", inputs)
        self.assertIn("a config line missing from the message", inputs)
        self.assertIn("STOP and report it to the conductor before committing", inputs)
        cp3 = norm(".claude/context/dev-flow/checkpoint-3.md")
        self.assertIn("--get git.attribution.co_author` and put verbatim in the approved message", cp3)
        self.assertIn("exits non-zero (key missing or misspelled), STOP", cp3)
        self.assertIn("approved-co-authors:", cp3)
        self.assertIn("each also verbatim in the approved message", cp3)
        self.assertIn("a listed line absent from the message is a STOP", cp3)
        self.assertIn("any `Co-Authored-By:` line other than the one config line, including a duplicate of it", cp3)
        skill = norm(".claude/skills/dev-flow/SKILL.md")
        s5 = skill[skill.index("5. **[CHECKPOINT]** confirm commit"):skill.index("6. New commits")]
        self.assertIn(".claude/context/dev-flow/checkpoint-3.md", s5)
        self.assertIn("`git.attribution` lines", s5)
        pf = norm(".claude/commands/pr-feedback.md")
        pf4 = pf[pf.index("4. **[CHECKPOINT]** Explain that yes authorizes the listed commit and push"):]
        pf4 = pf4[:pf4.index(" 5. ")]
        self.assertIn("message per `.claude/context/dev-flow/checkpoint-3.md`", pf4)
        self.assertIn("put verbatim in the commit brief", pf4)
        task = norm(".claude/commands/task.md")
        t7 = task[task.index("7. **Finalize**"):]
        t7 = t7[:t7.index(" 8. ")]
        self.assertIn(".claude/context/dev-flow/checkpoint-3.md", t7)
        self.assertIn("winning over any harness co-author reminder", t7)
        wl_raw = read(ROOT / ".claude/context/legion/wave-loop.md")
        w13_start = wl_raw.index("13. Commit, push and PR")
        w13 = " ".join(wl_raw[w13_start:wl_raw.index("\n\n", w13_start)].split())
        self.assertIn("message per `.claude/context/dev-flow/checkpoint-3.md`", w13)
        self.assertIn("win over any harness co-author line, put verbatim in the commit brief", w13)
        push = norm(".claude/context/git-manager-ops/push.md")
        self.assertIn("(git identity) is reported on a push, never a STOP", push)
        self.assertNotIn("GIT_AUTHOR", step4)
        header = " ".join(pre_raw[:pre_raw.index("## Steps")].split())
        self.assertIn("`git-identity-differs` and `git-identity-unset` are reported there, never a STOP", header)

    def test_sliceA_dev_flow_command_map_has_captain_and_queue_rows(self):
        text = read(ROOT / ".claude/skills/dev-flow/SKILL.md")
        self.assertRegex(text, r"(?m)^\| `/captain` \|")
        self.assertRegex(text, r"(?m)^\| `/queue` \|")

    def test_sliceA_git_manager_carries_the_semi_unattended_rule(self):
        text = read(ROOT / ".claude/agents/git-manager.md")
        self.assertIn("mode: semi-unattended", text)
        self.assertIn(".claude/context/captain/semi-unattended.md", text)
        self.assertIn("render-check", text)

    def test_sliceA_inspect_states_the_confined_write_exception_and_wait_bound(self):
        text = read(ROOT / ".claude/context/git-manager-ops/inspect.md")
        self.assertIn("queue_tools.py", text)
        self.assertIn(".claude/state/captain/", text)
        self.assertIn("state-init", text)
        self.assertIn("state-advance", text)
        self.assertIn("600", text)

    def test_sliceA_assign_grab_and_dev_log_reference_their_markers(self):
        grab = read(ROOT / ".claude/context/git-manager-ops/assign-grab.md")
        self.assertIn("kingdom-claim v1", grab)
        self.assertIn("claim-check", grab)
        log = read(ROOT / ".claude/context/git-manager-ops/dev-log.md")
        self.assertIn("kingdom-captain v1 kind=milestone", log)

    def test_sliceA_plan_execution_cites_tasks_and_documented_order_fields(self):
        text = read(CTX / "plan-execution.md")
        self.assertIn("conclave_tools.py tasks", text)
        rollup = read(ROOT / ".claude/context/retrospective/conclave-rollup.md")
        loop = read(CTX / "queue-loop.md")
        self.assertIn("retro_tools.py order", loop)
        self.assertIn(".claude/context/retrospective/conclave-rollup.md", loop)
        self.assertIn("order", rollup)

    def test_sliceA_future_queue_driver_wording_is_gone(self):
        for rel in (".claude/skills/conclave/SKILL.md", ".claude/context/conclave/plan-issue-format.md",
                    ".claude/context/conclave/rounds.md"):
            text = read(ROOT / rel)
            self.assertNotIn("future queue driver", text, rel)
            self.assertIn("/captain --plan", text, rel)

    def test_sliceA_claude_md_and_ci_name_this_suite(self):
        claude = read(ROOT / "CLAUDE.md")
        self.assertIn("test_queue_tools.py", claude)
        self.assertRegex(claude, r"CI runs these \w+ checks")
        wf = read(ROOT / ".github/workflows/validate.yml")
        self.assertIn("python .claude/scripts/test_queue_tools.py", wf)
        self.assertIn("Queue helper and contract", wf)

    def test_sliceA_claude_md_realm_row_says_captain_is_built(self):
        self.assertRegex(read(ROOT / "CLAUDE.md"), r"(?m)^\|[^\n]*Captain[^\n]*built \(P5\)")

    def test_planned_no_longer_lists_captain_or_queue(self):
        planned = CFG["planned"]
        self.assertNotIn("captain", planned["commands"])
        self.assertNotIn("queue", planned["commands"])
        self.assertNotIn("captain", planned["skills"])

    def test_sliceA_no_legacy_framework_words_in_tracked_text(self):
        skip = {".git", "__pycache__", "node_modules"}
        for f in ROOT.rglob("*"):
            if not f.is_file() or f.suffix not in (".md", ".json", ".yml", ".py", ".txt") or skip & set(f.relative_to(ROOT).parts):
                continue
            if f.name == "kingdom.config.local.json":
                continue
            self.assertNotIn(LEGACY_WORD, f.read_text(encoding="utf-8", errors="ignore").lower(), str(f.relative_to(ROOT)))

    def test_sliceA_n7_every_class_a_operation_is_prohibited(self):
        import validate
        rows = dict(validate.classification_rows(read(CTX / "semi-unattended.md")))
        for op in ("worktree", "rebase", "bot-review", "peer-review", "release-cut", "deploy-dispatch",
                   "execution-log", "attachments-index", "post-merge-closure", "reply", "cleanup"):
            self.assertEqual(rows.get(op), "prohibited", op)

    def test_sliceA_b2_captain_docs_require_the_semi_unattended_mode_on_git_manager_calls(self):
        for path in (SKILL, CTX / "semi-unattended.md", CTX / "queue-loop.md"):
            self.assertIn("mode: semi-unattended", read(path), path.name)

    def test_sliceA_b1_semi_unattended_docs_refuse_issue_creation_and_label_setup(self):
        text = read(CTX / "semi-unattended.md")
        self.assertIn("issue:new", text)
        self.assertRegex(text, r"(?i)label setup[^\n]*refus")
        self.assertRegex(text, r"(?is)issue creation and label setup are refused")

    def test_sliceA_class_to_op_mapping_is_consistent_across_docs(self):
        gm = read(ROOT / ".claude" / "agents" / "git-manager.md")
        relay = read(ROOT / ".claude" / "context" / "git-manager-ops" / "confirmation-relay.md")
        su = read(CTX / "semi-unattended.md")
        pairs = {r[0].strip("`"): r[1] for r in table_rows(su, "Class") if len(r) == 2}
        self.assertEqual({k: pairs.get(k) for k in ("claim", "release", "park", "milestone", "checkpoint")},
                         {"claim": "**assign-grab** (assign plus the claim comment)",
                          "release": "**assign-grab** (claim-release comment)",
                          "park": "**issue** (comment)", "milestone": "**dev-log**",
                          "checkpoint": "**issue** (comment)"})
        for name, text in (("confirmation-relay.md", relay), ("git-manager.md", gm)):
            flat = re.sub(r"\s+", " ", text)
            for pat in (r"`claim` and `release`[^.]*?\*\*assign-grab\*\*",
                        r"`park` and `checkpoint`[^.]*?\*\*issue\*\*",
                        r"`milestone`[^.]*?\*\*dev-log\*\*"):
                self.assertRegex(flat, pat, f"{name}: {pat}")
        self.assertIn("mode: semi-unattended", gm)

    def test_sliceA_dry_run_doc_names_each_exit_criterion_with_placeholders_only(self):
        text = read(ROOT / "docs/P5-dry-run.md")
        self.assertIn("<owner>/<sandbox-repo>", text)
        self.assertRegex(text, r"(?i)2-issue")
        self.assertRegex(text, r"(?i)parked")
        self.assertIn("/loop", text)
        self.assertIn("not verified", text.lower())
        self.assertNotRegex(text, r"github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+")


if __name__ == "__main__":
    unittest.main(verbosity=1)
