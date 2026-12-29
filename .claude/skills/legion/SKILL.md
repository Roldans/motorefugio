---
name: legion
description: >-
  Operating contract for the Legion: a checkpointed, wave-based fan-out that takes several open issues in
  parallel, one git worktree per child, each to a pull request. The King holds every checkpoint; the Legion
  never merges and never runs from a loop or a schedule. Use when running /legion.
---

# Legion

The Legion fans out; the King decides. It takes a small selection of open issues (named, or enumerated under a
hard spend bound), groups them into waves, runs each wave's children in parallel, each in its own git
worktree, and takes each through the `dev-flow` checkpoints to an open pull request. It never merges, never
deploys, and never runs from a loop, a schedule or a background session. The repo's own `CLAUDE.md` overrides
anything here. The main thread is the conductor, adopting `dev-guru` as its role under the `dev-flow`
conductor rules (`.claude/skills/dev-flow/SKILL.md`); it runs no git or `gh` itself. There is no new agent.

Read values with `python .claude/scripts/config_resolver.py --get <key>`; never hardcode them. Keys used:
`legion.mechanism`, `legion.wave_size`, `legion.max_issues`, `legion.child_cap_usd`, `legion.wave_cap_usd`,
`queue.skip_labels`, `queue.max_enumerate`, `queue.claim_ttl_hours`, `budget.allowance_usd`,
`budget.ceiling_pct`, `budget.rates_usd_per_mtok`, `labels.priority`, `git.branch_template`,
`git.worktree_root`, `github.account`, `retro.transcripts_root`. The null-allowance rule is decided only by
`conclave_tools.py ceiling`, never by reading `budget.allowance_usd` yourself.

## Context files

- `.claude/context/legion/wave-loop.md`: the per-wave loop, step by step, failure and park rules.
- `.claude/context/legion/child-protocol.md`: the child prompt templates, the CHILD-STATE block, `PLANNED-FILES`, capability probes.
- `.claude/context/legion/plan-interface.md`: the frozen `legion_plan.py` interface and exit-code table.
- `.claude/context/legion/state-and-resume.md`: the run state file, `Statuses:` lines and transition tables, re-entry, resume.
- `.claude/context/legion/budget-and-caps.md`: caps, gate scopes, mandatory bounds, honest limits, config keys.
- `.claude/context/legion/autonomy-contract.md`: spawned-conductor rule and the LEGION-STATE block.
- `.claude/context/legion/merge-and-cleanup.md`: roll-up, merge order, retarget guidance, gated cleanup, claim release.
- `.claude/context/legion/headless.md`: the contract for the `headless` mechanism (refused in this release).
- `.claude/context/captain/queue-interface.md`: the frozen queue helper, reused unchanged.

## Cast

