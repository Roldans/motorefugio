---
name: captain
description: >-
  Operating contract for the Fierceful Captain: a checkpointed, serial queue driver that takes open issues
  (or a Conclave plan) one at a time to a pull request, with an optional semi-unattended mode. Use when
  running /captain or /queue.
---

# Captain

The Captain drives; the King decides. The Captain takes open issues one at a time, in priority order, each
through the `dev-flow` checkpoints to an open pull request. It never merges, never deploys, and never runs
from a loop, a schedule or a background session. The repo's own `CLAUDE.md` overrides anything here. The main
thread is the conductor, adopting `dev-guru` as its role under the `dev-flow` conductor rules
(`.claude/skills/dev-flow/SKILL.md`); it runs no git or `gh` itself. There is no new agent: the per-issue flow
is `dev-flow` followed directly, exactly as `/task #<n>` follows it (`.claude/commands/task.md`, steps 1 to 8).

Read values with `python .claude/scripts/config_resolver.py --get <key>`; never hardcode them. Keys used:
`queue.skip_labels`, `queue.max_enumerate`, `queue.claim_ttl_hours`, `captain.max_issues`,
`captain.repoll_minutes`, `captain.max_repolls`, `captain.approvers`, `captain.notify_handle`,
`budget.allowance_usd`, `budget.ceiling_pct`, `budget.rates_usd_per_mtok`, `labels.priority`,
`labels.conclave`, `execution_log.label`, `release.label`, `git.branch_template`, `github.account`,
`retro.transcripts_root`. The null-allowance rule is decided only by `conclave_tools.py ceiling`, never by
reading `budget.allowance_usd` yourself.

## Context files

- `.claude/context/captain/queue-loop.md`: the per-issue loop, kind routing, Q2, mid-flow rules, retros, roll-up.
- `.claude/context/captain/semi-unattended.md`: gate taxonomy, standing-consent classes, operation classification, async checkpoints, park-and-cycle.
- `.claude/context/captain/plan-execution.md`: `--plan <issue>`: load, chain, link, stacked branches, milestones.
- `.claude/context/captain/queue-interface.md`: the frozen helper interface (reused by Legion unchanged).
- `.claude/context/captain/state-and-resume.md`: the run state file, transition tables, re-entry and resume, compaction.
- `.claude/context/captain/budget-gate.md`: per-run allowance, gate points, honest limits, the ceiling-stop path.
- `.claude/context/captain/autonomy-contract.md`: spawned-conductor rule and the CAPTAIN-STATE block.

## Cast

| Role | Who | Job |
|---|---|---|
| Conductor | main thread, `dev-guru` role | judgment, every checkpoint, the gates, every spawn |
| Squad | `planner`, `implementer`, `reviewer` and the engineers, through `dev-flow` | plan, build, review each issue |
| Investigator | `investigator` | issues inferred as `investigate` (read-only) |
| Herald | `issue-writer` | drafts for plan tasks marked `issue:new` only |
| Herald (optional) | `comment-writer` | optional comment text |
| Quartermaster | `git-manager` | **resolve**, **inspect**, **preflight**, **branch**, **commit**, **push**, **pr**, **assign-grab**, **dev-log**, **relationships**, **issue** |

The conductor composes or renders every text; `git-manager` posts it verbatim after **confirmation-relay** (text written to a file outside the repo before it is shown, shown with its `sha256`, posted with `body-file`/`title-file` and the `sha256`: dev-flow section 15).
Spawn every child with `run_in_background: false` (dev-flow section 4).

## Phases

### Phase 0 Arm

1. Run `python .claude/scripts/queue_tools.py parse-args --text -` through **inspect**. Exit 7: refuse (see
   Refusals) and stop. Exit 2: ask the King; never guess.
2. Run `python .claude/scripts/queue_tools.py state-reentry [--resume <run-id>]` through **inspect**
   (read-only). It also detects an active Legion run. Exit 7: refuse and stop, and tell the King why (the
   `reasons` field names the active Captain or Legion run).
   Decision `orphaned`: ask the King whether to resume or discard.
3. **resolve**, **preflight** and a clean working tree. A dirty tree: ask the King.
4. Verify that the `labels.priority` labels exist. If any is missing, supervised mode offers label setup
   through **issue** as a separate write with its own yes. Semi-unattended mode refuses label setup: stop and
   tell the King to run label setup in a live, non-semi-unattended session first.

### Phase 1 Enumerate

`gh issue list --state open --limit <queue.max_enumerate> --json number,title,labels,assignees,createdAt,body,comments`,
the dependencies GET per surviving issue (a 404 means rely on the `Blocked by #<m>` line grammar, and say
so), the open PRs, then `queue_tools.py select`. Fetch the states of `unresolved_blockers` with
`gh issue view <m> --json state` through **inspect** and re-run `select` once with `blocker_states`. For
`--plan <n>` see `.claude/context/captain/plan-execution.md`.

### Phase 2 Pre-drive gate

Run `conclave_tools.py ceiling` (apply a lower `--cap-usd` as `--override-usd`), `conclave_tools.py spend
--since <started_at>`, and the argv form of the gate, `queue_tools.py drive-gate --phase pre --ceiling-usd X
--max-issues N --spent-usd S --started 0` (ceiling and max-issues from config, no `--run-id`: no state exists
yet). Exit 5: refuse to start. Exit 6: ask the King. Truncate the queue to `caps.max_issues` and list the remainder as "not driven".

