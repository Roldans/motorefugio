---
name: conclave
description: >-
  Operating contract for a Conclave deliberation: a bounded, checkpointed round-table that agrees on a
  plan and files one labelled plan issue. Use when running /conclave or /deliberate.
---

# Conclave

The Council proposes; the King decides. A Conclave takes the King's declared interests, deliberates with
three Council agents inside a hard budget, and produces one plan issue. It does not implement anything.
The repo's own `CLAUDE.md` overrides anything here. The main thread is the conductor, adopting `dev-guru`
as its role under the `dev-flow` conductor rules (`.claude/skills/dev-flow/SKILL.md`); it runs no git or
`gh` itself.

Read values with `python .claude/scripts/config_resolver.py --get <key>`; never hardcode them. Keys used:
`labels.conclave`, `labels.priority`, `budget.allowance_usd`, `budget.ceiling_pct`,
`budget.rates_usd_per_mtok`, `conclave.default_scope`, `conclave.max_scope_days`, `conclave.max_rounds`,
`conclave.max_objection_cycles`, `conclave.max_tasks`, `github.account`, `retro.transcripts_root`. The
null-allowance rule is decided only by `conclave_tools.py ceiling`, never by reading the key yourself.

## Context files

- `.claude/context/conclave/rounds.md`: phase mechanics, counters, what each phase gathers and checks.
- `.claude/context/conclave/plan-issue-format.md`: the plan-issue payload, marker plus nine sections, tasks grammar.
- `.claude/context/conclave/advisor-contract.md`: brief, position, notes, draft shapes; citation grammar.
- `.claude/context/conclave/budget-measurement.md`: spend, ceiling, gate, ceiling-stop path, limits.
- `.claude/context/conclave/autonomy-contract.md`: spawned-conductor rule and the CONCLAVE-STATE block.

## Cast

| Role | Who | Job |
|---|---|---|
| Conductor | main thread, `dev-guru` role | judgment, the checkpoints, every spawn and the spend gate |
| Scribe | `scribe` | impartial notes and the plan-issue draft |
| Budget | `budget-advisor` | does the agenda and next round fit the spend picture |
| Readiness | `readiness-advisor` | is the ground ready; is the task list feasible |
| Feasibility (optional) | `codebase-sme` | agenda feasibility brief only |
| Quartermaster | `git-manager` | **resolve**, **inspect**, **preflight**, **issue**; each write behind **confirmation-relay** |

`issue-writer` is not used: its Context/Task/Acceptance template does not fit the plan-issue format. The
three Council agents sit outside the `Agent` grant of `dev-guru`; do not extend that grant. When this skill
runs inside a spawned agent the flat fallback applies: return `needs-input` listing the spawns (see the
returned-checkpoint section).

Spawn every advisor with `run_in_background: false` (dev-flow section 4).
Independent advisors may share one message; wait for all of them.

## Phase 0 Convene

1. `git-manager` **resolve** and **inspect**: the open-issue snapshot
   (`gh issue list --state open --limit 50 --json number,title,labels`), existing open issues carrying the
   `labels.conclave` label (duplicate or overlap report), and `gh label list --json name` (is the label
   present? if missing, offer label setup through **issue** as a separate write with its own yes).
2. Readiness facts: the repo validator, each test command, `git status --porcelain`. Number every fact
   `F1..Fn` with command, exit code and one-line result.
3. Run `python .claude/scripts/conclave_tools.py parse-args --text -` (via **inspect**). Exit 2 means no
   interests or a bad scope: ask the King; never guess interests. Then `scope`, `ceiling`, and `date -u`
   (this is `started_at`).
4. **[CHECKPOINT C1] Convene**: explain that yes starts a time- and cost-limited planning discussion,
   amend changes its scope or limits, and cancel starts nothing. Then show the scope window, interests I1..In
   verbatim, ceiling mode (a hard USD figure, or "no allowance: limited by N rounds" plus the caps),
   preflight result, label
   status, duplicate report, the advice to run no parallel session. Ask for go, amend, a one-run USD cap, or
   cancel. Open questions carry a recommended default.

## Phase 1 Opening round

Build the agenda from the snapshot and the interests (optional `codebase-sme`). Run the spend gate, then
spawn `readiness-advisor` and `budget-advisor` in parallel for opening positions.

## Phase 2 Draft

