# Conclave rounds

Working detail for the phases of the `conclave` skill (`.claude/skills/conclave/SKILL.md`). The skill holds
the checkpoints and gates; this file holds the mechanics. The conductor is the main thread. The Council
proposes; the King decides.

## Round map

| Phase | Name | What happens | Checkpoint |
|---|---|---|---|
| 0 | Convene | Facts gathered, scope and interests fixed | C1 |
| 1 | Opening round | Agenda built; both advisors give opening positions | none |
| 2 | Draft | Scribe turns agenda and positions into a plan draft | none |
| 3 | Agree or object | Helper lint, advisors agree or object, objection cycles | C2 |
| 4 | Deliberation | Bounded rounds on the open points | none |
| 5 | Resolution | Draft frozen, final body built, final advisor pass | C3 |
| 6 | File and hand off | One plan issue created, hand-off lines printed | none |

Stops, highest priority first: ceiling stop, round cap, convergence, King stop. Whichever fires first ends
the deliberation and moves to Phase 5 (a ceiling stop goes through the ceiling-stop path instead).

## Counters

- `round` starts at 1 in Phase 1 and increments once per advisor spawn batch in Phase 4. Phases 1 to 3 are
  round 1. The cap is the config key `conclave.max_rounds`.
- `objection-cycles` counts scribe re-spawns caused by advisor objections in Phase 3. The cap is the config
  key `conclave.max_objection_cycles`. At the cap, remaining objections move to C2 as open points.
- The task cap is the config key `conclave.max_tasks`; the helper `lint-plan` enforces it.

## Phase 0: facts to collect

Everything is read through `git-manager` (**resolve**, **inspect**) and numbered `F1..Fn` so advisors can cite
it as `fact:F<n>`:

1. Repo identity and base branch.
2. Open issues: `gh issue list --state open --limit 50 --json number,title,labels`.
3. Existing open Conclave issues: the same list filtered by the label from `labels.conclave`. Any whose title
   or scope window overlaps the new one is reported as a possible duplicate; it never blocks, the King
   decides at C1.
4. Label presence: `gh label list --json name`. A missing Conclave label is offered as a separate
   label-setup write with its own yes.
5. Readiness facts: the validator, each repo test command, `git status --porcelain`. Record command, exit
   code and a one-line result per fact.
6. `python .claude/scripts/conclave_tools.py parse-args --text -` output (scope, interests).
7. `python .claude/scripts/conclave_tools.py scope --value <scope>` output (days, start, end).
8. `python .claude/scripts/conclave_tools.py ceiling` output (see `.claude/context/conclave/budget-measurement.md`).
9. `date -u +%Y-%m-%dT%H:%M:%SZ`, kept as `started_at`.

## Agenda

The conductor writes the agenda: one line per candidate work item, grouped under the interest it serves
(`I1..In`), plus issues from the open snapshot that could be adopted. Items that serve no interest are
dropped or flagged as "unclaimed". The agenda is the only thing every later brief repeats in full.

An optional `codebase-sme` spawn may check feasibility of agenda items against the code. It answers a
brief about the agenda only; its output is cited as a numbered fact.

## Brief hygiene

Every spawn gets a CONCLAVE-BRIEF (shape in `.claude/context/conclave/advisor-contract.md`). The conductor
puts in the brief only text it can reproduce: numbered facts, the verbatim interests, the agenda, the
current draft and the spend snapshot. It never paraphrases an advisor's earlier position; it passes the
scribe note ids instead.

## Phase 3 detail

1. Conductor takes scribe's PLAN-DRAFT and runs `conclave_tools.py finalize` (renders the Plan view), then
   `conclave_tools.py lint-plan`, both through **inspect** with the text on stdin.
2. Lint violations that are scribe's content go back to scribe (one objection cycle). Violations in the
   generated Plan view are fixed by re-running `finalize`, never by hand.
3. Advisors receive the finalized draft and answer with `agree`, `object` or `abstain`. An `agree` without a
   valid citation is treated as `object (uncited)`.
4. If any blocking objection stands and cycles remain, the conductor adjudicates each one (accept, reject
   with reason, or defer to the King), amends the agenda, and re-spawns scribe.
5. C2 is shown when the cycles are exhausted or no blocking objection remains.

## Phase 4 detail

Each round is one batch: the conductor lists the open points (unresolved objections, advisory notes the
King raised at C2, interests not yet covered), the advisors answer them with citations, scribe records the
answers as notes and revises the draft. Convergence means: every advisor `agree` with citations and no
blocking objection. A dissent that only the King can settle also ends the deliberation; it goes to
Phase 5 as an open point with a recommended default.

## Phase 5 detail

1. Freeze the draft. From here only scribe's re-spawn changes content.
2. Scribe produces the final body: Interest check, Verdicts, Dissent and open points. The conductor supplies
   the run-record facts (rounds, objection cycles, measured spend, ceiling, status); scribe copies them.
3. Conductor runs `finalize` and `lint-plan` again. Violations return to scribe; repeat until clean or the
   objection-cycle cap, after which the violation list itself goes to the King at C3.
4. One last advisor pass reads the frozen text.
5. Interest statuses: an interest left `unsatisfied` blocks filing. The King may convert it to `deferred`
   with a stated reason at C3; that conversion is then applied by scribe, never by hand.

## Phase 6 detail

1. `git-manager` **preflight**, then **issue** create via **confirmation-relay**: the King's yes quoted, text
   unchanged since C3; the text was written to a file outside the repo and shown via Read with its `sha256` at C3, and that file is passed as `body-file`/`title-file` with the `sha256` (dev-flow section 15).
2. The issue op cannot edit a body, so the plan issue is filed exactly once. Amendments after filing are
   comments, each with its own yes.
3. Pass the approved file as `body-file` (and `title-file`). The re-read result is `match`, `differs` or
   `unverified`; on `differs` or `unverified` stop with `needs-input`, no repost or edit. Print the URL.
4. Hand-off lines: run `/retrospective #<n>` (Conclave mode) after the children merge; `/captain --plan <n>`
   executes the plan by issue number.

## Status values

`complete` (convergence or King stop after a clean draft), `ceiling-stop`, `rounds-stop` (round cap with open
points). The status goes into the marker line and the Run record of the plan issue. A `ceiling-stop` draft
is not required to pass lint (Interest check and Verdicts may be missing); the King files it flagged as-is
or discards it.
