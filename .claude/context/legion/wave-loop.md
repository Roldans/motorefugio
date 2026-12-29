# Wave loop

The mechanics of Phase 2 of the `legion` skill. The conductor follows the `dev-flow` skill for each child, the
way `.claude/commands/task.md` does; it never "calls" another command. All git and `gh` work runs through
`git-manager`; the conductor makes every external write, serially.

## Child status advances

Every advance is `legion_plan.py state-advance --run-id R --child N --to <status>`, in this order (each is a
legal edge in `state-and-resume.md`; a skipped one exits 4):

1. `--to claimed` after a `mine` claim-check (step 2).
2. `--to planning` when the plan spawn is issued (step 3).
3. `--to awaiting-plan` once the plan is returned and survives the conflict check (step 5, CHECKPOINT 1 shown).
4. `--to plan-approved --plan-text -` with the approval flags on the King's yes (step 5). On conflict loss (step 4, or the re-entered check) use
   `--to deferred --reason <why>` instead, from `planning`, `awaiting-plan` or `plan-approved` (a re-approved
   plan that now loses a conflict is deferred and no worktree is created); never once a worktree exists.
5. `--to worktree-ready --branch <b> --worktree <abs path>` after **worktree** (step 6).
6. `--to implementing` when the implement spawn is issued (step 8).
7. `--to verifying` when verify starts (step 10).
8. `--to reviewing` when the fresh `reviewer` is spawned (step 11).
9. `--to awaiting-pr` with the approval flags after CHECKPOINT 3 yes (step 12).
10. `--to pr-open --pr <n>` after **pr** (step 13).

Loops: a rejected plan `--to planning`; a verify or review fix `--to implementing`. Failure exits use `--to
halted` or `--to failed`. `halted` is only for a child the King or a failure stops (halted -> failed only); a
wave stop never halts a child.

## Recording approvals

Every King yes that a helper records rides on the `state-advance` that follows it, as `--approval-id <id>
--approval-scope <scope> --approval-words "<verbatim reply>"`. Empty words are refused (exit 2), so re-ask the
King. Only `state-advance` takes these flags; `state-init` does not.

| Checkpoint | Scope | Rides on |
|---|---|---|
| Selection go | `selection` | the first `state-advance` after `state-init`: `--wave 1 --wave-status active` |
| CHECKPOINT 1 | `checkpoint-1` | `--child N --to plan-approved --plan-text -` |
| CHECKPOINT 2 | `checkpoint-2` | the advance after the yes, for a fix loop `--to implementing` |
| CHECKPOINT 3 | `checkpoint-3` | `--child N --to awaiting-pr` |
| Wave ask (exit 6) | `wave-ask` | the resume advance after the King answers |

When CHECKPOINT 2 has no findings and goes on to CHECKPOINT 3, nothing is recorded at `--to reviewing`; CHECKPOINT 3
gets its own approval.

## Run and wave status advances

Run and wave status changes use these exact forms (no `--child`):

- Wave start: `legion_plan.py state-advance --run-id R --wave N --wave-status active`.
- Wave end: `legion_plan.py state-advance --run-id R --wave N --wave-status done` (every child terminal or
  halted), or `--wave-status halted` when a wave stop ended it.
- Wave-gate stop (exit 5 at the wave scope): `legion_plan.py state-advance --run-id R --wave N --wave-status
  halted`, then `legion_plan.py state-advance --run-id R --to wave-stop`, then `legion_plan.py state-advance --run-id R
  --to paused`. On resume: `--to paused` only when the run is still `wave-stop` (skip it when already `paused`),
  then `--to active`, then `--wave N --wave-status active` (wave start).
- Total ceiling stop (exit 5 at the total scope): `legion_plan.py state-advance --run-id R --to ceiling-stop`,
  after the stranded-children rule below.
- Phase 3 wrap-up: `legion_plan.py state-advance --run-id R --to complete`. Legal only when every child is
  terminal or `halted`; otherwise finish or halt each in-flight child first (`--child N --to halted --reason
  <why>`), or leave the run `paused`.
- Cancel by the King: `legion_plan.py state-advance --run-id R --to stopped`, after the stranded-children rule.

## Precondition

`state-init` ran right after the selection go (the pre-run gate used the argv form of `drive-gate`, because no
state existed yet). `state-init` cannot record that go: record it on the first
`state-advance` after init (scope `selection`, see "Recording approvals"). Every gate call below is `legion_plan.py gate --run-id R`.

## Per wave, in order