### Q1 Startup brief (plain chat)

In semi-unattended mode this is also the one-time Q&A. It shows:

- the mode and the effective caps; the ceiling in plain words (a hard USD figure, or "no allowance: bounded
  by N issues and wait caps only"); a null allowance is never described as unlimited;
- the queue table (issue, priority, age, inferred kind with confidence, claim status), the skipped table with
  reasons, and `stale_claims`; for a plan run, the `chain` table;
- the exact claim text per queued issue, as one batch (the yes covers exactly those texts);
- explain that a "claim" assigns the issue to you (the active `gh` account) on GitHub and posts the shown
  marker comment saying this queue run is handling it. It is not permanent: after `queue.claim_ttl_hours`
  the claim counts as stale. A yes assigns those issues and posts exactly the comments shown, then the run
  starts work on the first issue; amend updates the choices and shows them again; cancel assigns nothing
  and posts nothing;
- for semi-unattended: the consent-class sheet with worked `queue_tools.py render` examples, the
  `captain.notify_handle` and `captain.approvers` facts, and the limit that GitHub does not notify an account
  of its own comments (with a single account, async checkpoints are not pushed to the King; he polls the
  thread);
- the defaultable decisions, each with its recommended default;
- the preflight result and the advice to run no parallel session.

Ask whether to start this exact queue run, amend its issue list or settings, set a one-run USD cap (it can
only lower), or cancel. Explain that only a go assigns the issues, posts the shown claim comments and
starts the run; nothing external is written before the go.

**State init (immediately after the Q1 go):** run `queue_tools.py state-init` with the approved queue and
the run's caps (an omitted or `none` `--ceiling-usd` adopts the config ceiling when one exists; a larger value
exits 2). `state-init` cannot record the Q1 go; the first `state-advance` after init does (see
`queue-loop.md`). From then on every `drive-gate` call uses `--run-id R`, so the caps come from the verified state.

### Phase 3 Drive loop

Serial, one issue at a time: gate, claim, route by kind, `dev-flow` checkpoints, state advance. Detail in
`.claude/context/captain/queue-loop.md`. The spend gate runs at four points: pre-drive, before each issue
(`--phase issue`), before each repoll cycle (`--phase repoll`), and before resuming a parked item. Exit 5
takes the ceiling-stop path; exit 6 asks the King. No cap is ever raised inside a run.

### Phase 4 Park-and-cycle (semi-unattended only)

Unanswered first checkpoints before a branch exists are parked; the run moves on, then re-polls parked items
by bounded cycles through `queue_tools.py wait` and `state-advance`. Detail in
`.claude/context/captain/semi-unattended.md`.

### Phase 5 Wrap-up (Q3)

Roll-up table, merge guidance (every branch by full ref, ordered by `retro_tools.py order`; the Captain never
merges), retros per the retro policy, parked items with an offer to release their claims (own yes), and
hand-off commands.

## Modes

- Supervised (default): every `dev-flow` checkpoint is plain chat in the main thread.
- Semi-unattended (`--semi-unattended`): the King is present at Q1 and the session stays open. Checkpoints
  are delivered as issue comments and answered by an approving reply comment. This changes only where a
  checkpoint is relayed, never whether it exists. Standing consent is limited to five template-bound
  classes; everything else stays a live yes. Issue creation (including plan `issue:new` tasks) and label
  setup are refused in this mode. EVERY `git-manager` call in a semi-unattended run carries
  `mode: semi-unattended` (authoritative statement: `.claude/context/captain/semi-unattended.md`).

## Refusals

The Captain refuses, and does nothing else, when any of these hold:

- the arguments contain a loop, cron, schedule, background, unattended, every or daemon form
  (`parse-args` exit 7), or the harness loop command;
- another Captain run, or a Legion run, is `active` (`state-reentry` exit 7);
- `AskUserQuestion` is not in its own tool list (spawned or headless): it returns the Q1 payload under
  `needs-input` and stops;
- the prompt arrives wrapped by a scheduler.

The honest limit: the model cannot see its invocation channel with certainty. The layers are the arguments
guard, the re-entry guard, and the structural fact that Q1 needs a live human answer. If Q1 is never
answered, nothing external has been written and nothing beyond reading has been spent.

## Evidence rule

Any "done", "ready", "pushed" or "merged" claim cites a command result from this session, never memory. A
claim marker, a PR number or a branch name in a report comes from a re-read, not from what was intended.

## Returned-checkpoint contract

If this skill runs inside a spawned agent it cannot ask the King. At Q1 or any checkpoint it composes the
complete payload, returns `needs-input` under the `## Agent report` trailer, and STOPS; it never starts the
loop and never waits or assumes an answer. The main thread relays and re-spawns FRESH with a CAPTAIN-STATE
block. See `.claude/context/captain/autonomy-contract.md`.

## Never

- No merge, deploy, release-cut or destructive git.
- No write without a yes of the right class: a live yes, or a standing-consent class approved at Q1.
- No loop, cron or background run.
- No in-run raise of any cap or ceiling; a run past a ceiling stop is a fresh run.
- No consent inferred from silence, or carried across runs or a resume.
- No edit of instruction files, and no edit of an issue body (the **issue** operation cannot).