Run the spend gate, then spawn `scribe` with the agenda, the positions and the run record. It returns
SCRIBE-NOTES and a PLAN-DRAFT payload.

## Phase 3 Agree or object

Run `conclave_tools.py finalize` and `lint-plan` on the draft via **inspect**. Gate, then both advisors
return agree or object on the draft. On objections, the conductor adjudicates, amends the agenda and
re-spawns `scribe`, at most `conclave.max_objection_cycles` times.

**[CHECKPOINT C2] Draft gate**: explain that yes takes this draft into discussion but does not file it;
amend changes the draft or interests, and stop ends the run without filing. Then show the full draft text,
an advisor verdict table, open objections each with a recommended default, spend so far against the ceiling.
The King may approve into deliberation, amend the agenda or interests, or stop. The draft is a draft only;
nothing is filed here.

## Phase 4 Deliberation

At most `conclave.max_rounds` rounds. Each round: gate, the conductor poses the open points, the advisors
answer with citations, `scribe` records and revises. Exit when every advisor agrees with citations, or the
only remaining dissent needs a King decision, or a gate stop.

## Phase 5 Resolution

Freeze the draft. `scribe` produces the final body, including the Interest check and Verdicts. The
conductor runs `finalize` and `lint-plan`, and fixes violations by re-spawning `scribe`; it never hand-edits
scribe's content, only the generated Plan view through `finalize`. One final advisor pass reads the frozen
text. An interest left `unsatisfied` blocks filing until the King explicitly converts it to `deferred` with
a reason.

**[CHECKPOINT C3] Resolution**: explain that yes files the exact issue shown; it does not start implementation
or merge anything. Amend returns the text for revision and another review; cancel files nothing. Then show
the exact final title, labels and body, the interest table, final verdicts, lint output, spend total,
duplicate report. Filing needs a clear yes on that exact text.

## Phase 6 File and hand off

`git-manager` **preflight** and **confirmation-relay**, then **issue** create: labels are exactly one
priority label plus the `labels.conclave` label, and no type label. The text goes through the
`--body-file` rule that **issue** imposes: write the final text to a file outside the repo before showing it, show it via Read with its `sha256`, and pass that file as `body-file` (and `title-file`) with the `sha256` (dev-flow section 15).
`git-manager` reads the issue back and reports `match`, `differs` or `unverified`; on `differs` or
`unverified` stop with `needs-input`, do not repost or edit; print the URL. Hand-off: `/retrospective #<n>` (Conclave mode) once the children merge, and `/captain --plan <n>`
to execute it. A human merges; the plan issue is closed through **post-merge-closure** only after
every child merges.

## Spend gate

Before every spawn batch the conductor runs `conclave_tools.py spend` then `gate` through **inspect**
(detail in `.claude/context/conclave/budget-measurement.md`). Exit 5: spawn nothing more and take the
ceiling-stop path. Exit 6: spend cannot be measured; ask the King.

Ceiling-stop path: the conductor spawns nothing more and asks `scribe` nothing. It composes the
best-available draft marked `status: ceiling-stop` itself from the notes so far and offers the King three
choices: file the flagged draft (its own yes), discard it, or edit the allowance in config by hand and
start a FRESH run. The cap is never raised inside a run. Never continue past a stop.

Lint is not required to pass for a `ceiling-stop` draft: the Interest check and Verdicts may be missing.
The King files it flagged as-is or discards it.

## Evidence rule

Any `agree`, `ready` or `done` verdict must carry citations from the grammar in
`.claude/context/conclave/advisor-contract.md`. The conductor treats an uncited `agree` as
`object (uncited)`.

## Declared interests

Interests are numbered at C1, quoted verbatim in the issue, repeated in every phase brief, and re-checked
against the task list in Phase 5.

## Returned-checkpoint contract

If this skill runs inside a spawned agent it cannot ask the King. At any checkpoint it composes the
complete payload, returns `needs-input` under the `## Agent report` trailer, and STOPS; it never waits or
assumes an answer. If a needed child is outside its grant it returns `needs-input` listing the spawns. The
main thread relays and re-spawns FRESH with a CONCLAVE-STATE block. See
`.claude/context/conclave/autonomy-contract.md`.

## Never

- No filing, label creation, comment or close without its own yes; no inferred consent.
- No secrets, email addresses or home paths in the issue body.
- No loop, schedule or background run; no merge.
- No edit of an issue body: the issue operation cannot, so the plan is filed once and amended by comment.
