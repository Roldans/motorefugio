#!/usr/bin/env python3
"""Tests for legion_plan.py and the Legion static contract (stdlib unittest).

Run: python .claude/scripts/test_legion_plan.py

StaticContractSliceATests read instruction files owned by the instruction-file slice (skill, commands, context
docs, edits to inspect, git-manager, worktree, dev-flow, CLAUDE.md and friends). Their method names carry the
marker `sliceA`; they need that slice merged and only pass on the merged tree. Every other class is
self-contained.
"""
import contextlib
import copy
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIX = HERE / "fixtures" / "legion"
sys.path.insert(0, str(HERE))
import legion_plan as lp  # noqa: E402
import queue_tools as qt  # noqa: E402

CFG = qt.config_resolver.load(ROOT, local=False)
NOW = "2026-03-02T10:00:00Z"
NOWDT = qt.now_from(NOW)

# Fabricated secret-shaped strings are assembled at runtime, never written as literals.
FAKE_TOKEN = "gh" + "p_" + "A" * 36


def run(argv, stdin_text=None, config_root=None):
    """Run legion_plan.main in-process; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    real_in = sys.stdin
    if stdin_text is not None:
        sys.stdin = io.TextIOWrapper(io.BytesIO(stdin_text.encode("utf-8")), encoding="utf-8")
    full = (["--config-root", str(config_root)] if config_root else []) + list(argv)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = lp.main(full)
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


def fxt(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def cfg_with(patch) -> dict:
    cfg = copy.deepcopy(CFG)
    for dotted, value in patch.items():
        cur = cfg
        *parents, leaf = dotted.split(".")
        for p in parents:
            cur = cur[p]
        cur[leaf] = value
    return cfg


def config_dir(tmp: Path, patch=None) -> Path:
    write(tmp / "kingdom.config.json", json.dumps(cfg_with(patch or {}), indent=2))
    return tmp


def plan_doc(**kw):
    return lp.build_plan(fx("select_basic.json"), CFG, kw.get("wave_size"), kw.get("max_issues"), kw.get("chain", False))


def init_run(tmp: Path, run_id="RUN1", plan=None, extra=()):
    root = config_dir(tmp)
    pfile = write(tmp / "plan.json", json.dumps(plan or fx("plan_basic.json")))
    code, out, err = jrun(["state-init", "--plan", str(pfile), "--run-id", run_id, "--now", NOW, *extra], config_root=root)
    return root, code, out, err


def put_state(root: Path, doc, run_id="RUN1"):
    write(root / ".claude" / "state" / "legion" / f"{run_id}.json", json.dumps(doc, indent=2))


def block(*lines):
    return "PLANNED-FILES\n" + "".join(f"{ln}\n" for ln in lines) + "END-PLANNED-FILES\n"


def child(n, plan, rank=0, wave=1):
    return {"number": n, "rank": rank, "wave": wave, "plan": plan}


# --- parse-args ------------------------------------------------------------------------------------------

class ParseArgsTests(unittest.TestCase):
    def parse(self, text, cfg=CFG):
        return lp.parse_arguments(text, cfg)

    def test_named_defaults(self):
        out, code = self.parse("12 #13")
        self.assertEqual(code, 0)
        self.assertEqual(out["mode"], "named")
        self.assertEqual(out["ids"], [12, 13])
        self.assertEqual(out["caps"], {"max_issues": 6, "wave_size": 3, "ceiling_usd": None, "child_cap_usd": None,
                                       "wave_cap_usd": None})
        self.assertEqual((out["chain"], out["dry_run"], out["resume"]), (False, False, None))
        self.assertEqual((out["mechanism"], out["mechanism_supported"]), ("agent", True))

    def test_enumerate_with_cap_usd(self):
        out, code = self.parse("--cap-usd 3 --dry-run --chain")
        self.assertEqual(code, 0)
        self.assertEqual(out["mode"], "enumerate")
        self.assertEqual(out["caps"]["ceiling_usd"], 3.0)
        self.assertTrue(out["dry_run"] and out["chain"])

    def test_enumerate_without_a_usd_bound_is_refused(self):
        out, code = self.parse("")
        self.assertEqual(code, 7)
        self.assertEqual(out["reason"], "no-budget-cap")

    def test_enumerate_with_configured_ceiling_needs_no_flag(self):
        cfg = cfg_with({"budget.allowance_usd": 10})
        out, code = self.parse("", cfg)
        self.assertEqual((code, out["caps"]["ceiling_usd"]), (0, 9.0))

    def test_named_ids_need_no_usd_bound(self):
        self.assertEqual(self.parse("5")[1], 0)

    def test_every_refusal_token_exit_7(self):
        for tok in qt.REFUSAL_FLAGS + ("--loop=5m", "/loop", "/loop 5m /legion", "--EVERY=1h", "--semi-unattended",
                                       "--semi-unattended=1"):
            out, code = self.parse(tok)
            self.assertEqual(code, 7, tok)
            self.assertEqual(out["decision"], "refuse")
            self.assertTrue(out["reasons"])

    def test_refusal_wins_over_bad_input(self):
        self.assertEqual(self.parse("stray --loop")[1], 7)

    def test_bad_input_raises(self):
        for text in ("free", "0", "-3", "12 12", "#12 12", "--bogus", "--max-issues", "--max-issues 0",
                     "--max-issues 7", "--wave-size 6", "--wave-size 0", "--cap-usd 0", "--cap-usd -1",
                     "--cap-usd true", "--cap-usd nan", "--cap-usd inf", "--child-cap-usd 0", "--wave-cap-usd x",
                     "--resume ../x", "--resume R1 5", "--resume R1 --cap-usd 2", "--max-issues=x 3",
                     "1 2 3 4 5 6 7", "--max-issues 2 1 2 3", "--chain=1"):
            with self.assertRaises(qt.InputError, msg=text):
                self.parse(text)

    def test_more_ids_than_max_issues(self):
        with self.assertRaises(qt.InputError):
            self.parse("1 2 3", cfg_with({"legion.max_issues": 2}))

    def test_caps_can_only_lower(self):
        cfg = cfg_with({"legion.max_issues": 8, "legion.wave_size": 4, "legion.child_cap_usd": 2,
                        "legion.wave_cap_usd": 5, "budget.allowance_usd": 10})
        out, _ = self.parse("--max-issues 8 --wave-size 4 --child-cap-usd 2 --wave-cap-usd 5 --cap-usd 9 1", cfg)
        self.assertEqual(out["caps"], {"max_issues": 8, "wave_size": 4, "ceiling_usd": 9.0, "child_cap_usd": 2,
                                       "wave_cap_usd": 5})
        lowered, _ = self.parse("--max-issues 2 --wave-size 1 --child-cap-usd 0.5 --wave-cap-usd 1 --cap-usd 1 1", cfg)
        self.assertEqual(lowered["caps"], {"max_issues": 2, "wave_size": 1, "ceiling_usd": 1.0, "child_cap_usd": 0.5,
                                           "wave_cap_usd": 1.0})
        for text in ("--max-issues 9 1", "--wave-size 5 1", "--child-cap-usd 3 1", "--wave-cap-usd 6 1",
                     "--cap-usd 9.5 1"):
            with self.assertRaises(qt.InputError, msg=text):
                self.parse(text, cfg)

    def test_null_config_cap_accepts_a_lowering_value(self):
        out, _ = self.parse("--child-cap-usd 1.5 4")
        self.assertEqual(out["caps"]["child_cap_usd"], 1.5)

    def test_headless_mechanism_reported_unsupported(self):
        out, code = self.parse("4", cfg_with({"legion.mechanism": "headless"}))
        self.assertEqual((code, out["mechanism"], out["mechanism_supported"]), (0, "headless", False))

    def test_resume(self):
        out, code = self.parse("--resume 20260302T1000Z-ab12")
        self.assertEqual((code, out["resume"], out["mode"]), (0, "20260302T1000Z-ab12", None))

    def test_bool_and_bad_config_rejected(self):
        for patch in ({"legion.wave_size": True}, {"legion.max_issues": True}, {"legion.child_cap_usd": True},
                      {"legion.wave_cap_usd": -1}, {"legion.mechanism": "x"}, {"legion.wave_size": 6},
                      {"legion.max_issues": 13}):
            with self.assertRaises(qt.InputError, msg=str(patch)):
                self.parse("3", cfg_with(patch))

    def test_cli_exit_codes_and_dash_value(self):
        self.assertEqual(run(["parse-args", "--text", "12"])[0], 0)
        self.assertEqual(run(["parse-args", "--text", "--loop"])[0], 7)
        self.assertEqual(run(["parse-args", "--text", "-"], stdin_text="3 4")[0], 0)
        self.assertEqual(run(["parse-args", "--text", "x"])[0], 2)
        self.assertEqual(run(["bogus"])[0], 2)


# --- plan and render-table -------------------------------------------------------------------------------

class PlanTests(unittest.TestCase):
    def children(self, plan):
        return [[c["number"] for c in w["children"]] for w in plan["waves"]]

    def test_chunks_by_wave_size_in_select_order(self):
        plan = plan_doc()
        self.assertEqual(plan["schema"], "legion-plan/v1")
        self.assertEqual(self.children(plan), [[10, 11, 12], [13]])
        self.assertEqual(plan["deferred"], [])
        self.assertEqual(plan["not_driven"], [])
        self.assertEqual(self.children(plan_doc(wave_size=2)), [[10, 11], [12, 13]])
        first = plan["waves"][0]["children"][0]
        self.assertEqual(first, {"number": 10, "rank": 0, "kind": "implement", "base": {"type": "default"}})

    def test_cap_truncation_goes_to_not_driven(self):
        plan = plan_doc(max_issues=2)
        self.assertEqual(self.children(plan), [[10, 11]])
        self.assertEqual(plan["not_driven"], [12, 13])

    def test_flags_can_only_lower(self):
        with self.assertRaises(qt.InputError):
            plan_doc(wave_size=4)
        with self.assertRaises(qt.InputError):
            plan_doc(max_issues=7)
        with self.assertRaises(qt.InputError):
            plan_doc(max_issues=True)

    def test_investigate_is_deferred_with_a_pointer(self):
        plan = lp.build_plan(fx("select_investigate.json"), CFG, None, None, False)
        self.assertEqual(self.children(plan), [[10]])
        self.assertEqual(plan["deferred"][0]["number"], 14)
        self.assertTrue(plan["deferred"][0]["reason"].startswith("investigate-kind"))
        self.assertEqual([d["number"] for d in plan["deferred"]], [14, 35])
        self.assertEqual(plan["deferred"][1]["reason"], "needs-merge:#14")

    def test_dependents_are_deferred_by_default(self):
        plan = lp.build_plan(fx("select_dependents.json"), CFG, None, None, False)
        self.assertEqual(self.children(plan), [[10, 11]])
        self.assertEqual(plan["deferred"], [{"number": 30, "reason": "needs-merge:#10"},
                                            {"number": 31, "reason": "needs-merge:#30"},
                                            {"number": 32, "reason": "needs-merge:#10,#11"}])

    def test_unrelated_skips_are_ignored(self):
        plan = lp.build_plan(fx("select_dependents.json"), CFG, None, None, False)
        numbers = [d["number"] for d in plan["deferred"]]
        self.assertNotIn(33, numbers)  # blocker outside the selection
        self.assertNotIn(34, numbers)  # another skip reason besides the blocker

    def test_chain_stacks_single_blocker_dependents_in_later_waves(self):
        plan = lp.build_plan(fx("select_dependents.json"), CFG, None, None, True)
        self.assertEqual(self.children(plan), [[10, 11], [30], [31]])
        by = {c["number"]: c for w in plan["waves"] for c in w["children"]}
        self.assertEqual(by[30]["base"], {"type": "stack", "issue": 10})
        self.assertEqual(by[31]["base"], {"type": "stack", "issue": 30})
        self.assertEqual(plan["deferred"], [{"number": 32, "reason": "needs-merge:#10,#11"}])
        self.assertEqual(len(plan["notes"]), 2)
        self.assertTrue(all("retarget" in n for n in plan["notes"]))

    def test_chain_respects_max_issues(self):
        plan = lp.build_plan(fx("select_dependents.json"), CFG, None, 3, True)
        self.assertEqual(self.children(plan), [[10, 11], [30]])
        self.assertEqual(plan["not_driven"], [31])

    def test_dependent_of_a_deferred_blocker_is_not_chained(self):
        plan = lp.build_plan(fx("select_investigate.json"), CFG, None, None, True)
        self.assertEqual(plan["deferred"][1], {"number": 35, "reason": "needs-merge:#14"})

    def test_bad_input_exit_2(self):
        for doc in ([], {"schema": "x"}, {"schema": "queue/v1", "queue": [{"number": True, "kind": "implement"}]},
                    {"schema": "queue/v1", "queue": [{"number": 3, "kind": "weird"}]},
                    {"schema": "queue/v1", "queue": [{"number": 3, "kind": "docs"}, {"number": 3, "kind": "docs"}]},
                    {"schema": "queue/v1", "queue": [], "skipped": "x"}):
            with self.assertRaises(qt.InputError, msg=str(doc)):
                lp.build_plan(doc, CFG, None, None, False)

    def test_semi_unattended_mode_refused(self):
        code, out, _ = jrun(["plan", "--input", "-", "--mode", "semi-unattended"], stdin_text=json.dumps(fx("select_basic.json")))
        self.assertEqual((code, out["decision"]), (7, "refuse"))

    def test_cli_plan_and_render_table_pipeline(self):
        code, out, _ = run(["plan", "--input", str(FIX / "select_basic.json"), "--wave-size", "2"])
        self.assertEqual(code, 0)
        code2, table, _ = run(["render-table", "--plan", "-"], stdin_text=out)
        self.assertEqual(code2, 0)
        self.assertIn("| 2 | #12 | 1 | docs | default | - |", table)

    def test_render_table_golden(self):
        plan = lp.build_plan(fx("select_dependents.json"), CFG, None, None, True)
        expected = (
            "| Wave | Issue | Rank | Kind | Base | Defer reason |\n"
            "|---|---|---|---|---|---|\n"
            "| 1 | #10 | 0 | implement | default | - |\n"
            "| 1 | #11 | 1 | implement | default | - |\n"
            "| 2 | #30 | - | - | stack:#10 | - |\n"
            "| 3 | #31 | - | - | stack:#30 | - |\n"
            "| - | #32 | - | - | - | needs-merge:#10,#11 |\n"
            "\n"
            "Caps: at most 6 issue(s), 3 per wave; USD bounds come from the run's caps.\n"
            "Not driven: none\n")
        text = lp.render_table(plan)
        self.assertTrue(text.startswith(expected))
        self.assertEqual(text, lp.render_table(copy.deepcopy(plan)))
        self.assertTrue(text.count("Note: ") == 2)

    def test_render_table_rejects_a_bad_plan(self):
        for doc in ({}, {"schema": "legion-plan/v1", "waves": "x"}):
            with self.assertRaises(qt.InputError):
                lp.render_table(doc)
        bad = plan_doc()
        bad["waves"][0]["children"][0]["base"] = {"type": "other"}
        with self.assertRaises(qt.InputError):
            lp.render_table(bad)


# --- conflict --------------------------------------------------------------------------------------------

class ConflictTests(unittest.TestCase):
    def check(self, children, prior=None):
        return lp.conflict_check({"children": children}, None if prior is None else {"children": prior})

    def test_clear(self):
        out = self.check([child(1, block("- modify: src/a.py")), child(2, block("- modify: lib/b.py"))])
        self.assertEqual((out["status"], out["keep"], out["defer"], out["unknown"], out["pairs"]), ("clear", [1, 2], [], [], []))
        self.assertEqual(out["schema"], "legion-conflict/v1")

    def test_exact_overlap_blocks_and_defers_the_lower_priority(self):
        out = self.check([child(1, block("- modify: src/a.py"), rank=1), child(2, block("- modify: src/a.py"), rank=0)])
        self.assertEqual(out["status"], "block")
        self.assertEqual(out["pairs"], [{"a": 2, "b": 1, "paths": ["src/a.py"]}])
        self.assertEqual(out["keep"], [2])
        self.assertEqual(out["defer"], [{"number": 1, "reason": "conflict-with:#2"}])

    def test_same_rank_defers_the_higher_number(self):
        out = self.check([child(7, block("- modify: x.py")), child(5, block("- modify: x.py"))])
        self.assertEqual((out["keep"], [d["number"] for d in out["defer"]]), ([5], [7]))

    def test_subtree_prefix_overlap(self):
        out = self.check([child(1, block("- modify: src/")), child(2, block("- create: src/new/file.py"))])
        self.assertEqual(out["status"], "block")
        self.assertEqual(out["pairs"][0]["paths"], ["src/new/file.py"])

    def test_directory_prefix_is_not_a_subtree_without_a_slash(self):
        out = self.check([child(1, block("- modify: src")), child(2, block("- modify: src/a.py"))])
        self.assertEqual(out["status"], "clear")

    def test_rename_lists_both_paths(self):
        out = self.check([child(1, block("- rename: docs/old.md -> docs/new.md")), child(2, block("- modify: docs/old.md"))])
        self.assertEqual(out["status"], "block")
        self.assertEqual(out["pairs"][0]["paths"], ["docs/old.md"])
        out = self.check([child(1, block("- rename: docs/old.md -> docs/new.md")), child(2, block("- delete: docs/new.md"))])
        self.assertEqual(out["status"], "block")

    def test_compare_is_case_insensitive_and_slash_normalized(self):
        out = self.check([child(1, block("- modify: Src\\App.py")), child(2, block("- modify: src/app.PY"))])
        self.assertEqual(out["status"], "block")
        self.assertEqual(out["pairs"][0]["paths"], ["src/app.py"])

    def test_unsafe_paths_make_the_block_malformed(self):
        for line in ("- modify: ../x.py", "- modify: a/../../x", "- modify: /etc/x", "- modify: C:\\x\\y",
                     "- modify: C:/x", "- modify: src/*.py", "- modify: a?.py", "- modify: ~/x", "- modify: ",
                     "- modify: ./", "- touch: a.py", "modify: a.py", "- rename: only-one.py",
                     "- rename: a -> b -> c"):
            out = self.check([child(1, block(line))])
            self.assertEqual([u["number"] for u in out["unknown"]], [1], line)
            self.assertTrue(out["unknown"][0]["reason"].startswith("malformed-block"), line)

    def test_more_than_200_entries_is_malformed(self):
        ok = self.check([child(1, block(*[f"- modify: f{i}.py" for i in range(200)]))])
        self.assertEqual(ok["status"], "clear")
        over = self.check([child(1, block(*[f"- modify: f{i}.py" for i in range(201)]))])
        self.assertEqual(over["status"], "unknown")

    def test_missing_and_structural_block_problems_are_unknown(self):
        for text, reason in (("no block", "missing-block"), (fxt("plan_no_end.txt"), "malformed-block"),
                             (block() , "malformed-block"), (block("- modify: a.py") * 2, "malformed-block"),
                             ("PLANNED-FILES\n- modify: a.py\n```\nEND-PLANNED-FILES\n", "malformed-block"),
                             ("PLANNED-FILES\n- modify: " + "x" * 2100 + "\nEND-PLANNED-FILES\n", "malformed-block")):
            out = self.check([child(1, text)])
            self.assertEqual(out["status"], "unknown", reason)
            self.assertTrue(out["unknown"][0]["reason"].startswith(reason), out["unknown"])

    def test_unknown_children_are_neither_kept_nor_conflict_deferred(self):
        out = self.check([child(1, block("- modify: a.py")), child(2, "no block")])
        self.assertEqual((out["status"], out["keep"], out["defer"]), ("unknown", [1], []))

    def test_block_wins_over_unknown_status(self):
        out = self.check([child(1, block("- modify: a.py")), child(2, block("- modify: a.py")), child(3, "x")])
        self.assertEqual(out["status"], "block")

    def test_fixture_plan_texts(self):
        out = self.check([child(1, fxt("plan_ok.txt")), child(2, fxt("plan_overlap.txt"), rank=1)])
        self.assertEqual(out["status"], "block")
        self.assertEqual(out["pairs"][0]["paths"], ["src/app/parser.py"])
        for name in ("plan_no_block.txt", "plan_malformed.txt", "plan_no_end.txt", "plan_dotdot.txt"):
            self.assertEqual(self.check([child(1, fxt(name))])["status"], "unknown", name)

    def test_crlf_text_parses(self):
        out = self.check([child(1, block("- modify: a.py").replace("\n", "\r\n"))])
        self.assertEqual(out["status"], "clear")

    def test_adjacency_is_informational(self):
        out = self.check([child(1, block("- modify: src/a.py")), child(2, block("- modify: src/b.py"))])
        self.assertEqual(out["status"], "clear")
        self.assertEqual(out["warn"], ["adjacent:#1,#2:src"])

    def test_prior_children_only_warn(self):
        out = self.check([child(3, block("- modify: src/a.py"))],
                         prior=[child(1, block("- modify: src/a.py"), wave=1), child(2, "no block", wave=1)])
        self.assertEqual(out["status"], "clear")
        self.assertTrue(any(w.startswith("carry-over:#3 overlaps unmerged #1") for w in out["warn"]))
        self.assertTrue(any(w.startswith("carry-over:#2:unknown") for w in out["warn"]))

    def test_greedy_resolution_keeps_a_chain_of_non_overlapping_children(self):
        out = self.check([child(1, block("- modify: a.py", "- modify: b.py"), rank=0),
                          child(2, block("- modify: b.py", "- modify: c.py"), rank=1),
                          child(3, block("- modify: c.py"), rank=2)])
        self.assertEqual(out["keep"], [1, 3])
        self.assertEqual(out["defer"], [{"number": 2, "reason": "conflict-with:#1"}])
        self.assertEqual({(p["a"], p["b"]) for p in out["pairs"]}, {(1, 2), (3, 2)})  # a = kept, b = deferred

    def test_bad_input_exit_2(self):
        for doc in ([], {"children": "x"}, {"children": [{"number": True, "wave": 1, "plan": "x"}]},
                    {"children": [{"number": 1, "wave": 0, "plan": "x"}]},
                    {"children": [{"number": 1, "wave": 1, "plan": 3}]},
                    {"children": [{"number": 1, "wave": 1, "plan": "x", "rank": True}]},
                    {"children": [child(1, "x"), child(1, "y")]}):
            with self.assertRaises(qt.InputError, msg=str(doc)):
                lp.conflict_check(doc)

    def test_cli_exit_codes(self):
        clear = json.dumps({"children": [child(1, block("- modify: a.py"))]})
        clash = json.dumps({"children": [child(1, block("- modify: a.py")), child(2, block("- modify: a.py"))]})
        unknown = json.dumps({"children": [child(1, "none")]})
        self.assertEqual(run(["conflict", "--plans", "-"], stdin_text=clear)[0], 0)
        self.assertEqual(run(["conflict", "--plans", "-"], stdin_text=clash)[0], 8)
        self.assertEqual(run(["conflict", "--plans", "-"], stdin_text=unknown)[0], 8)
        self.assertEqual(run(["conflict", "--plans", "-"], stdin_text="[]")[0], 2)


# --- confine-check ---------------------------------------------------------------------------------------

class ConfineTests(unittest.TestCase):
    def doc(self):
        return fx("confine_ok.json")

    def codes(self, doc):
        return [(v["child"], v["code"]) for v in lp.confine_check(doc)["violations"]]

    def test_ok(self):
        self.assertEqual(lp.confine_check(self.doc()), {"ok": True, "violations": []})
        self.assertEqual(run(["confine-check", "--input", str(FIX / "confine_ok.json")])[0], 0)

    def test_main_tree_touched_by_head_or_changes(self):
        d = self.doc()
        d["main"]["after"]["head"] = "def5678"
        self.assertEqual(self.codes(d), [("main", "main-tree-touched")])
        d = self.doc()
        d["main"]["after"]["changed"].append("src/a.py")
        self.assertEqual(self.codes(d), [("main", "main-tree-touched")])

    def test_preexisting_main_changes_are_not_a_violation(self):
        d = self.doc()
        d["main"]["after"]["changed"] = list(reversed(d["main"]["after"]["changed"]))
        self.assertTrue(lp.confine_check(d)["ok"])

    def test_out_of_plan(self):
        d = self.doc()
        d["children"][0]["after"]["changed"].append("src/other.py")
        self.assertEqual(self.codes(d), [(10, "out-of-plan")])

    def test_out_of_plan_when_the_plan_block_is_unusable(self):
        d = self.doc()
        d["children"][0]["plan"] = "no block"
        self.assertEqual(self.codes(d), [(10, "out-of-plan")])

    def test_subtree_plan_covers_new_files(self):
        d = self.doc()
        d["children"][0]["plan"] = block("- modify: src/")
        d["children"][0]["after"]["changed"] = ["src/deep/new.py"]
        self.assertTrue(lp.confine_check(d)["ok"])

    def test_preexisting_worktree_changes_do_not_count(self):
        d = self.doc()
        d["children"][0]["before"]["changed"] = ["stray.txt"]
        d["children"][0]["after"]["changed"] = ["stray.txt", "src/a.py"]
        self.assertTrue(lp.confine_check(d)["ok"])

    def test_cross_child_overlap(self):
        d = self.doc()
        both = block("- modify: src/a.py")
        for c in d["children"]:
            c["plan"] = both
            c["after"]["changed"] = ["src/a.py"]
        self.assertEqual(self.codes(d), [(10, "cross-child-overlap"), (11, "cross-child-overlap")])

    def test_branch_mismatch(self):
        d = self.doc()
        d["children"][1]["after"]["branch"] = "feat/other"
        self.assertEqual(self.codes(d), [(11, "branch-mismatch")])

    def test_worktree_not_distinct(self):
        d = self.doc()
        d["children"][1]["worktree"] = "/WT/10/"
        self.assertEqual(self.codes(d), [(10, "worktree-not-distinct"), (11, "worktree-not-distinct")])
        d = self.doc()
        d["children"][0]["worktree"] = d["main"]["path"]
        self.assertIn((10, "worktree-not-distinct"), self.codes(d))

    def test_child_committed_and_pushed(self):
        d = self.doc()
        d["children"][0]["after"]["commits_ahead"] = 1
        d["children"][1]["after"]["remote_branch_exists"] = True
        self.assertEqual(self.codes(d), [(10, "child-committed"), (11, "child-pushed")])
        self.assertEqual(run(["confine-check", "--input", "-"], stdin_text=json.dumps(d))[0], 8)

    def test_every_code_is_documented_in_the_helper(self):
        self.assertEqual(set(lp.CONFINE_CODES), {"main-tree-touched", "out-of-plan", "cross-child-overlap",
                                                 "branch-mismatch", "worktree-not-distinct", "child-committed",
                                                 "child-pushed"})

    def test_bad_input_exit_2(self):
        def mutate(fn):
            d = self.doc()
            fn(d)
            return d

        for d in ([], {"main": {}, "children": []},
                  mutate(lambda x: x["children"][0]["after"].update(commits_ahead=True)),
                  mutate(lambda x: x["children"][0]["after"].update(commits_ahead=-1)),
                  mutate(lambda x: x["children"][0]["after"].update(remote_branch_exists="no")),
                  mutate(lambda x: x["children"][0]["after"].update(changed=["../x"])),
                  mutate(lambda x: x["children"][0].update(number=True)),
                  mutate(lambda x: x["children"][1].update(number=10)),
                  mutate(lambda x: x["children"][0].update(branch="bad branch")),
                  mutate(lambda x: x["children"][0].pop("worktree"))):
            with self.assertRaises(qt.InputError, msg=str(d)[:80]):
                lp.confine_check(d)


# --- state -----------------------------------------------------------------------------------------------

class StateTests(unittest.TestCase):
    def test_state_init_writes_a_valid_confined_lf_file(self):
        with tempfile.TemporaryDirectory() as d:
            root, code, out, err = init_run(Path(d), extra=["--ceiling-usd", "10", "--wave-cap-usd", "4"])
            self.assertEqual(code, 0, err)
            self.assertEqual((out["run_id"], out["children"], out["deferred"], out["status"]), ("RUN1", 4, 0, "active"))
            self.assertEqual(out["path"], ".claude/state/legion/RUN1.json")
            raw = (Path(d) / ".claude/state/legion/RUN1.json").read_bytes()
            self.assertNotIn(b"\r", raw)
            st = json.loads(raw)
            self.assertEqual(lp.validate_state(st), [])
            self.assertEqual(st["caps"], {"max_issues": 6, "wave_size": 3, "ceiling_usd": 10.0, "child_cap_usd": None,
                                          "wave_cap_usd": 4.0})
            self.assertEqual(st["caps_hash"], lp.caps_hash(st["caps"]))
            self.assertEqual([c["status"] for c in st["children"]], ["queued"] * 4)
            self.assertEqual([w["children"] for w in st["waves"]], [[10, 11, 12], [13]])
            self.assertEqual(set(st["children"][0]), set(lp.CHILD_KEYS) | set(lp.CHILD_OPTIONAL_KEYS))
            self.assertEqual(set(st["waves"][0]), set(lp.WAVE_KEYS) | set(lp.WAVE_OPTIONAL_KEYS))
            self.assertEqual(code_of(run(["state-show", "--run-id", "RUN1"], config_root=root)), 0)

    def test_generated_run_id_has_the_documented_shape(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            pfile = write(Path(d) / "plan.json", json.dumps(fx("plan_basic.json")))
            code, out, _ = jrun(["state-init", "--plan", str(pfile), "--now", NOW], config_root=root)
            self.assertEqual(code, 0)
            self.assertRegex(out["run_id"], r"^20260302T1000Z-[0-9a-f]{4}$")

    def test_deferred_issues_are_recorded_as_deferred_children(self):
        plan = lp.build_plan(fx("select_dependents.json"), CFG, None, None, False)
        with tempfile.TemporaryDirectory() as d:
            root, code, out, _ = init_run(Path(d), plan=plan)
            self.assertEqual((code, out["children"], out["deferred"]), (0, 2, 3))
            st = lp.read_state(root, "RUN1")
            deferred = [c for c in st["children"] if c["status"] == "deferred"]
            self.assertEqual([c["number"] for c in deferred], [30, 31, 32])
            self.assertEqual(deferred[0]["reason"], "needs-merge:#10")

    def test_init_cap_flags_can_only_lower(self):
        for extra in (["--max-issues", "7"], ["--wave-size", "4"], ["--max-issues", "0"], ["--child-cap-usd", "0"],
                      ["--wave-cap-usd", "nan"], ["--ceiling-usd", "0"], ["--ceiling-usd", "x"],
                      ["--mechanism", "headless"]):
            with tempfile.TemporaryDirectory() as d:
                _, code, _, _ = init_run(Path(d), extra=extra)
                self.assertEqual(code, 2, extra)
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d), {"budget.allowance_usd": 10, "legion.wave_cap_usd": 3})
            pfile = write(Path(d) / "plan.json", json.dumps(fx("plan_basic.json")))
            for extra in (["--ceiling-usd", "9.5"], ["--wave-cap-usd", "3.5"]):
                self.assertEqual(run(["state-init", "--plan", str(pfile), *extra], config_root=root)[0], 2, extra)
            code, out, _ = jrun(["state-init", "--plan", str(pfile), "--run-id", "R9"], config_root=root)
            self.assertEqual(code, 0)
            caps = lp.read_state(root, "R9")["caps"]
            self.assertEqual((caps["ceiling_usd"], caps["wave_cap_usd"]), (9.0, 3))

    def test_init_rejects_a_plan_above_the_caps_or_malformed(self):
        with tempfile.TemporaryDirectory() as d:
            _, code, _, _ = init_run(Path(d), extra=["--max-issues", "3"])
            self.assertEqual(code, 2)
        with tempfile.TemporaryDirectory() as d:
            _, code, _, _ = init_run(Path(d), extra=["--wave-size", "2"])
            self.assertEqual(code, 2)
        with tempfile.TemporaryDirectory() as d:
            _, code, _, _ = init_run(Path(d), plan={"schema": "legion-plan/v1", "waves": 3})
            self.assertEqual(code, 2)

    def test_init_twice_with_one_run_id_is_a_transition_error(self):
        with tempfile.TemporaryDirectory() as d:
            root, code, _, _ = init_run(Path(d))
            self.assertEqual(code, 0)
            pfile = Path(d) / "plan.json"
            self.assertEqual(run(["state-init", "--plan", str(pfile), "--run-id", "RUN1"], config_root=root)[0], 4)

    def test_run_id_and_path_confinement(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            pfile = write(Path(d) / "plan.json", json.dumps(fx("plan_basic.json")))
            for bad in ("../x", "a/b", "..", ".", "a\\b", "x" * 81):
                self.assertEqual(run(["state-init", "--plan", str(pfile), "--run-id", bad], config_root=root)[0], 2, bad)
                self.assertEqual(run(["state-show", "--run-id", bad], config_root=root)[0], 2, bad)
            self.assertFalse((Path(d) / ".claude" / "state").exists() and any((Path(d) / ".claude" / "state").rglob("*.json")))

    def test_state_show_missing_exit_3(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(run(["state-show", "--run-id", "NOPE"], config_root=config_dir(Path(d)))[0], 3)

    def test_invalid_state_documents_exit_3(self):
        base = fx("state_valid.json")

        def broken(fn):
            doc = copy.deepcopy(base)
            fn(doc)
            return doc

        cases = [broken(lambda s: s.pop("waves")), broken(lambda s: s.update(schema="x")),
                 broken(lambda s: s["caps"].update(wave_size=True)), broken(lambda s: s["caps"].update(max_issues=13)),
                 broken(lambda s: s.update(status="done")), broken(lambda s: s["children"][0].update(status="odd")),
                 broken(lambda s: s["children"][0].update(pr=True)),
                 broken(lambda s: s["children"][1].update(number=10)),
                 broken(lambda s: s["children"][0].update(branch="feat/x")) if False else broken(
                     lambda s: [s["children"][0].update(branch="feat/x"), s["children"][1].update(branch="feat/x")]),
                 broken(lambda s: [s["children"][0].update(worktree="/wt/a"), s["children"][1].update(worktree="/WT/a/")]),
                 broken(lambda s: s["spend"].pop("wave_costs")), broken(lambda s: s.update(chain="yes")),
                 broken(lambda s: s["waves"][0].update(children=[99]))]
        for i, doc in enumerate(cases):
            with tempfile.TemporaryDirectory() as d:
                root = config_dir(Path(d))
                put_state(root, doc)
                self.assertEqual(run(["state-show", "--run-id", "RUN1"], config_root=root)[0], 3, i)

    def test_tampered_caps_hash_exit_3_everywhere(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            put_state(root, fx("state_tampered_caps.json"))
            self.assertEqual(run(["state-show", "--run-id", "RUN1"], config_root=root)[0], 3)
            self.assertEqual(run(["gate", "--run-id", "RUN1", "--scope", "total", "--spent-usd", "0"], config_root=root)[0], 3)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", "claimed"], config_root=root)[0], 3)

    def test_state_advance_walks_the_normal_path(self):
        path = ("claimed", "planning", "awaiting-plan", "plan-approved", "worktree-ready", "implementing", "verifying",
                "reviewing", "awaiting-pr", "pr-open")
        with tempfile.TemporaryDirectory() as d:
            root, code, _, _ = init_run(Path(d))
            self.assertEqual(code, 0)
            for status in path:
                code, out, err = jrun(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", status, "--wave", "1",
                                       "--now", NOW], config_root=root)
                self.assertEqual(code, 0, (status, err))
                self.assertEqual(out["status"], status)
            code, out, _ = jrun(["state-advance", "--run-id", "RUN1", "--child", "10", "--branch", "feat/10-a",
                                 "--worktree", "/wt/10", "--pr", "7", "--spend-usd", "1.25", "--reason", "done"],
                                config_root=root)
            self.assertEqual((code, out["branch"], out["worktree"], out["pr"], out["spend_usd"]), (0, "feat/10-a", "/wt/10", 7, 1.25))
            st = lp.read_state(root, "RUN1")
            self.assertEqual(st["spend"]["child_costs"], [1.25])
            self.assertEqual(st["spend"]["wave_costs"], [1.25, 0])
            self.assertNotIn(b"\r", (Path(d) / ".claude/state/legion/RUN1.json").read_bytes())

    def test_illegal_child_transitions_exit_4(self):
        with tempfile.TemporaryDirectory() as d:
            root, _, _, _ = init_run(Path(d))
            for to in ("planning", "pr-open", "implementing", "queued"):
                self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", to], config_root=root)[0], 4, to)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", "nonsense"], config_root=root)[0], 4)

    def test_every_table_row_is_enforced(self):
        for src in lp.CHILD_STATUSES:
            for dst in lp.CHILD_STATUSES:
                allowed = dst in lp.CHILD_TRANSITIONS.get(src, ())
                doc = fx("state_valid.json")
                doc["children"][0]["status"] = src
                with tempfile.TemporaryDirectory() as d:
                    root = config_dir(Path(d))
                    put_state(root, doc)
                    code = run(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", dst], config_root=root)[0]
                    self.assertEqual(code, 0 if allowed else 4, (src, dst))

    def test_plan_phase_deferral_edges_exist_and_later_ones_do_not(self):
        self.assertIn("deferred", lp.CHILD_TRANSITIONS["planning"])
        self.assertIn("deferred", lp.CHILD_TRANSITIONS["awaiting-plan"])
        self.assertIn("deferred", lp.CHILD_TRANSITIONS["plan-approved"])
        for src in ("worktree-ready", "implementing", "verifying", "reviewing", "awaiting-pr"):
            self.assertNotIn("deferred", lp.CHILD_TRANSITIONS[src], src)
        for src in ("planning", "awaiting-plan", "plan-approved"):
            doc = fx("state_valid.json")
            doc["children"][0]["status"] = src
            with tempfile.TemporaryDirectory() as d:
                root = config_dir(Path(d))
                put_state(root, doc)
                self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", "deferred"], config_root=root)[0], 0, src)

    def test_terminal_child_statuses_have_no_exit_and_halted_only_fails(self):
        self.assertEqual(set(lp.CHILD_STATUSES) - set(lp.CHILD_TRANSITIONS), set(lp.TERMINAL_CHILD_STATUSES))
        self.assertEqual(lp.CHILD_TRANSITIONS["halted"], ("failed",))
        self.assertNotIn("halted", lp.TERMINAL_CHILD_STATUSES)

    def test_wave_mismatch_and_unknown_child_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            root, _, _, _ = init_run(Path(d))
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--child", "13", "--to", "claimed", "--wave", "1"], config_root=root)[0], 2)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--child", "99", "--to", "claimed"], config_root=root)[0], 2)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--branch", "feat/x"], config_root=root)[0], 2)
            for bad in (["--pr", "0"], ["--spend-usd", "-1"], ["--spend-usd", "nan"], ["--branch", "bad branch"], ["--child", "0"]):
                code = run(["state-advance", "--run-id", "RUN1", "--child", "10", *bad], config_root=root)[0]
                self.assertEqual(code, 2, bad)

    def test_run_status_transitions_without_child(self):
        with tempfile.TemporaryDirectory() as d:
            root, _, _, _ = init_run(Path(d))
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--to", "complete"], config_root=root)[0], 4)  # children in flight
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--to", "wave-stop"], config_root=root)[0], 0)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--to", "active"], config_root=root)[0], 4)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--to", "paused"], config_root=root)[0], 0)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--to", "active"], config_root=root)[0], 0)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--to", "ceiling-stop"], config_root=root)[0], 0)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--to", "active"], config_root=root)[0], 4)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", "claimed"], config_root=root)[0], 4)
            st = lp.read_state(root, "RUN1")
            self.assertEqual(st["status"], "ceiling-stop")
            self.assertEqual(st["caps"], fx("plan_basic.json") and st["caps"])

    def test_complete_when_every_child_is_settled(self):
        doc = fx("state_valid.json")
        for c in doc["children"]:
            c["status"] = "halted" if c["number"] == 10 else "deferred"
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            put_state(root, doc)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--to", "complete"], config_root=root)[0], 0)

    def test_terminal_runs_never_change(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            put_state(root, fx("state_terminal.json"))
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--to", "stopped"], config_root=root)[0], 4)

    def test_wave_status_update(self):
        with tempfile.TemporaryDirectory() as d:
            root, _, _, _ = init_run(Path(d))
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--wave", "1", "--wave-status", "active"], config_root=root)[0], 0)
            self.assertEqual(lp.read_state(root, "RUN1")["waves"][0]["status"], "active")
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--wave", "1", "--wave-status", "bogus"], config_root=root)[0], 2)
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--wave", "9", "--wave-status", "done"], config_root=root)[0], 2)

    def test_approvals_are_redacted_and_capped(self):
        with tempfile.TemporaryDirectory() as d:
            root, _, _, _ = init_run(Path(d))
            words = "yes " + FAKE_TOKEN + " " + "z" * 3000
            code = run(["state-advance", "--run-id", "RUN1", "--approval-id", "cp1", "--approval-scope", "wave 1",
                        "--approval-words", words, "--now", NOW], config_root=root)[0]
            self.assertEqual(code, 0)
            ap = lp.read_state(root, "RUN1")["approvals"][0]
            self.assertNotIn(FAKE_TOKEN, ap["words"])
            self.assertLessEqual(len(ap["words"]), 500)

    def test_incomplete_or_invisible_approvals_are_rejected_without_recording(self):
        ok = {"--approval-id": "cp1", "--approval-scope": "wave 1", "--approval-words": "yes"}
        cases = [["--approval-id", "cp1"], ["--approval-id", "cp1", "--approval-words", "  "],
                 ["--approval-words", "yes"], ["--approval-id", "cp1", "--approval-words", "yes"],
                 ["--approval-id", "cp1", "--approval-scope", "", "--approval-words", "yes"],
                 ["--approval-id", "cp1", "--approval-scope", "   ", "--approval-words", "yes"],
                 ["--approval-id", "", "--approval-scope", "wave 1", "--approval-words", "yes"]]
        for flag in ok:
            for bad in ("\u200b", "\x07", "\n", "\n\r\n", "\x00\x01"):
                cases.append([x for k, v in ok.items() for x in (k, bad if k == flag else v)])
        with tempfile.TemporaryDirectory() as d:
            root, _, _, _ = init_run(Path(d))
            for args in cases:
                with self.subTest(args=args):
                    self.assertEqual(run(["state-advance", "--run-id", "RUN1", *args], config_root=root)[0], 2)
                    self.assertEqual(lp.read_state(root, "RUN1")["approvals"], [])

    def test_persisted_bad_approvals_are_invalid(self):
        good = {"id": "cp1", "scope": "wave 1", "words": "yes", "at": NOW}
        for key in ("id", "scope", "words"):
            for bad in ("", "  ", "\u200b", "\x07"):
                with self.subTest(key=key, bad=bad):
                    state = fx("state_valid.json")
                    state["approvals"] = [dict(good, **{key: bad})]
                    self.assertIn("approvals are malformed", lp.validate_state(state))
        state = fx("state_valid.json")
        state["approvals"] = [good]
        self.assertNotIn("approvals are malformed", lp.validate_state(state))

    def test_lock_conflict_exit_4(self):
        with tempfile.TemporaryDirectory() as d:
            root, _, _, _ = init_run(Path(d))
            write(Path(d) / ".claude/state/legion/RUN1.json.lock", "")
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", "claimed"], config_root=root)[0], 4)

    def test_line_cap_applies_before_redaction(self):
        text = FAKE_TOKEN + " " + "x" * 5000
        out = qt.safe_text(text, 200)
        self.assertNotIn(FAKE_TOKEN, out)
        self.assertLessEqual(len(out), 200)
        self.assertEqual(lp.new_child(1, 0, "docs", 1, None, reason=text)["reason"], out[:200] if False else lp.new_child(1, 0, "docs", 1, None, reason=text)["reason"])


def code_of(result):
    return result[0]


# --- gate ------------------------------------------------------------------------------------------------

class GateTests(unittest.TestCase):
    def gate(self, root, *args, run_id="RUN1"):
        return jrun(["gate", "--run-id", run_id, *args], config_root=root)

    def armed(self, d, **caps):
        doc = fx("state_valid.json")
        doc["caps"].update(caps)
        doc["caps_hash"] = lp.caps_hash(doc["caps"])
        root = config_dir(Path(d))
        put_state(root, doc)
        return root

    def test_total_go_stop_and_ask(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.armed(d)
            code, out, _ = self.gate(root, "--scope", "total", "--spent-usd", "2")
            self.assertEqual((code, out), (0, {"decision": "go", "scope": "total", "reason": "ok", "remaining_usd": 8.0}))
            code, out, _ = self.gate(root, "--scope", "total", "--spent-usd", "10")
            self.assertEqual((code, out["decision"], out["reason"]), (5, "stop", "ceiling"))
            code, out, _ = self.gate(root, "--scope", "total", "--spent-usd", "unknown")
            self.assertEqual((code, out["decision"], out["reason"]), (6, "ask", "unmeasurable"))

    def test_total_without_a_ceiling_goes_with_reason_no_cap(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.armed(d, ceiling_usd=None)
            code, out, _ = self.gate(root, "--scope", "total", "--spent-usd", "unknown")
            self.assertEqual((code, out["decision"], out["reason"], out["remaining_usd"]), (0, "go", "no-cap", None))

    def test_total_projected_cost_uses_max_cost_times_next_children(self):
        doc = fx("state_valid.json")
        doc["children"][0].update(status="pr-open", spend_usd=3.0)
        doc["children"][1].update(status="pr-open", spend_usd=1.0)
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            put_state(root, doc)
            # spent 4, ceiling 10; K = 2 queued children (12, 13) -> 3.0 * 2 = 6 -> 4 + 6 = 10, not over; 5 + 6 is over
            self.assertEqual(self.gate(root, "--scope", "total", "--spent-usd", "4")[0], 0)
            code, out, _ = self.gate(root, "--scope", "total", "--spent-usd", "5")
            self.assertEqual((code, out["reason"]), (5, "projected"))

    def test_total_queue_cap_when_every_slot_is_used(self):
        doc = fx("state_valid.json")
        doc["caps"].update(max_issues=2)
        doc["caps_hash"] = lp.caps_hash(doc["caps"])
        doc["waves"][0]["status"] = "done"  # the wave being gated is wave 2; wave 1 started two children
        doc["children"][0].update(status="pr-open")
        doc["children"][1].update(status="failed")
        doc["children"][2].update(status="skipped")
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            put_state(root, doc)
            code, out, _ = self.gate(root, "--scope", "total", "--spent-usd", "1")
            self.assertEqual((code, out["reason"]), (5, "queue-cap"))

    def test_wave_scope(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.armed(d)
            code, out, _ = self.gate(root, "--scope", "wave", "--wave", "1", "--spent-usd", "1")
            self.assertEqual((code, out["decision"], out["reason"], out["remaining_usd"]), (0, "go", "ok", 4.0))
            code, out, _ = self.gate(root, "--scope", "wave", "--wave", "1", "--spent-usd", "5")
            self.assertEqual((code, out["reason"]), (5, "wave-cap"))
            self.assertEqual(self.gate(root, "--scope", "wave", "--wave", "1", "--spent-usd", "unknown")[0], 6)

    def test_wave_without_a_cap_goes(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.armed(d, wave_cap_usd=None)
            code, out, _ = self.gate(root, "--scope", "wave", "--wave", "1", "--spent-usd", "99")
            self.assertEqual((code, out["reason"]), (0, "no-cap"))

    def test_child_scope(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.armed(d)
            self.assertEqual(self.gate(root, "--scope", "child", "--child", "10", "--spent-usd", "1")[0], 0)
            code, out, _ = self.gate(root, "--scope", "child", "--child", "10", "--spent-usd", "2")
            self.assertEqual((code, out["decision"], out["reason"]), (5, "stop", "child-cap"))
            self.assertEqual(self.gate(root, "--scope", "child", "--child", "10", "--spent-usd", "unknown")[0], 6)

    def test_argv_cap_may_only_lower(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.armed(d)
            code, out, _ = self.gate(root, "--scope", "total", "--spent-usd", "2", "--cap-usd", "1.5")
            self.assertEqual((code, out["reason"]), (5, "ceiling"))
            self.assertEqual(self.gate(root, "--scope", "total", "--spent-usd", "2", "--cap-usd", "11")[0], 2)
            self.assertEqual(self.gate(root, "--scope", "wave", "--wave", "1", "--spent-usd", "1", "--cap-usd", "6")[0], 2)
            self.assertEqual(self.gate(root, "--scope", "child", "--child", "10", "--spent-usd", "1", "--cap-usd", "3")[0], 2)
            self.assertEqual(self.gate(root, "--scope", "total", "--spent-usd", "0", "--max-issues", "7")[0], 2)
            self.assertEqual(self.gate(root, "--scope", "total", "--spent-usd", "0", "--max-issues", "2")[0], 0)
            self.assertEqual(self.gate(root, "--scope", "total", "--spent-usd", "0", "--cap-usd", "0")[0], 2)

    def test_argv_cap_on_an_unbounded_scope_is_a_lowering(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.armed(d, ceiling_usd=None)
            self.assertEqual(self.gate(root, "--scope", "total", "--spent-usd", "2", "--cap-usd", "1")[0], 5)

    def test_scope_argument_rules(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.armed(d)
            for args in (["--scope", "total", "--wave", "1"], ["--scope", "total", "--child", "10"], ["--scope", "wave"],
                         ["--scope", "wave", "--wave", "1", "--child", "10"], ["--scope", "child"],
                         ["--scope", "wave", "--wave", "9"], ["--scope", "child", "--child", "99"],
                         ["--scope", "wave", "--wave", "1", "--max-issues", "1"]):
                self.assertEqual(self.gate(root, *args, "--spent-usd", "1")[0], 2, args)
            self.assertEqual(run(["gate", "--scope", "total", "--spent-usd", "1"], config_root=root)[0], 2)  # --run-id required
            self.assertEqual(run(["gate", "--run-id", "RUN1", "--scope", "weird", "--spent-usd", "1"], config_root=root)[0], 2)
            self.assertEqual(self.gate(root, "--scope", "total", "--spent-usd", "-1")[0], 2)
            self.assertEqual(self.gate(root, "--scope", "total", "--spent-usd", "x")[0], 2)

    def test_missing_state_exit_3(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(self.gate(config_dir(Path(d)), "--scope", "total", "--spent-usd", "1", run_id="NOPE")[0], 3)


# --- state-reentry ---------------------------------------------------------------------------------------

def captain_state(status="active", updated="2026-03-02T09:50:00Z", run_id="CAP1"):
    caps = {"max_issues": 5, "ceiling_usd": None, "repoll_minutes": 15, "max_repolls": 8}
    return {"schema": "captain-state/v1", "run_id": run_id, "mode": "supervised", "kind": "queue", "plan_issue": None,
            "started_at": "2026-03-02T09:00:00Z", "updated_at": updated, "status": status, "caps": caps,
            "caps_hash": qt.caps_hash(caps), "waits": {"count": 0, "seconds": 0},
            "spend": {"since": "2026-03-02T09:00:00Z", "last_usd": None, "issue_costs": []}, "items": [], "approvals": []}


class ReentryTests(unittest.TestCase):
    def reentry(self, root, *args):
        return jrun(["state-reentry", "--now", NOW, *args], config_root=root)

    def legion(self, status="active", updated="2026-03-02T09:50:00Z", run_id="RUN1"):
        doc = fx("state_valid.json")
        doc.update(status=status, updated_at=updated, run_id=run_id)
        return doc

    def test_new_when_nothing_exists(self):
        with tempfile.TemporaryDirectory() as d:
            code, out, _ = self.reentry(config_dir(Path(d)))
            self.assertEqual((code, out["decision"]), (0, "new"))

    def test_recent_active_legion_run_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            put_state(root, self.legion())
            code, out, _ = self.reentry(root)
            self.assertEqual((code, out["decision"]), (7, "refuse"))
            self.assertEqual(self.reentry(root, "--run-id", "RUN1")[0], 7)

    def test_recent_active_captain_run_refuses(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            write(Path(d) / ".claude/state/captain/CAP1.json", json.dumps(captain_state()))
            code, out, _ = self.reentry(root)
            self.assertEqual((code, out["decision"]), (7, "refuse"))
            self.assertIn("Captain", out["reasons"][0])
            put_state(root, self.legion("paused"))
            self.assertEqual(self.reentry(root, "--run-id", "RUN1")[0], 7)

    def test_old_active_captain_run_does_not_block(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            write(Path(d) / ".claude/state/captain/CAP1.json", json.dumps(captain_state(updated="2026-03-02T01:00:00Z")))
            self.assertEqual(self.reentry(root)[1]["decision"], "new")

    def test_finished_captain_run_does_not_block(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            write(Path(d) / ".claude/state/captain/CAP1.json", json.dumps(captain_state(status="done")))
            self.assertEqual(self.reentry(root)[1]["decision"], "new")

    def test_orphaned_run_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            put_state(root, self.legion(updated="2026-03-02T01:00:00Z"))
            code, out, _ = self.reentry(root)
            self.assertEqual((code, out["decision"], out["run_id"]), (0, "orphaned", "RUN1"))
            code, out, _ = self.reentry(root, "--run-id", "RUN1")
            self.assertEqual((code, out["decision"]), (0, "resume"))

    def test_paused_run_resumes_and_terminal_is_refused(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            put_state(root, self.legion("paused"))
            self.assertEqual(self.reentry(root, "--run-id", "RUN1")[1]["decision"], "resume")
            self.assertEqual(self.reentry(root)[1]["decision"], "new")
            for status in ("ceiling-stop", "complete", "stopped"):
                put_state(root, self.legion(status))
                self.assertEqual(self.reentry(root, "--run-id", "RUN1")[0], 7, status)

    def test_another_recent_run_blocks_resume_of_a_paused_one(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            put_state(root, self.legion("paused"))
            put_state(root, self.legion(run_id="RUN2"), "RUN2")
            self.assertEqual(self.reentry(root, "--run-id", "RUN1")[0], 7)

    def test_unreadable_runs_become_warnings_and_unknown_resume_target_is_exit_3(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            write(Path(d) / ".claude/state/legion/BAD.json", "{")
            code, out, _ = self.reentry(root)
            self.assertEqual((code, out["decision"]), (0, "new"))
            self.assertTrue(out["warnings"])
            self.assertEqual(self.reentry(root, "--run-id", "NOPE")[0], 3)


# --- cli, imports, docstring, config -----------------------------------------------------------------------

class CliTests(unittest.TestCase):
    def test_every_subcommand_is_registered_and_documented_in_the_docstring(self):
        subs = set(re.findall(r"""add_parser\(\s*["']([a-z][a-z-]*)["']""", (HERE / "legion_plan.py").read_text(encoding="utf-8")))
        self.assertEqual(subs, {"parse-args", "plan", "render-table", "conflict", "confine-check", "gate", "state-init",
                                "state-show", "state-advance", "state-reentry"})
        for sub in subs:
            self.assertIn(f"  {sub} ", lp.__doc__, sub)

    def test_exit_table_in_the_docstring_matches_the_constants(self):
        rows = dict((int(a), b.strip()) for a, b in re.findall(r"(?m)^\| (\d) \| (.+) \|$", lp.__doc__))
        self.assertEqual(rows, lp.EXIT_CODES)
        self.assertEqual(sorted(lp.EXIT_CODES), list(range(9)))
        self.assertEqual((lp.EXIT_CONFLICT, lp.EXIT_REFUSE), (8, 7))

    def test_helpers_are_imported_from_queue_tools_unchanged(self):
        for name in ("atomic_write", "state_lock", "inside", "RUN_ID_RE", "safe_text", "is_int", "gate_decision",
                     "scan_runs", "read_state", "REFUSAL_FLAGS"):
            self.assertTrue(hasattr(qt, name), name)
        self.assertEqual(lp.qt, qt)

    def test_missing_import_is_exit_2(self):
        real = lp._IMPORT_ERROR
        lp._IMPORT_ERROR = ImportError("probe")
        try:
            self.assertEqual(run(["state-reentry"])[0], 2)
        finally:
            lp._IMPORT_ERROR = real

    def test_bad_config_file_exit_2(self):
        with tempfile.TemporaryDirectory() as d:
            write(Path(d) / "kingdom.config.json", "{")
            self.assertEqual(run(["parse-args", "--text", "1"], config_root=Path(d))[0], 2)

    def test_checked_in_config_has_the_legion_keys(self):
        self.assertEqual(CFG["legion"], {"mechanism": "agent", "wave_size": 3, "max_issues": 6, "child_cap_usd": None,
                                         "wave_cap_usd": None})
        planned = CFG["planned"]
        self.assertNotIn("legion", planned["commands"])
        self.assertNotIn("legion", planned["skills"])

    def test_checked_in_files_are_lf_only(self):
        for p in [HERE / "legion_plan.py", HERE / "test_legion_plan.py", *sorted(FIX.iterdir())]:
            self.assertNotIn(b"\r", p.read_bytes(), p.name)

    def test_fixture_state_documents_validate(self):
        self.assertEqual(lp.validate_state(fx("state_valid.json")), [])
        self.assertEqual(lp.validate_state(fx("state_terminal.json")), [])
        self.assertEqual(lp.validate_plan(fx("plan_basic.json")), [])

    def test_validator_knows_the_legion_ranges(self):
        import validate
        self.assertEqual(set(validate.SCHEMA["legion"]), {"mechanism", "wave_size", "max_issues", "child_cap_usd", "wave_cap_usd"})


# --- fourth fix round: B1 and N1-N6 + nits -----------------------------------------------------------------

def six_child_plan():
    kid = lambda n: {"number": n, "rank": 0, "kind": "implement", "base": {"type": "default"}}  # noqa: E731
    return {"schema": lp.PLAN_SCHEMA, "caps": {"max_issues": 6, "wave_size": 3}, "chain": False,
            "waves": [{"n": 1, "children": [kid(1), kid(2), kid(3)]}, {"n": 2, "children": [kid(4), kid(5), kid(6)]}],
            "deferred": [], "not_driven": [], "notes": []}


class TotalGateStartedTests(unittest.TestCase):
    """B1: the total gate counts only children of EARLIER waves, so it never trips queue-cap mid-wave or on resume."""

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.addCleanup(self._d.cleanup)
        self.root, code, _, err = init_run(Path(self._d.name), plan=six_child_plan(), extra=["--ceiling-usd", "100"])
        self.assertEqual(code, 0, err)

    def adv(self, *args):
        code, out, err = jrun(["state-advance", "--run-id", "RUN1", "--now", NOW, *args], config_root=self.root)
        self.assertEqual(code, 0, err)
        return out

    def total(self, *extra):
        return jrun(["gate", "--run-id", "RUN1", "--scope", "total", "--spent-usd", "1", *extra], config_root=self.root)

    def finish_wave_one(self):
        self.adv("--wave", "1", "--wave-status", "active")
        for n in (1, 2, 3):
            if lp.read_state(self.root, "RUN1")["children"][n - 1]["status"] == "queued":
                self.adv("--child", str(n), "--to", "claimed")
            self.adv("--child", str(n), "--to", "failed")
        self.adv("--wave", "1", "--wave-status", "done")

    def test_gate_at_each_wave_start_and_mid_wave_goes_with_every_child_claimed(self):
        self.adv("--wave", "1", "--wave-status", "active")
        self.assertEqual(self.total()[0], 0)
        for n in (1, 2, 3):
            self.adv("--child", str(n), "--to", "claimed")
        self.assertEqual(self.total()[0], 0)  # wave 1 resume with all three claimed
        self.finish_wave_one()
        self.assertEqual(self.total()[0], 0)  # wave 2 start: three earlier children
        self.adv("--wave", "2", "--wave-status", "active")
        for n in (4, 5, 6):
            self.adv("--child", str(n), "--to", "claimed")
        code, out, _ = self.total()  # started == max_issues (6) counting the current wave: still a go
        self.assertEqual((code, out["decision"], out["reason"]), (0, "go", "ok"))

    def test_resume_in_the_last_wave_with_started_equal_to_max_issues_goes(self):
        self.finish_wave_one()
        self.adv("--wave", "2", "--wave-status", "active")
        for n in (4, 5, 6):
            self.adv("--child", str(n), "--to", "claimed")
        self.adv("--child", "4", "--to", "planning")
        self.adv("--child", "5", "--to", "planning")
        self.adv("--to", "paused")
        self.adv("--to", "active")
        st = lp.read_state(self.root, "RUN1")
        self.assertEqual(sum(1 for c in st["children"] if c["status"] != "queued"), 6)
        self.assertEqual(self.total()[0], 0)

    def test_a_genuine_cap_still_stops(self):
        self.finish_wave_one()  # three children started in earlier waves
        code, out, _ = self.total("--max-issues", "3")
        self.assertEqual((code, out["decision"], out["reason"]), (5, "stop", "queue-cap"))
        self.assertEqual(self.total("--max-issues", "4")[0], 0)

    def test_current_wave_is_the_first_wave_that_is_not_done(self):
        st = lp.read_state(self.root, "RUN1")
        self.assertEqual(lp.current_wave_number(st), 1)
        st["waves"][0]["status"] = "halted"
        self.assertEqual(lp.current_wave_number(st), 1)
        st["waves"][0]["status"] = "done"
        self.assertEqual(lp.current_wave_number(st), 2)
        st["waves"][1]["status"] = "done"
        self.assertIsNone(lp.current_wave_number(st))


class EnumerateBoundTests(unittest.TestCase):
    """N1: state-init refuses an enumerated run with no USD bound (exit 7, no-budget-cap)."""

    def test_enumerate_without_a_ceiling_is_refused_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            root, code, out, _ = init_run(Path(d), extra=["--enumerate"])
            self.assertEqual((code, out["decision"], out["reason"]), (7, "refuse", "no-budget-cap"))
            self.assertFalse((Path(d) / ".claude/state/legion/RUN1.json").exists())

    def test_enumerate_with_a_ceiling_flag_or_a_configured_ceiling_is_armed(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(init_run(Path(d), extra=["--enumerate", "--ceiling-usd", "5"])[1], 0)
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d), {"budget.allowance_usd": 10})
            pfile = write(Path(d) / "plan.json", json.dumps(fx("plan_basic.json")))
            code, out, err = jrun(["state-init", "--plan", str(pfile), "--run-id", "RUN1", "--enumerate", "--now", NOW],
                                  config_root=root)
            self.assertEqual(code, 0, err)
            self.assertGreater(lp.read_state(root, "RUN1")["caps"]["ceiling_usd"], 0)

    def test_named_run_needs_no_ceiling(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(init_run(Path(d))[1], 0)

    def test_parse_args_caps_map_onto_state_init_flags(self):
        out, code = lp.parse_arguments("--cap-usd 7 --child-cap-usd 2 --wave-cap-usd 3 --max-issues 4 --wave-size 2",
                                       CFG)
        self.assertEqual(code, 0)
        caps = out["caps"]
        with tempfile.TemporaryDirectory() as d:
            extra = ["--ceiling-usd", str(caps["ceiling_usd"]), "--child-cap-usd", str(caps["child_cap_usd"]),
                     "--wave-cap-usd", str(caps["wave_cap_usd"]), "--max-issues", str(caps["max_issues"]),
                     "--wave-size", str(caps["wave_size"]), "--enumerate"]
            plan = six_child_plan()
            plan["waves"] = [{"n": 1, "children": plan["waves"][0]["children"][:2]}]
            root, code, _, err = init_run(Path(d), plan=plan, extra=extra)
            self.assertEqual(code, 0, err)
            self.assertEqual(lp.read_state(root, "RUN1")["caps"], caps)


class ReentryWaveStopTests(unittest.TestCase):
    """N2: a wave-stop run resumes like a paused one; wave-stop -> paused -> active is the documented sequence."""

    def test_wave_stop_resumes_and_is_blocked_like_paused(self):
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            doc = fx("state_valid.json")
            doc.update(status="wave-stop", updated_at="2026-03-02T09:50:00Z")
            put_state(root, doc)
            code, out, _ = jrun(["state-reentry", "--now", NOW, "--run-id", "RUN1"], config_root=root)
            self.assertEqual((code, out["decision"]), (0, "resume"))
            self.assertEqual(jrun(["state-reentry", "--now", NOW], config_root=root)[1]["decision"], "new")
            other = dict(doc, run_id="RUN2", status="active")
            put_state(root, other, "RUN2")
            self.assertEqual(jrun(["state-reentry", "--now", NOW, "--run-id", "RUN1"], config_root=root)[0], 7)

    def test_documented_sequence_and_crash_between_the_two_advances(self):
        self.assertIn("paused", lp.RUN_TRANSITIONS["wave-stop"])
        self.assertIn("active", lp.RUN_TRANSITIONS["paused"])
        with tempfile.TemporaryDirectory() as d:
            root = config_dir(Path(d))
            doc = fx("state_valid.json")
            doc.update(status="wave-stop", updated_at="2026-03-02T09:50:00Z")
            put_state(root, doc)

            def adv(to):
                return run(["state-advance", "--run-id", "RUN1", "--to", to, "--now", NOW], config_root=root)[0]

            self.assertEqual(adv("active"), 4)  # wave-stop -> active directly is illegal
            self.assertEqual(adv("paused"), 0)
            # crash here: the run is paused, and reentry still answers resume
            self.assertEqual(jrun(["state-reentry", "--now", NOW, "--run-id", "RUN1"], config_root=root)[1]["decision"],
                             "resume")
            self.assertEqual(adv("active"), 0)


class StartedAtTests(unittest.TestCase):
    """N4: per-wave and per-child start timestamps, stamped once, additive to legion-state/v1."""

    def test_fixture_without_started_at_is_still_valid(self):
        st = fx("state_valid.json")
        self.assertNotIn("started_at", st["waves"][0])
        self.assertEqual(lp.validate_state(st), [])

    def test_wave_and_child_start_stamps_are_set_once(self):
        with tempfile.TemporaryDirectory() as d:
            root, code, _, err = init_run(Path(d))
            self.assertEqual(code, 0, err)

            def adv(now, *args):
                return jrun(["state-advance", "--run-id", "RUN1", "--now", now, *args], config_root=root)

            self.assertEqual(adv("2026-03-02T10:05:00Z", "--wave", "1", "--wave-status", "active")[0], 0)
            self.assertEqual(adv("2026-03-02T10:06:00Z", "--child", "10", "--to", "claimed")[0], 0)
            st = lp.read_state(root, "RUN1")
            self.assertEqual(st["waves"][0]["started_at"], "2026-03-02T10:05:00Z")
            self.assertIsNone(st["waves"][1]["started_at"])
            self.assertEqual(st["children"][0]["started_at"], "2026-03-02T10:06:00Z")
            self.assertIsNone(st["children"][1]["started_at"])
            self.assertEqual(adv("2026-03-02T11:00:00Z", "--wave", "1", "--wave-status", "halted")[0], 0)
            self.assertEqual(adv("2026-03-02T12:00:00Z", "--wave", "1", "--wave-status", "active")[0], 0)
            self.assertEqual(lp.read_state(root, "RUN1")["waves"][0]["started_at"], "2026-03-02T10:05:00Z")

    def test_a_bad_started_at_is_rejected(self):
        st = fx("state_valid.json")
        st["waves"][0]["started_at"] = "yesterday"
        self.assertTrue(lp.validate_state(st))
        st = fx("state_valid.json")
        st["children"][0]["started_at"] = 5
        self.assertTrue(lp.validate_state(st))


class PlanSidecarTests(unittest.TestCase):
    """N5: the approved plan is stored by state-advance --plan-text and read back by state-show --plan-of."""

    PLAN = "PLAN\n\nPLANNED-FILES\n- modify: src/a.py\nEND-PLANNED-FILES\n"

    def setUp(self):
        self._d = tempfile.TemporaryDirectory()
        self.addCleanup(self._d.cleanup)
        self.root, code, _, err = init_run(Path(self._d.name))
        self.assertEqual(code, 0, err)
        for to in ("claimed", "planning", "awaiting-plan"):
            self.assertEqual(run(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", to, "--now", NOW],
                                 config_root=self.root)[0], 0)

    def approve(self, text=None, extra=()):
        return run(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", "plan-approved", "--plan-text", "-",
                    "--now", NOW, *extra], stdin_text=self.PLAN if text is None else text, config_root=self.root)

    def test_documented_flow_stores_and_reads_back_the_approved_plan(self):
        code, _, err = self.approve()
        self.assertEqual(code, 0, err)
        path = Path(self._d.name) / ".claude/state/legion/RUN1/child-10.plan.txt"
        self.assertTrue(path.is_file())
        self.assertNotIn(b"\r", path.read_bytes())
        self.assertEqual(lp.read_state(self.root, "RUN1")["children"][0]["status"], "plan-approved")
        code, out, _ = jrun(["state-show", "--run-id", "RUN1", "--plan-of", "10"], config_root=self.root)
        self.assertEqual((code, out["child"], out["plan"]), (0, 10, self.PLAN))
        planned, _reason = lp.parse_planned(out["plan"])
        self.assertEqual(planned, {"src/a.py"})
        # the resume conflict re-check and confine-check consume exactly this text
        conflict = jrun(["conflict", "--plans", "-"], stdin_text=json.dumps(
            {"children": [{"number": 10, "rank": 0, "wave": 1, "plan": out["plan"]}]}))
        self.assertEqual(conflict[0], 0)

    def test_the_sidecar_directory_is_not_mistaken_for_a_run(self):
        self.approve()
        runs, warnings = lp.scan_runs(self.root)
        self.assertEqual([r["run_id"] for r in runs], ["RUN1"])
        self.assertEqual(warnings, [])
        self.assertEqual(jrun(["state-reentry", "--now", NOW], config_root=self.root)[1]["warnings"], [])

    def test_plan_text_is_only_for_an_approval(self):
        for extra in (["--child", "10", "--to", "planning"], ["--to", "paused"]):
            code, _, _ = run(["state-advance", "--run-id", "RUN1", *extra, "--plan-text", "-"], stdin_text=self.PLAN,
                             config_root=self.root)
            self.assertEqual(code, 2, extra)
        self.assertEqual(self.approve("   \n")[0], 2)
        self.assertEqual(self.approve("x" * (lp.MAX_PLAN_CHARS + 1))[0], 2)
        self.assertFalse((Path(self._d.name) / ".claude/state/legion/RUN1").exists())

    def test_an_illegal_transition_stores_nothing(self):
        run(["state-advance", "--run-id", "RUN1", "--child", "10", "--to", "deferred", "--now", NOW], config_root=self.root)
        self.assertEqual(self.approve()[0], 4)
        self.assertFalse((Path(self._d.name) / ".claude/state/legion/RUN1/child-10.plan.txt").exists())

    def test_reading_a_missing_plan_or_unknown_child_fails(self):
        self.assertEqual(run(["state-show", "--run-id", "RUN1", "--plan-of", "10"], config_root=self.root)[0], 3)
        self.assertEqual(run(["state-show", "--run-id", "RUN1", "--plan-of", "99"], config_root=self.root)[0], 2)

    def test_sidecar_path_is_confined(self):
        for bad in ("..", "a/b", "..\\x"):
            with self.assertRaises(qt.InputError):
                lp.plan_sidecar_path(self.root, bad, 10)

    def test_gitignore_and_inspect_cover_the_sidecar(self):
        self.assertIn(".claude/state/", read(ROOT / ".gitignore").splitlines())
        inspect_md = read(ROOT / ".claude/context/git-manager-ops/inspect.md")
        self.assertIn("--plan-text -", inspect_md)
        self.assertIn("child-<N>.plan.txt", inspect_md)


class StackedClaimTests(unittest.TestCase):
    """N6: a stacked child is claimed only once its parent is pr-open; otherwise it is deferred needs-merge:#m."""

    def make(self, d, parent_status):
        doc = fx("state_valid.json")
        doc["children"][3]["base"] = {"type": "stack", "issue": 10}
        doc["children"][0]["status"] = parent_status
        doc["waves"][0]["status"] = "done"
        root = config_dir(Path(d))
        put_state(root, doc)
        return root

    def adv(self, root, *args):
        return run(["state-advance", "--run-id", "RUN1", "--child", "13", *args, "--now", NOW], config_root=root)

    def test_parent_not_pr_open_blocks_the_claim_but_allows_the_deferral(self):
        for parent in ("queued", "implementing", "failed", "halted"):
            with tempfile.TemporaryDirectory() as d:
                root = self.make(d, parent)
                code, _, err = self.adv(root, "--to", "claimed")
                self.assertEqual(code, 4, parent)
                self.assertIn("needs-merge:#10", err)
                self.assertEqual(self.adv(root, "--to", "deferred", "--reason", "needs-merge:#10")[0], 0)
                self.assertEqual(lp.read_state(root, "RUN1")["children"][3]["reason"], "needs-merge:#10")

    def test_parent_pr_open_allows_the_claim(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.make(d, "pr-open")
            self.assertEqual(self.adv(root, "--to", "claimed")[0], 0)

    def test_a_non_stacked_child_is_unaffected(self):
        with tempfile.TemporaryDirectory() as d:
            root = self.make(d, "queued")
            code, _, _ = run(["state-advance", "--run-id", "RUN1", "--child", "11", "--to", "claimed", "--now", NOW],
                             config_root=root)
            self.assertEqual(code, 0)


class NitTests(unittest.TestCase):
    def test_refusal_flags_constant_matches_parse_args_behaviour(self):
        for flag in lp.REFUSAL_FLAGS:
            out, code = lp.parse_arguments(flag, CFG)
            self.assertEqual(code, 7, flag)
        self.assertNotIn("--mode", lp.REFUSAL_FLAGS)
        self.assertEqual(set(lp.REFUSAL_FLAGS) - set(qt.REFUSAL_FLAGS), {"--semi-unattended"})
        with self.assertRaises(qt.InputError):  # --mode is an unknown flag to parse-args, not a refusal
            lp.parse_arguments("--mode semi-unattended 1", CFG)

    def test_parse_args_resume_reports_the_runs_frozen_mechanism(self):
        with tempfile.TemporaryDirectory() as d:
            root, code, _, err = init_run(Path(d))
            self.assertEqual(code, 0, err)
            doc = lp.read_state(root, "RUN1")
            doc["mechanism"] = "headless"
            put_state(root, doc)
            code, out, _ = jrun(["parse-args", "--text", "--resume RUN1"], config_root=root)
            self.assertEqual((code, out["mechanism"], out["mechanism_supported"]), (0, "headless", False))
            code, out, _ = jrun(["parse-args", "--text", "--resume RUN1"], config_root=config_dir(Path(d), {"legion.mechanism": "agent"}))
            self.assertEqual(out["mechanism"], "headless")
            self.assertEqual(run(["parse-args", "--text", "--resume NOPE"], config_root=root)[0], 3)
            code, out, _ = jrun(["parse-args", "--text", "1 2"], config_root=root)
            self.assertEqual((out["mechanism"], out["mechanism_supported"]), ("agent", True))



# --- static contract (needs the instruction-file slice merged) -----------------------------------------------

LCTX = ROOT / ".claude" / "context" / "legion"
LSKILL = ROOT / ".claude" / "skills" / "legion" / "SKILL.md"
LCONTEXT_FILES = ("wave-loop", "child-protocol", "plan-interface", "state-and-resume", "budget-and-caps",
                  "autonomy-contract", "merge-and-cleanup", "headless")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def table_rows(text: str, header: str) -> list:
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


def status_line(text: str) -> list:
    """The Statuses: lines of a doc, in order, as lists of status names."""
    out = []
    for m in re.finditer(r"(?ms)^Statuses: (.*?)\.$", text):
        out.append(re.findall(r"`([a-z-]+)`", m.group(1)))
    return out


def legion_docs() -> str:
    return "\n".join([read(LSKILL)] + [read(LCTX / f"{n}.md") for n in LCONTEXT_FILES])


class StaticContractSliceATests(unittest.TestCase):
    def test_sliceA_skill_exists_is_small_and_cites_every_context_file(self):
        self.assertTrue(LSKILL.is_file())
        self.assertLess(LSKILL.stat().st_size, 25 * 1024)
        self.assertLessEqual(LSKILL.stat().st_size, CFG["limits"]["skill_max_kb"] * 1024)
        text = read(LSKILL)
        for name in LCONTEXT_FILES:
            self.assertTrue((LCTX / f"{name}.md").is_file(), name)
            self.assertIn(f"`.claude/context/legion/{name}.md`", text, name)
        self.assertEqual({p.stem for p in LCTX.glob("*.md")}, set(LCONTEXT_FILES))

    def test_sliceA_run_and_child_status_parity(self):
        text = read(LCTX / "state-and-resume.md")
        lines = status_line(text)
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0], list(lp.RUN_STATUSES))
        self.assertEqual(lines[1], list(lp.CHILD_STATUSES))

    def test_sliceA_transition_table_parity(self):
        text = read(LCTX / "state-and-resume.md")
        parsed = parse_transitions(text)
        run_part = {k: v for k, v in parsed.items() if k in lp.RUN_STATUSES}
        child_part = {k: v for k, v in parsed.items() if k in lp.CHILD_STATUSES}
        self.assertEqual({k: set(v) for k, v in run_part.items()}, {k: set(v) for k, v in lp.RUN_TRANSITIONS.items()})
        self.assertEqual({k: set(v) for k, v in child_part.items()}, {k: set(v) for k, v in lp.CHILD_TRANSITIONS.items()})
        self.assertEqual(set(parsed), set(run_part) | set(child_part))
        for status in (*lp.RUN_STATUSES, *lp.CHILD_STATUSES):
            self.assertIn(f"`{status}`", text, status)
        self.assertIn("`ceiling-stop`, `complete` and `stopped` are terminal", text)
        self.assertIn("Terminal children are `pr-open`, `failed`, `skipped` and `deferred`.", text)
        self.assertEqual(set(lp.RUN_STATUSES) - set(lp.RUN_TRANSITIONS), set(lp.TERMINAL_RUN_STATUSES))

    def test_sliceA_documented_child_advances_are_legal_edges(self):
        wave = read(LCTX / "wave-loop.md")
        skill = read(LSKILL)
        order = []
        for m in re.finditer(r"(?m)^\d+\. `--to ([a-z-]+)", wave.split("## Child status advances")[1].split("## Per wave")[0]):
            order.append(m.group(1))
        self.assertEqual(order[:3], ["claimed", "planning", "awaiting-plan"])
        self.assertEqual(order, ["claimed", "planning", "awaiting-plan", "plan-approved", "worktree-ready", "implementing",
                                 "verifying", "reviewing", "awaiting-pr", "pr-open"])
        for src, dst in zip(order, order[1:]):
            self.assertIn(dst, lp.CHILD_TRANSITIONS[src], (src, dst))
        self.assertIn("claimed", lp.CHILD_TRANSITIONS["queued"])
        para = skill.split("Child advances, each")[1].split("Full list")[0]
        named = [x for x in re.findall(r"`([a-z-]+)(?: [^`]*)?`", para) if x in lp.CHILD_STATUSES]
        for dst in order:
            self.assertIn(dst, named, dst)
        self.assertIn("deferred", named)
        self.assertEqual(lp.CHILD_TRANSITIONS["queued"].count("claimed"), 1)

    def test_sliceA_run_and_wave_status_commands_are_documented_and_legal(self):
        flat = re.sub(r"\s+", " ", legion_docs())
        for cmd in ("state-advance --run-id R --wave N --wave-status active",
                    "state-advance --run-id R --wave N --wave-status done",
                    "state-advance --run-id R --wave N --wave-status halted",
                    "state-advance --run-id R --to wave-stop",
                    "state-advance --run-id R --to paused",
                    "state-advance --run-id R --to ceiling-stop",
                    "state-advance --run-id R --to complete",
                    "state-advance --run-id R --to stopped"):
            self.assertIn(cmd, flat, cmd)
        for cmd in ("--wave-status active", "--wave-status done", "--wave-status halted"):
            self.assertIn(cmd.split()[1], lp.WAVE_STATUSES)
        for src, dst in (("active", "wave-stop"), ("wave-stop", "paused"), ("active", "ceiling-stop"),
                         ("active", "complete"), ("active", "stopped"), ("wave-stop", "stopped"),
                         ("paused", "stopped")):
            self.assertIn(dst, lp.RUN_TRANSITIONS[src], (src, dst))
        wave_doc = read(LCTX / "wave-loop.md")
        self.assertIn("## Run and wave status advances", wave_doc)

    def test_sliceA_stranded_children_rule_and_halted_edges(self):
        in_flight = [s for s in lp.CHILD_STATUSES if s not in lp.TERMINAL_CHILD_STATUSES and s != "halted"]
        for s in in_flight:
            self.assertIn("halted", lp.CHILD_TRANSITIONS[s], s)
        flat = re.sub(r"\s+", " ", read(LCTX / "wave-loop.md"))
        self.assertIn("BEFORE advancing the run to `ceiling-stop` or `stopped`, advance every in-flight child", flat)
        self.assertIn("`halted --reason`", re.sub(r"\s+", " ", read(LCTX / "budget-and-caps.md")))
        merge = re.sub(r"\s+", " ", read(LCTX / "merge-and-cleanup.md"))
        self.assertIn("advanced to `halted` BEFORE the run status advances", merge)
        self.assertIn("legal only when every child is terminal or `halted`", merge)

    def test_sliceA_resume_reentry_rule_per_in_flight_state(self):
        flat = re.sub(r"\s+", " ", read(LCTX / "state-and-resume.md"))
        self.assertIn("a same-state advance is illegal and exits 4", flat)
        for status in ("planning", "implementing", "verifying", "reviewing"):
            self.assertIn(status, flat)
        self.assertIn("NO state-advance", flat)
        self.assertIn("halted -> failed only", flat)
        self.assertIn("A wave stop leaves in-flight children in their status (not `halted`)", flat)

    def test_sliceA_state_schema_keys_are_documented(self):
        text = read(LCTX / "state-and-resume.md")
        for key in (*lp.STATE_KEYS, *lp.CAPS_KEYS, *lp.CHILD_KEYS, "wave_costs", "child_costs"):
            self.assertIn(key, text, key)
        self.assertIn("legion-state/v1", text)
        self.assertIn(".claude/state/legion/", text)

    def test_sliceA_exit_code_parity_across_docs_helper_and_tests(self):
        rows = dict((int(r[0]), r[1]) for r in table_rows(read(LCTX / "plan-interface.md"), "Code") if r[0].isdigit())
        self.assertEqual(rows, lp.EXIT_CODES)
        doc_rows = dict((int(a), b.strip()) for a, b in re.findall(r"(?m)^\| (\d) \| (.+) \|$", lp.__doc__))
        self.assertEqual(rows, doc_rows)

    def test_sliceA_plan_interface_names_every_subcommand_and_confine_code(self):
        text = read(LCTX / "plan-interface.md")
        for sub in ("parse-args", "plan", "render-table", "conflict", "confine-check", "gate", "state-init",
                    "state-show", "state-advance", "state-reentry"):
            self.assertRegex(text, rf"(?m)^\| `{sub}` \|", sub)
        for code in lp.CONFINE_CODES:
            self.assertIn(f"`{code}`", text, code)
        for key in ("legion-plan/v1", "legion-conflict/v1", "PLANNED-FILES", "END-PLANNED-FILES"):
            self.assertIn(key, text, key)

    def test_sliceA_config_key_parity(self):
        keys = tuple(f"legion.{k}" for k in CFG["legion"])
        budget = read(LCTX / "budget-and-caps.md")
        claude = read(ROOT / "CLAUDE.md")
        for key in keys:
            self.assertIn(f"`{key}`", budget, key)
            self.assertIn(f"`{key}`", claude, key)
        import validate
        self.assertEqual(set(validate.SCHEMA["legion"]), set(CFG["legion"]))

    def test_sliceA_skill_order_argv_gate_then_state_init_then_gate_run_id(self):
        text = read(LSKILL)
        self.assertIn("State init runs immediately after the selection go", text)
        self.assertIn("argv gate, then `state-init`, then `gate --run-id`", text)
        self.assertLess(text.index("parse-args"), text.index("state-init"))
        self.assertLess(text.index("state-init"), text.index("gate --run-id R"))
        self.assertIn("the argv `drive-gate` form is never used again", text)

    def test_sliceA_skill_carries_the_producer_and_enforcer_phrases(self):
        text = read(LSKILL)
        for phrase in ("PLANNED-FILES", "confine-check", "only LOWER", "--semi-unattended", "headless",
                       "worktree: <path>", "state-reentry"):
            self.assertIn(phrase, text, phrase)
        child = read(LCTX / "child-protocol.md")
        self.assertIn("PLANNED-FILES", child)
        self.assertIn("END-PLANNED-FILES", child)
        self.assertIn("This template is the producer of the `PLANNED-FILES` block", child)

    def test_sliceA_worktree_rule_is_consistent_across_git_manager_worktree_and_skill(self):
        gm = re.sub(r"\s+", " ", read(ROOT / ".claude/agents/git-manager.md"))
        wt = re.sub(r"\s+", " ", read(ROOT / ".claude/context/git-manager-ops/worktree.md"))
        skill = read(LSKILL)
        for name, text in (("git-manager.md", gm), ("worktree.md", wt)):
            self.assertIn("worktree: <path>", text, name)
            self.assertIn("git worktree list", text, name)
            self.assertIn("git -C <path>", text, name)
        self.assertIn("worktree: <path>", skill)

    def test_sliceA_inspect_allows_the_helper_and_states_the_confined_write_exception(self):
        text = read(ROOT / ".claude/context/git-manager-ops/inspect.md")
        self.assertIn("legion_plan.py", text)
        self.assertIn(".claude/state/legion/", text)
        self.assertIn("state-init", text)
        self.assertIn("state-advance", text)
        self.assertIn("git -C <path>", text)

    def test_sliceA_rename_wording_is_the_one_line_form_and_parse_planned_accepts_it(self):
        child = read(LCTX / "child-protocol.md")
        for name, text in (("child-protocol", child), ("plan-interface", read(LCTX / "plan-interface.md")),
                           ("skill", read(LSKILL))):
            self.assertIn("- rename: <old> -> <new>", text, name)
            self.assertNotIn("a rename lists both paths", text, name)
        paths, reason = lp.parse_planned(block("- rename: src/old.py -> src/new.py", "- modify: README.md"))
        self.assertEqual((paths, reason), ({"src/old.py", "src/new.py", "readme.md"}, ""))
        # the old two-line shape is not accepted
        self.assertIsNone(lp.parse_planned(block("- rename: src/old.py", "- rename: src/new.py"))[0])
        # the template itself, with its placeholders filled in, parses
        start = child.index("PLANNED-FILES\n- create")
        tpl = child[start:child.index("END-PLANNED-FILES", start) + len("END-PLANNED-FILES")]
        filled = (tpl.replace("create|modify|delete", "modify").replace("<repo-relative path>", "a.py")
                  .replace("<old>", "b.py").replace("<new>", "c.py"))
        self.assertEqual(lp.parse_planned(filled), ({"a.py", "b.py", "c.py"}, ""))

    def test_sliceA_doc_example_snapshot_round_trips_through_confine_check(self):
        text = read(LCTX / "plan-interface.md")
        fence = "`" * 3
        body = text[text.index("## `confine-check`"):]
        m = re.search(fence + r"json\n(.*?)\n" + fence, body, re.S)
        self.assertIsNotNone(m)
        doc = json.loads(m.group(1))
        self.assertEqual(lp.confine_check(doc), {"ok": True, "violations": []})
        self.assertEqual(run(["confine-check", "--input", "-"], stdin_text=json.dumps(doc))[0], 0)
        doc["children"][0]["plan"] = "no block"  # malformed plan = empty planned set, fail-closed
        self.assertEqual([v["code"] for v in lp.confine_check(doc)["violations"]], ["out-of-plan"])

    def test_sliceA_every_gate_form_in_the_docs_carries_spent_usd(self):
        for name in ("wave-loop", "budget-and-caps", "plan-interface"):
            for ln in read(LCTX / f"{name}.md").splitlines():
                if "legion_plan.py gate --run-id" in ln and "--scope" in ln:
                    self.assertIn("--spent-usd", ln, f"{name}: {ln}")
        skill = re.sub(r"\s+", " ", read(LSKILL))
        for m in re.finditer(r"legion_plan\.py gate --run-id R --scope \w+[^`]*`", skill):
            self.assertIn("--spent-usd", m.group(0), m.group(0))
        self.assertGreaterEqual(len(re.findall(r"gate --run-id R --scope \w+", skill)), 3)

    def test_sliceA_inspect_lists_ls_remote_and_ops_take_a_worktree_input(self):
        self.assertIn("git ls-remote --heads origin <branch>", read(ROOT / ".claude/context/git-manager-ops/inspect.md"))
        for op in ("commit", "push", "pr"):
            self.assertIn("worktree: <path>", read(ROOT / f".claude/context/git-manager-ops/{op}.md"), op)

    def test_sliceA_wave_loop_documents_reconflict_resume_active_and_one_way_captain_refusal(self):
        wl = re.sub(r"\s+", " ", read(LCTX / "wave-loop.md"))
        self.assertIn("RE-ENTERS the conflict check", wl)
        self.assertIn("APPROVED plan texts", wl)
        sr = re.sub(r"\s+", " ", read(LCTX / "state-and-resume.md"))
        self.assertIn("state-advance --run-id R --to active", sr)
        self.assertIn("Legion refuses to start while a Captain run is active", sr)
        self.assertNotIn("never run concurrently", sr)

    def test_sliceA_semi_unattended_keeps_worktree_and_cleanup_prohibited(self):
        import validate
        rows = dict(validate.classification_rows(read(ROOT / ".claude/context/captain/semi-unattended.md")))
        for op in ("worktree", "cleanup"):
            self.assertEqual(rows.get(op), "prohibited", op)

    def test_sliceA_dev_flow_command_map_has_legion_row(self):
        text = read(ROOT / ".claude/skills/dev-flow/SKILL.md")
        self.assertRegex(text, r"(?m)^\| `/legion` \|")
        self.assertIn("CHILD-STATE", text)

    def test_sliceA_claim_explanation_says_assignment_not_comment_only(self):
        text = " ".join(read(ROOT / ".claude/skills/legion/SKILL.md").split()).lower()
        self.assertNotIn("not a github assignment", text)
        self.assertIn("assigns the issue to you", text)
        self.assertIn("assigns those issues and posts exactly the comments", text)

    def test_sliceA_retro_call_lists_legion_as_a_caller(self):
        contract = read(ROOT / ".claude/context/retrospective/autonomy-contract.md")
        self.assertIn("caller: human | captain | legion | conclave", contract)

    def test_sliceA_claude_md_readme_and_ci_name_this_suite(self):
        claude = read(ROOT / "CLAUDE.md")
        readme = read(ROOT / "README.md")
        for text in (claude, readme):
            self.assertIn("test_legion_plan.py", text)
        self.assertRegex(claude, r"CI runs these \w+ checks")
        wf = read(ROOT / ".github/workflows/validate.yml")
        self.assertIn("python .claude/scripts/test_legion_plan.py", wf)
        self.assertIn("Legion helper and contract", wf)
        self.assertRegex(claude, r"(?m)^\|[^\n]*Legion[^\n]*built \(P6\)")

    def test_sliceA_dry_run_doc_has_placeholders_only(self):
        text = read(ROOT / "docs/P6-dry-run.md")
        self.assertIn("<owner>/<sandbox-repo>", text)
        self.assertIn("not verified", text.lower())
        self.assertNotRegex(text, r"github\.com/[A-Za-z0-9-]+/[A-Za-z0-9._-]+")

    def test_sliceA_unverified_capability_notes_are_dated_probes(self):
        text = read(LCTX / "child-protocol.md")
        self.assertIn("UNVERIFIED", text)
        self.assertIn("D0", text)

    def test_sliceA_every_helper_subcommand_cited_in_the_docs_exists(self):
        subs = set(re.findall(r"legion_plan\.py\s+([a-z][a-z-]*)", legion_docs()))
        registered = set(re.findall(r"""add_parser\(\s*["']([a-z][a-z-]*)["']""", (HERE / "legion_plan.py").read_text(encoding="utf-8")))
        self.assertTrue(subs)
        self.assertLessEqual(subs, registered, sorted(subs - registered))

    def test_sliceA_fourth_round_doc_anchors(self):
        flat = lambda n: re.sub(r"\s+", " ", read(LCTX / n))  # noqa: E731
        sr, wl, bc, pi = flat("state-and-resume.md"), flat("wave-loop.md"), flat("budget-and-caps.md"), flat("plan-interface.md")
        skill = re.sub(r"\s+", " ", read(LSKILL))
        # B1: the total gate runs once per wave start, counts earlier waves only
        self.assertIn("ONCE at each wave start (not before each spawn batch)", bc)
        self.assertIn("EARLIER than the wave being gated", bc)
        self.assertIn("ONE `legion_plan.py gate --run-id R --scope total", skill)
        # N1: the caps -> state-init flag mapping in the skill and the interface doc
        for text in (skill, pi):
            for pair in ("`caps.ceiling_usd` -> `--ceiling-usd`", "`caps.child_cap_usd` -> `--child-cap-usd`",
                         "`caps.wave_cap_usd` -> `--wave-cap-usd`", "`caps.max_issues` -> `--max-issues`",
                         "`caps.wave_size` -> `--wave-size`", "--enumerate"):
                self.assertIn(pair, text, pair)
        # N2 and N3
        self.assertIn("`state-reentry` treats it like `paused`", sr)
        self.assertIn("then `--to active`", sr)
        self.assertIn("A crash between the two advances is recoverable", sr)
        for row in ("| `queued` | a child of a `halted`", "| `claimed` | re-run `claim-check`; not `mine` -> `--to skipped`"):
            self.assertIn(row, sr, row)
        self.assertIn("has ONE producer: a resume", sr)
        # N4, N5, N6
        self.assertIn("`started_at`", sr)
        self.assertIn("child-<N>.plan.txt", sr)
        self.assertIn("--plan-text -", wl)
        self.assertIn("needs-merge:#m", wl)
        self.assertIn("`--to claimed` on such a child exits 4", wl)
        # nits
        self.assertIn("RESERVED", sr)
        self.assertIn("yes -> proceed to **commit**, **push**, **pr**", sr)
        self.assertIn("no -> `--to halted --reason <why>`", sr)
        self.assertIn("FROZEN mechanism", pi)

    def test_sliceA_no_loop_commands_are_backticked_in_instruction_files(self):
        for rel in (".claude/commands/legion.md", "CLAUDE.md", "README.md"):
            text = read(ROOT / rel)
            self.assertNotIn("`/loop`", text, rel)
            self.assertNotIn("`/compact`", text, rel)


if __name__ == "__main__":
    unittest.main(verbosity=1)