1. Wave start: `state-advance --run-id R --wave N --wave-status active` (stamps the wave's `started_at`; on a resume
   this also sets a `halted` wave back to `active`). Gate, ONCE per wave and never per spawn batch:
   `legion_plan.py gate --run-id R --scope total --spent-usd S_total`, then
   `legion_plan.py gate --run-id R --scope wave --wave N --spent-usd S_wave`. Each scope passes its OWN figure,
   never the cumulative run spend: `S_total` is `conclave_tools.py spend --since <started_at> --repo-path
   <repo> --repo-path <each worktree>`; `S_wave` is the same command with `--since <that wave's start>` over
   the repo path and that wave's worktrees only (definitions in `budget-and-caps.md`). Exit 5: the stop path.
   Exit 6: ask the King, and record the answer with `wave-ask` on the resume advance.
2. Stacked children first (`--chain`): a child whose `base` is `{type:"stack", issue:m}` may only start once its
   parent `m` is `pr-open`. Read `m`'s status from `state-show`; if it is not `pr-open`, do not claim: defer the
   dependent with `state-advance --run-id R --child N --to deferred --reason needs-merge:#m`. The helper
   enforces this (`--to claimed` on such a child exits 4). Then claim, per child, at wave start only (no
   hoarding of later waves): **assign-grab** with the text rendered by
   `queue_tools.py render --class claim --field by=legion`, then re-read the comments through **inspect** and
   run `queue_tools.py claim-check --by legion`. The result must be `mine`; otherwise that child is `skipped`,
   not driven, and reported (`held`, `stale` or `lost`; a `skipped` advance). `state-advance --to claimed`.
3. Plan spawns (first `state-advance --to planning` per child): ONE message with one plan-phase child per claimed child, each read-only against the clean main
   tree (prompt template in `child-protocol.md`). Wait for all.
4. Conflict check: `legion_plan.py conflict --plans <file> [--prior <file>]`. Exit 0 (`clear`): continue. Exit 8:
   defer every child in the `defer` list, and every `unknown` child unless the King overrides at the
   checkpoint; record each with `state-advance --to deferred --reason <why>` (legal from `planning`). Earlier-wave unmerged children go in `--prior`
   and produce warnings only.
5. Plan checkpoints (a plan the King amends, or any plan re-approved here, RE-ENTERS the conflict check: before
   any worktree is created, re-run `legion_plan.py conflict` over the APPROVED plan texts, then apply the same
   defer rules as step 4): per surviving child, CHECKPOINT 1 in plain chat, serially: the plan, the open questions
   each with a recommended default, and the `PLANNED-FILES` list. `state-advance --to awaiting-plan`.
   Explain that yes approves this plan and starts implementation; amend or reject returns it to planning with
   the King's notes. `state-advance --to plan-approved --plan-text -` plus the approval flags (scope `checkpoint-1`) on the King's yes, with the APPROVED
   plan text (amended or not) on stdin: it is stored as the sidecar
   `.claude/state/legion/<run-id>/child-<N>.plan.txt` for the resume conflict re-check and the `confine-check`
   input (`state-and-resume.md`, "Location and writes"). A rejected plan loops back to `planning` with the
   King's notes.
6. Worktrees: for each approved child, **worktree** (create), then **branch** semantics per its Create step.
   Each worktree sits outside the repo; the path is passed back to the conductor and recorded with
   `state-advance --to worktree-ready --branch <b> --worktree <path>`.
