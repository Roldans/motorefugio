# State and resume

A run's durable state lives in a local, gitignored file, never in comments (a comment would be an external
write on every transition). The queue helper owns the file; the conductor only calls it through **inspect**.

## Location and writes

`<config root>/.claude/state/captain/<run-id>.json`, gitignored. The run id is `YYYYMMDDTHHMMZ-<4hex>`, or
`--run-id`, and must match `[A-Za-z0-9._-]+`.

- The resolved path must sit under the state directory (resolve, then `os.path.commonpath`), so a symlink or a
  `..` escape fails with exit 2 and writes nothing.
- Writes are atomic: a temp file in the same directory, then `os.replace`, with LF newlines.
- The file is capped at 400 KB. Every read and write validates the schema.
- Only `state-init` and `state-advance` write; `state-show` and `state-reentry` read.

## Schema `captain-state/v1`

```
{schema, run_id, mode:"supervised"|"semi-unattended", kind:"queue"|"plan", plan_issue:int|null,
 started_at, updated_at, status,
 caps:{max_issues, ceiling_usd:number|null, repoll_minutes, max_repolls}, caps_hash,
 waits:{count, seconds},
 spend:{since, last_usd:number|null, issue_costs:[number]},
 items:[{key, number:int|null, task:str|null, title(<=120, redacted), prio, kind, status,
         branch, base, pr:int|null, park_reason, resume_at, checkpoint:{id, url, at}|null,
         spend_usd, retro:"due"|"deferred"|"done"|"skipped"|null}],
 approvals:[{id, scope, words(redacted, <=500), at}]}
```

Invariants:

- Empty or whitespace-only approval words are rejected by `state-advance`; a null `spend.last_usd` with no recorded
  item spend shows as "unmeasured" (`spend_status` in the queue `state-show --summary`; `partial` when only some
  driven items have a figure, with their keys in `unmeasured_items`).
- `caps_hash` is the first 16 hex of the sha256 over the canonical caps JSON. A mismatch on read exits 3
  ("caps changed in-run: start a fresh run"). No `state-advance` path edits caps; `--max-issues` and
  `--cap-usd` can only lower, and only at arming.
- An item with a non-null `branch` can never enter `parked`.
- `waits.count` may not exceed `caps.max_repolls`; the call that would exceed it exits 5.

## Run statuses

Statuses: `active`, `paused`, `stopped`, `done`, `ceiling-stop`, `refused`.

| From | To |
|---|---|
| `active` | `paused`, `stopped`, `done`, `ceiling-stop` |
| `paused` | `active`, `stopped` |

`stopped`, `done`, `ceiling-stop` and `refused` are terminal. A ceiling stop is never resumable; a fresh run
is the only way past it. `refused` is reserved: a valid terminal status that no helper path currently
reaches (refusals exit 7 before any state file exists).

## Item statuses

Statuses: `queued`, `claimed`, `planning`, `awaiting-plan`, `implementing`, `reviewing`, `awaiting-pr`,
`pr-open`, `parked`, `done`, `skipped`, `failed`.

| From | To |
|---|---|
| `queued` | `claimed`, `skipped`, `parked` |
| `claimed` | `planning`, `parked`, `failed` |
| `planning` | `awaiting-plan`, `done`, `parked`, `failed` |
| `awaiting-plan` | `planning`, `implementing`, `done`, `parked`, `failed` |
| `implementing` | `reviewing`, `failed` |
| `reviewing` | `implementing`, `awaiting-pr`, `failed` |
| `awaiting-pr` | `pr-open`, `failed` |
| `parked` | `planning`, `awaiting-plan`, `skipped`, `failed` |

Terminal items are `pr-open`, `done`, `skipped` and `failed`.

- `awaiting-plan` means waiting on the King at the issue's first checkpoint: plan approval, or for an
  investigate issue the report.
- `done` is the terminal state of an investigate issue (no PR). `pr-open` is the terminal success state of an
  implement or docs issue.
- Parking is therefore possible only before a branch exists. A post-branch unanswered checkpoint is a wait,
  and when the bound is exhausted the run goes to `paused`.

## Re-entry (`state-reentry`)

- A Legion run `active` in `.claude/state/legion/` with `updated_at` inside the same window: exit 7, on both
  the fresh-start and the `--resume` path. The Captain never starts beside a Legion run.
- `--resume <run-id>`: valid only if that run is `paused`, or `active` and orphaned. Output
  `{decision:"resume"}`. A run in a terminal status is refused.
- No `--resume`, and a run is `active` with `updated_at` within the fixed 120-minute window: exit 7 (a
  possible loop re-fire or a concurrent run).
- No `--resume`, and an `active` run older than that window: `{decision:"orphaned", run_id}`; the conductor
  asks the King whether to resume or discard.
- Otherwise `{decision:"new"}`.
- Every wait and checkpoint touches `updated_at` through `state-advance --heartbeat` (accepted but advisory: the
  flag itself changes nothing, any `state-advance` write refreshes `updated_at`), so a live run is never
  orphaned.

## Resume procedure

Requires the King present. Show the state, then re-verify live facts before relying on any of it: issue
states, PR states, branch existence, the current branch, a clean tree. Re-ask standing consent from scratch.
A post-branch item resumes only if the current branch equals the item's `branch` and the tree state matches;
otherwise tell the King the one command to run and stop. `spend.since` stays the original `started_at`, so
caps are per run, including across a resume.

## Compaction

The Captain cannot invoke the harness compact command. It writes the state and recommends compaction at Q2. In semi-unattended
mode it keeps only per-issue digests in context. A fresh session using `--resume` loses nothing, because every
durable fact is in the state file. `captain.max_issues` bounds context growth. Re-probe whether the harness
exposes a compaction hook before relying on this note.