| Role | Who | Job |
|---|---|---|
| Conductor | main thread, `dev-guru` role | judgment, every checkpoint, every gate, every spawn, every external write |
| Children | `dev-guru` spawns per phase (or the conductor's leaf spawns, see Depth gate) | plan, then implement, one issue each |
| Squad | `planner`, `implementer`, `reviewer` and the engineers, through `dev-flow` | plan, build, review |
| Quartermaster | `git-manager` | **resolve**, **inspect**, **preflight**, **assign-grab**, **worktree**, **branch**, **commit**, **push**, **pr**, **dev-log**, **cleanup** |

The conductor composes or renders every text; `git-manager` posts it verbatim after **confirmation-relay** (text written to a file outside the repo before it is shown, shown with its `sha256`, posted with `body-file`/`title-file` and the `sha256`: dev-flow section 15).
Spawn every child with `run_in_background: false` (dev-flow section 4): the conductor waits for each child's
result, and for all children spawned in one message, before the next step.

## Phases

### Phase 0 Arm

0. Step 0 auth preflight, after the refusal screen and before `parse-args` and any other agent (also under
   `--dry-run`): see `.claude/context/dev-flow/auth-preflight.md`; STOP on `auth-failed`, `mismatch` or a failed ls-remote.
1. Run `python .claude/scripts/legion_plan.py parse-args --text -` through **inspect**. Exit 7: refuse (see
   Refusals) and stop. Exit 2: ask the King; never guess. If `mechanism_supported` is false, refuse and stop.
2. Run `python .claude/scripts/legion_plan.py state-reentry [--run-id <run-id>]`. Exit 7 (a recent `active`
   Legion run, or an `active` Captain run): refuse and stop. Legion refuses to start while a Captain run is
   active, and the Captain refuses while a Legion run is active. After a `resume` decision on a `paused` run, run
   `legion_plan.py state-advance --run-id R --to active` before any gate or spawn (see
   `.claude/context/legion/state-and-resume.md`, Resume procedure).
3. **resolve**, **preflight** and a clean working tree. A dirty tree: ask the King. The git identity is re-checked per worktree by each
   commit call.
4. Verify that the `labels.priority` labels exist. A missing label is not set up here: tell the King to run
   the label setup of **issue** first.

### Phase 1 Select

1. Enumerate (`gh issue list ...`, the dependencies GET, open PRs, per
   `.claude/context/captain/queue-interface.md`) or, for named ids, read those issues through **inspect**;
   then `queue_tools.py select`. Re-run `select` once with `blocker_states` for the unresolved blockers.
2. Pre-run gate, argv form, ONLY here (no state exists yet): `conclave_tools.py ceiling` (a lower `--cap-usd`
   becomes `--override-usd`), `conclave_tools.py spend --since <now>`, then
   `queue_tools.py drive-gate --phase pre --ceiling-usd X --max-issues N --spent-usd S --started 0`.
   Exit 5: refuse to start. Exit 6: ask the King.
3. `legion_plan.py plan --input <select output> --wave-size N --max-issues N [--chain]`, then
   `legion_plan.py render-table --plan <plan>`. Issues beyond `max_issues` are listed as "not driven".
4. **Selection checkpoint** (plain chat): explain that each "claim" assigns the issue to you (the active
   `gh` account) on GitHub and posts the shown marker comment saying this Legion run is handling it. It is
   not permanent: after `queue.claim_ttl_hours` the claim counts as stale. A yes assigns those issues and
   posts exactly the comments shown, then begins planning the first wave; amend updates the selection and
   shows it again; cancel assigns nothing and posts nothing. Then show the table, the exact claim text per
   child as ONE batch (the yes covers exactly those texts), the caps in plain words (a hard USD figure, or
   "no dollar cap for named issues; work is limited by the issue and wave counts"), the deferred issues
   with reasons, the `--chain` pairs each needing its own yes, and the preflight result. Ask for go, amend,
   a lower cap, or cancel. Nothing external is written before the go.
5. `--dry-run` stops after the table: no claim, no write, no state file, no child spawn (the Step 0
   `git-manager` calls still run).

**State init runs immediately after the selection go**, before any gate that reads state:
`legion_plan.py state-init --plan <plan> ...caps... --mechanism agent [--chain] [--enumerate]`. The caps come
from the `parse-args` output, one flag each: `caps.ceiling_usd` -> `--ceiling-usd` (`none` when null),
`caps.child_cap_usd` -> `--child-cap-usd`, `caps.wave_cap_usd` -> `--wave-cap-usd` (a null cap omits its flag),
`caps.max_issues` -> `--max-issues`, `caps.wave_size` -> `--wave-size`; an enumerated run (`mode: enumerate`) adds
`--enumerate`, and `state-init` then exits 7 `no-budget-cap` unless a USD ceiling results. From then on every gate
call is `legion_plan.py gate --run-id R ...`; the argv `drive-gate` form is never used again. The required
order is: argv gate, then `state-init`, then `gate --run-id`. `state-init` cannot record the go: record it on the
first `state-advance` (see wave-loop.md, "Recording approvals").

### Phase 2 Per wave

Detail in `.claude/context/legion/wave-loop.md`. In order:

1. Wave start `state-advance --run-id R --wave N --wave-status active`, then ONE `legion_plan.py gate --run-id R
   --scope total --spent-usd S_total` per wave (never per spawn batch) and
   `legion_plan.py gate --run-id R --scope wave --wave N --spent-usd S_wave` (between a child's phases:
   `legion_plan.py gate --run-id R --scope child --child N --spent-usd S_child`). Every scope passes its own
   figure, never cumulative run spend (definitions in `.claude/context/legion/budget-and-caps.md`). Exit 5:
   stop path. Exit 6: ask.
2. Claim each child of the wave (a stacked child whose parent issue is not `pr-open` is deferred with
   `needs-merge:#m` instead): **assign-grab** with `queue_tools.py render --class claim --field by=legion`,
   then re-read the comments and run `queue_tools.py claim-check --by legion`; anything but `mine` means that
   child is not driven. Claims are made per wave, at wave start, never ahead.
3. Spawn the plan-phase children in ONE message, each read-only against the clean main tree, each told to end
   its plan with a `PLANNED-FILES` block (template in `child-protocol.md`; a rename is the one line
   `- rename: <old> -> <new>`).
4. `legion_plan.py conflict --plans <children> [--prior <earlier unmerged>]`. Exit 8 (block or unknown): defer
   the losers per the helper's `defer` list; unknown children are deferred unless the King overrides.
5. Per-child plan CHECKPOINT 1, in the main thread, serially.
6. Only for approved, non-deferred children: **worktree** (one per child, outside the repo), passing the
   absolute path back. Then spawn the implement-phase children in ONE message with that path as their only
   working directory.
7. `legion_plan.py confine-check` on before/after snapshots of every worktree and the main tree. Exit 8: halt
   the offending child and report the violation codes.
8. Verify per `dev-flow` section 7 through **inspect** using `git -C <worktree>`; then a FRESH `reviewer` per
   child; CHECKPOINT 2 and CHECKPOINT 3 per child, in the main thread.
9. Commit, push and PR serially through **commit**, **push**, **pr**, each call naming `worktree: <path>`.
   Children never do these.

Child advances, each `legion_plan.py state-advance --run-id R --child N --to <status>`, in order: `claimed`
(after claim-check `mine`), `planning` (at plan spawn), `awaiting-plan`, `plan-approved --plan-text -` (King's
yes with the approval flags, storing the approved plan for resume; or
`deferred --reason <why>` on conflict loss, before any worktree, including a re-approved plan), `worktree-ready --branch <b> --worktree
<path>`, `implementing`, `verifying`, `reviewing`, `awaiting-pr` (with the approval flags), `pr-open --pr <n>`. Full list:
`.claude/context/legion/wave-loop.md`.

Run and wave advances (no `--child`): wave start `state-advance --run-id R --wave N --wave-status active`; wave
end `--wave-status done` or `--wave-status halted`; wave-gate stop `state-advance --run-id R --to wave-stop`
then `state-advance --run-id R --to paused`; total-scope exit 5 `state-advance --run-id R --to ceiling-stop`;
Phase 3 wrap-up `state-advance --run-id R --to complete` (legal only when every child is terminal or `halted`;
otherwise halt or finish them first); King cancel `state-advance --run-id R --to stopped`. Before
`ceiling-stop` or `stopped`, advance every in-flight child with `state-advance --run-id R --child N --to
halted --reason <why>`, because a terminal run rejects child changes. Resume re-spawns `planning` and the
implement, verify and review phases WITHOUT a state-advance (a same-state advance exits 4) and re-asks
`awaiting-plan` and `awaiting-pr`.

Same-message spawn is used only for independent children. `wave_size` is at most 5.

### Phase 3 Wrap-up

Roll-up table (child, PR, status, spend). Merge guidance: every branch by full ref, ordered by
`retro_tools.py order --children <file>`; the Legion never merges, and under `--chain` it lists the retarget
guidance. Gated worktree cleanup, each worktree with its own yes and no `--force`. Offer claim release for
every claim the Legion made (own yes). Retros are not run in-run: hand off `/retrospective` per child. Detail:
`.claude/context/legion/merge-and-cleanup.md`.

### Failure and park

A failed or halted child is recorded and never retried in the same run; the wave continues unless the wave
gate stops it. A child cap halts only that child. There is no park-and-cycle and no waiting loop: an
unanswered checkpoint stays a live question in chat.

## Depth gate

Before relying on a spawned `dev-guru` to nest, verify the `Agent` tool is in its own tool list; never infer
it from a version. If it cannot nest, the conductor issues the leaf spawns itself (`planner`, `implementer`,
the engineers, `reviewer`), batching same-role spawns across children in one message. Phases and checkpoints
do not change, only who spawns.

## Guards against cross-contamination

- One worktree per child; plan-phase children never write.
- Every child prompt states its path confinement and forbids writes to `.claude/state/` and to config.
- Children make no external write: no commit, no push, no PR, no comment, no claim.
- Verified after the fact by `confine-check`, never trusted from a child's report.

## Caps

`legion.max_issues`, `legion.wave_size`, the total ceiling, `legion.wave_cap_usd` and `legion.child_cap_usd`
all apply, and every flag can only LOWER the configured value; raising a cap in-run is refused. Total ceiling
reached: `ceiling-stop`, terminal. Wave cap reached: that wave halts and the run goes `paused`, resumable with
the SAME caps. Child cap reached: that child halts. Caps are checked between spawns and phases, not
mid-spawn, so overshoot inside one spawn is possible: say so plainly. Enumerating without a hard USD bound is
refused (`no-budget-cap`); named ids may run without one, and the King is told so. Spend per child is
attributed from its worktree path where the transcript tooling supports it; that is UNVERIFIED, so per-wave
and total figures are the honest fallback (probe in `docs/P6-dry-run.md`). Detail: `budget-and-caps.md`.

## Refusals

The Legion refuses, and does nothing else, when any of these hold:

- the arguments carry a loop, cron, schedule, background, unattended or daemon form, `--semi-unattended`, or
  the harness loop command (`parse-args` exit 7; the command screens these before Step 0, so nothing is
  spawned);
- `mechanism` is `headless` (this release runs no headless child; `parse-args` reports `mechanism_supported`);
- an attempt to raise any cap or ceiling in-run;
- enumeration without a hard USD bound (`no-budget-cap`, exit 7);
- another run is `active` (`state-reentry` exit 7);
- `AskUserQuestion` is not in its own tool list (spawned or headless): it returns the selection payload under
  `needs-input` and stops;
- any request to merge, deploy or force a cleanup.

Issues inferred as `investigate` are deferred with a pointer to `/captain` or `/investigate`. The honest
limit: the model cannot see its invocation channel with certainty. The layers are the arguments guard, the
re-entry guard, and the structural fact that the selection checkpoint needs a live human answer.

## Evidence rule

Any "done", "ready", "pushed" or "merged" claim cites a command result from this session, never memory. A claim
marker, a PR number, a branch name or a worktree path in a report comes from a re-read.

## Returned-checkpoint contract

If this skill runs inside a spawned agent it cannot ask the King. At the selection checkpoint or any other
checkpoint it composes the complete payload, returns `needs-input` under the `## Agent report` trailer, and
STOPS; it never starts a wave and never waits or assumes an answer. The main thread relays and re-spawns FRESH
with a LEGION-STATE block. See `.claude/context/legion/autonomy-contract.md`.

## Never

- No merge, deploy, release-cut or destructive git; no `--force` on a worktree removal.
- No write without a live yes of the right scope.
- No loop, cron, background run, or semi-unattended mode.
- No in-run raise of any cap or ceiling; a run past a ceiling stop is a fresh run.
- No consent inferred from silence, or carried across runs or a resume.
- No external write by a child; no edit of instruction files, and no edit of an issue body.