7. Snapshot every worktree and the main tree through **inspect** (commands in "Snapshots and `confine-check`
   input" below): this is the "before".
8. Implement spawns (`state-advance --to implementing` first): ONE message with one implement-phase child per approved child, each given its absolute
   worktree path as its ONLY working directory, the approved plan, and the CHILD-STATE block. Wait for all.
9. Snapshot again ("after"), assemble the `confine-check` input, and run `legion_plan.py confine-check --input
   <file>`. Exit 8: halt each offending
   child (`state-advance --to halted`), report the violation codes, and continue with the others.
10. Verify (`state-advance --to verifying`) per `dev-flow` section 7, through **inspect** using `git -C <worktree>`: the diff touches the listed
    files, the build and tests pass when run again now, counts match, and `git diff --check` is clean. The
    baseline count is taken at the child's branch tip (`dev-flow` section 8).
11. Review (`state-advance --to reviewing`): a FRESH `reviewer` per child (spawned in one message, read-only).
    CHECKPOINT 2 per child, serially: explain which findings a yes sends for fixes and that fixed items are
    verified and reviewed again; unresolved blockers need an explicit override. State the round; follow
    `.claude/context/dev-flow/review-rounds.md`. A yes that sends findings for fixes is recorded (scope
    `checkpoint-2`) on the `--to implementing` advance that follows it.
12. Finalize: CHECKPOINT 3 per child with the exact commit and PR text (the body carries "Residual risks" and
    "Overrides" when any) and the PR target. Explain that yes
    authorizes only that commit and PR to be published, never merged; amend returns the text for revision.
    On yes, `state-advance --to awaiting-pr` with `--approval-id <id> --approval-scope checkpoint-3 --approval-words
    "<verbatim reply>"`; empty words are refused, so re-ask the King.
13. Commit, push and PR, serially, per child: **commit** (message per `.claude/context/dev-flow/checkpoint-3.md`: the config `git.attribution` `ai_tag` and `co_author` lines win over any harness co-author line, put verbatim in the commit brief), **inspect** (post-commit re-verify), **push**, **pr**,
    each call naming `worktree: <path>` so `git-manager` runs `git -C <path>`. After **pr**, `state-advance
    --to pr-open --pr <n>` and record the child's measured `S_child` (per `budget-and-caps.md`) with
    `--spend-usd` as is: it is already that child's own spend, so subtract nothing. Optionally record the run
    total with `--last-usd`. If `spend` reports `usd: null`, say "spend unmeasured" and record nothing, never a
    made-up figure.
    Between a child's phases run
    `legion_plan.py gate --run-id R --scope child --child N --spent-usd S_child` (`S_child` per
    `budget-and-caps.md`).

A wave never starts the next wave until every child is terminal or halted.

## Snapshots and `confine-check` input

The conductor builds the JSON in `plan-interface.md` section `confine-check` from these **inspect** reads (the
conductor assembles the file; `git-manager` only runs the commands). Take them once before the implement
spawn ("before") and once after ("after"):

- `main.path`: the repo root (`git rev-parse --show-toplevel` in the main tree).
- `main.<snap>.head`: `git rev-parse HEAD` in the main tree.
- `main.<snap>.changed`: `git status --porcelain=v1 -uall` in the main tree, one repo-relative path per line
  (untracked files INCLUDED; for a rename entry take both paths; strip the two status columns). Porcelain
  quotes paths containing spaces and `normalize_path` does not unquote them, so such paths appear
  out-of-plan (safe, noisy).
- `children[].worktree`: the absolute path recorded at `worktree-ready`. `branch`: the child's branch.
- `children[].plan`: the child's APPROVED plan text (the one the King approved at CHECKPOINT 1, amended or not),
  read back from the sidecar with `legion_plan.py state-show --run-id R --plan-of N` (the only copy that survives a
  resume).
- `children[].<snap>.changed`: `git -C <worktree> status --porcelain=v1 -uall`, parsed the same way.
- `children[].after.branch`: `git -C <worktree> branch --show-current`.
- `children[].after.commits_ahead`: `git -C <worktree> rev-list --count <start-sha>..HEAD`, where `<start-sha>`
  is the worktree's start sha reported by **worktree** Create (the commit the branch was cut from). Any value
  above 0 means the child committed.
- `children[].after.remote_branch_exists`: `git ls-remote --heads origin <branch>` (the one network read
  allowed by **inspect**); true when it prints a line, false when it prints nothing. A non-zero exit is not
  "false": report it and treat the snapshot as unusable.

## Depth gate

If a spawned `dev-guru` child cannot nest (verify the `Agent` tool in its own list; never infer from a
version), the conductor issues the leaf spawns itself, batching same-role spawns across children into one
message: all `planner` spawns, then all `implementer` spawns, then the engineers, then all `reviewer` spawns.
Phases, checkpoints and worktree confinement are unchanged.

## Failure and halt rules

- A failed verify or a review blocker follows `dev-flow`. If the King abandons a child, mark it `failed`, offer
  to release its claim (own yes), and continue the wave.
- A child cap, a confinement violation or a missing worktree halts that child only. It is never retried in
  the same run.
- A wave gate stop halts the wave: no new spawn, in-flight children stop at the next safe boundary and keep
  their status (NOT `halted`), and the run goes `wave-stop`, then `paused`; resume continues them. A total
  ceiling stop ends the run as `ceiling-stop`.
- Stranded children: a terminal run rejects every child change. BEFORE advancing the run to `ceiling-stop` or
  `stopped`, advance every in-flight child (any status not `pr-open`, `failed`, `skipped`, `deferred` or
  `halted`) with `state-advance --run-id R --child N --to halted --reason <why>`; every in-flight status has a
  `halted` edge. The roll-up lists the halted children.
- There is no park-and-cycle. An unanswered checkpoint is a live question in chat.
- A cap, a ceiling or an approval is never raised, widened or inferred to keep the run going.

## Concurrency

`wave_size` is at most 5. Same-message spawn is for independent children only. The conductor owns every
checkpoint, so a wave's checkpoints are serial even though its children ran in parallel.
