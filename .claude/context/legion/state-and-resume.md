# State and resume

A run's durable state lives in a local, gitignored file, never in comments (a comment would be an external
write on every transition). The Legion helper owns the file; the conductor only calls it through **inspect**.

## Location and writes

`<config root>/.claude/state/legion/<run-id>.json`, gitignored through `.claude/state/`. The run id is
`YYYYMMDDTHHMMZ-<4hex>` and must match `[A-Za-z0-9._-]+`.

- The resolved path must sit under the state directory (resolve, then `os.path.commonpath`), so a symlink or a
  `..` escape fails with exit 2 and writes nothing.
- Writes are atomic: a temp file in the same directory, then `os.replace`, with LF newlines, under the state
  lock (a lock conflict exits 4).
- Only `state-init` and `state-advance` write; `state-show` and `state-reentry` read. Children never write
  here.
- Approved plans: when the King approves a child's plan, `state-advance --child N --to plan-approved --plan-text
  -` (the approved plan text, amended or not, on stdin; a path also works) writes ONE sidecar,
  `<config root>/.claude/state/legion/<run-id>/child-<N>.plan.txt` (same confinement, atomic, LF, size-capped).
  It is written before the state file, so a crash between the two leaves the child `awaiting-plan`, which resume
  re-asks and re-stores. `state-show --run-id R --plan-of N` prints it (exit 3 when it is missing). The
  directory sits under `.claude/state/`, so it is gitignored, and it is a `legion_plan.py` write, so the
  **inspect** confined-write exception covers it. A resume uses the sidecars for the conflict re-check and as the
  `plan` field of `confine-check`; the conductor never has to keep plan text in context across a session.

## Schema `legion-state/v1`

```
{schema, run_id, mechanism, chain, started_at, updated_at, status,
 caps:{max_issues, wave_size, ceiling_usd:number|null, child_cap_usd:number|null, wave_cap_usd:number|null},
 caps_hash,
 spend:{since, last_usd:number|null, wave_costs:[number], child_costs:[number]},
 waves:[{n, status, children:[int], started_at:ISO|null}],
 children:[{number, wave, rank, kind, status, branch, base, worktree, pr:int|null, spend_usd, reason,
            started_at:ISO|null}],
 approvals:[{id, scope, words(redacted, <=500), at}]}
```

Invariants:

- Empty or whitespace-only approval words are rejected by `state-advance`; a null `spend.last_usd` with no
  `child_costs` means spend is unmeasured, and the conductor says "spend unmeasured" in prose (Legion `state-show`
  has no `--summary` or `spend_status`).
- `caps_hash` is the first 16 hex of the sha256 over the canonical caps JSON. A mismatch on read exits 3
  ("caps changed in-run: start a fresh run"). No `state-advance` path edits caps; every cap flag can only lower,
  and only at arming.
- A resume re-reads the same caps; it never raises them.
- `started_at` on a wave and on a child is additive to `legion-state/v1`: `state-init` writes `null`, a document
  without the key is still valid and reads as `null`. `state-advance --wave N --wave-status active` stamps the
  wave's `started_at` the first time only, and `--to claimed` stamps the child's the first time only, so a
  resume keeps the original spend windows (`budget-and-caps.md`, "Measuring spend").

## Run statuses

Statuses: `active`, `paused`, `wave-stop`, `ceiling-stop`, `complete`, `stopped`.

| From | To |
|---|---|
| `active` | `paused`, `wave-stop`, `ceiling-stop`, `complete`, `stopped` |
| `wave-stop` | `paused`, `stopped` |
| `paused` | `active`, `stopped` |

`ceiling-stop`, `complete` and `stopped` are terminal. A ceiling stop is never resumable; a fresh run is the
only way past it. `wave-stop` records that the wave gate stopped a wave; the conductor then moves the run to
`paused`, which is resumable with the SAME caps. `wave-stop` is itself resumable (`state-reentry` treats it like
`paused`), so a crash between the two advances loses nothing. A run-level status change is `state-advance --run-id R --to
<run status>` without `--child`.

## Child statuses

Statuses: `queued`, `claimed`, `worktree-ready`, `planning`, `awaiting-plan`, `plan-approved`, `implementing`,
`verifying`, `reviewing`, `awaiting-pr`, `pr-open`, `halted`, `failed`, `skipped`, `deferred`.

| From | To |
|---|---|
| `queued` | `claimed`, `deferred`, `skipped`, `halted`, `failed` |
| `claimed` | `planning`, `worktree-ready`, `deferred`, `skipped`, `halted`, `failed` |
| `planning` | `awaiting-plan`, `deferred`, `halted`, `failed` |
| `awaiting-plan` | `planning`, `plan-approved`, `deferred`, `halted`, `failed` |
| `plan-approved` | `worktree-ready`, `implementing`, `deferred`, `halted`, `failed` |
| `worktree-ready` | `planning`, `implementing`, `halted`, `failed` |
| `implementing` | `verifying`, `halted`, `failed` |
| `verifying` | `implementing`, `reviewing`, `halted`, `failed` |
| `reviewing` | `implementing`, `awaiting-pr`, `halted`, `failed` |
| `awaiting-pr` | `pr-open`, `halted`, `failed` |
| `halted` | `failed` |

Terminal children are `pr-open`, `failed`, `skipped` and `deferred`.

- The normal path is `queued`, `claimed`, `planning`, `awaiting-plan`, `plan-approved`, `worktree-ready`,
  `implementing`, `verifying`, `reviewing`, `awaiting-pr`, `pr-open`. The plan phase runs read-only against the
  clean main tree, and a worktree is created only after the child's plan is approved and it survives the
  conflict check, so `worktree-ready` follows `plan-approved`. The edges `claimed` to `worktree-ready` and
  `worktree-ready` to `planning` are RESERVED: they stay legal in the table for a future child whose worktree is
  made before its plan, but nothing in this release produces them.
- `halted` is only for a child the King or a failure stops: its own cap, a confinement violation, a missing
  worktree, or the King. A wave stop does NOT halt in-flight children; they keep their status and resume. A
  halted child is recorded and never retried in the same run; its only exit is `failed` (halted -> failed only;
  the King finishes it by hand, for example with `/task`).
- Producers of the rarer edges: `queued` -> `skipped` is a claim-check that is not `mine`, and `queued` ->
  `deferred` is a conflict, an unmet `needs-merge` (including a stacked child whose parent is not `pr-open`,
  see `wave-loop.md`) or an `unknown` plan. `claimed` -> `skipped` or `deferred` has ONE producer: a resume
  that re-checks the claim or the blockers and finds the claim lost or held (`skipped`) or a blocker (`deferred`).
  Inside a wave the claim-check runs before `--to claimed`, so no in-wave path produces that edge.
- `awaiting-plan` means waiting on the King at the child's first checkpoint.
- `deferred` is reachable only until a worktree exists or implementation starts (from `queued`, `claimed`,
  `planning`, `awaiting-plan` or `plan-approved`; never from `worktree-ready` onward): for a conflict (including
  one found at the plan phase, or on re-entering the conflict check where a re-approved plan now loses; no
  worktree is created then), an unmet `needs-merge`, an `unknown` plan or an `investigate` kind. `skipped` is reachable only from `queued` or `claimed`, for a lost or held claim.

## Re-entry (`state-reentry`)

- `--run-id <run-id>`: valid only if that run is `paused` or `wave-stop`, or `active` and orphaned (`updated_at`
  older than the fixed 120-minute window). Output `{decision:"resume"}`. A `paused` or `wave-stop` run is subject
  to the same refusal as any other: another `active` Legion run inside the window, or an `active` Captain run,
  is exit 7. A run in a terminal status is refused (exit 7).
- No `--run-id`, and a Legion run is `active` with `updated_at` within the fixed 120-minute window: exit 7.
- No `--run-id`, and an `active` Captain run in `.claude/state/captain/` within the same window: exit 7. The
  Legion refuses to start while a Captain run is active. The Captain's own `state-reentry` makes the
  mirror check of `.claude/state/legion/`, so the refusal runs in both directions.
- No `--run-id`, and an `active` Legion run older than the window: `{decision:"orphaned", run_id}`; the
  conductor asks the King whether to resume or discard.
- Otherwise `{decision:"new"}`.
- Every checkpoint and phase boundary goes through `state-advance`, which refreshes `updated_at`, so a live run
  is never orphaned.

## Resume procedure

Requires the King present. After `state-reentry --run-id R` returns `{decision:"resume"}`, run
`legion_plan.py state-advance --run-id R --to active` (a `paused` run becomes `active` again before any gate or
spawn; a `wave-stop` run takes `state-advance --run-id R --to paused` first, then `--to active`; an orphaned run
is already `active`, so no advance is needed). A crash between the two advances is recoverable: the run is then
`paused`, and `state-reentry --run-id R` answers `resume` again. Show the state, then re-verify live facts before
relying on any of it: issue states, PR states, claim markers, `git worktree list`, each worktree's branch and
cleanliness, and the main tree. Re-ask every approval from scratch; consent is not carried over.

Re-entry per in-flight child status (a same-state advance is illegal and exits 4, so never re-advance to the
status the child already has):

| Status | On resume |
|---|---|
| `queued` | a child of a `halted` (or never started) wave: claim it per `wave-loop.md` step 2 (**assign-grab**, then `claim-check`; not `mine` -> `--to skipped`), `--to claimed`; set its wave back to `active` (`--wave N --wave-status active`) and run the total and wave gates first |
| `claimed` | re-run `claim-check`; not `mine` -> `--to skipped` (a blocker found -> `--to deferred --reason <why>`); otherwise continue to the plan spawn (`--to planning`) |
| `planning` | re-spawn the plan phase, NO state-advance |
| `awaiting-plan` | re-ask CHECKPOINT 1, then advance on the answer (re-storing the approved plan with `--plan-text -`) |
| `plan-approved` | re-run the conflict check over the STORED approved plans (`state-show --run-id R --plan-of N`; a missing sidecar -> re-ask CHECKPOINT 1); create the worktree, or defer if it now loses |
| `worktree-ready` | continue to the implement spawn |
| `implementing`, `verifying`, `reviewing` | re-spawn that phase, NO state-advance |
| `awaiting-pr` | re-ask CHECKPOINT 3: yes -> proceed to **commit**, **push**, **pr** (then `--to pr-open --pr <n>`); no -> `--to halted --reason <why>` |

A crash part-way through commit, push or pr leaves the child at `awaiting-pr` with some of those done. On resume,
FIRST read what exists through **inspect** (`git -C <worktree> log`, `git ls-remote --heads origin <branch>`,
`gh pr list --head <branch>`), then continue only the missing steps, or halt the child if the picture is not
clear. Never repeat a commit, push or PR that already exists. The approved plan sidecar also serves
`confine-check` on the resumed child.

A wave stop leaves in-flight children in their status (not `halted`); the run goes `wave-stop` -> `paused`, and
resume continues them as above (the wave is set back to `active` first). A child with a recorded worktree
resumes only if the worktree still exists, is listed, and sits on the child's `branch`; otherwise tell the King
the one command to run and stop. `spend.since` stays the original `started_at`, so caps are per run, including
across a resume.

## Compaction

The Legion cannot invoke the harness compaction command. It writes the state and recommends compaction between
waves. A fresh session with `--resume` loses nothing, because every durable fact is in the state file. Keep only
per-child digests in context. Re-probe whether the harness exposes a compaction hook before relying on this.
