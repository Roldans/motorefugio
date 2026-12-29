# Digest format

Reference for `.claude/scripts/digest_tools.py` and the `daily-digest` skill. The helper is read-only, never calls
`gh` and starts no process. The global option `--config-root DIR` goes before the subcommand. The conductor renders
the helper's output and does no arithmetic.

## summarize

`python .claude/scripts/digest_tools.py [--config-root DIR] summarize --issues PATH --prs PATH --runs PATH --limit N --base-branch B [--now ISO] [--hours N] [--stale-days N]`

| Flag | Default | Meaning |
|---|---|---|
| `--issues PATH` | required | output of `gh issue list` with the fields in the skill; `-` reads stdin |
| `--prs PATH` | required | output of `gh pr list` with the fields in the skill; `-` reads stdin |
| `--runs PATH` | required | output of `gh run list` with the fields in the skill; `-` reads stdin |
| `--limit N` | required | the `--limit` the lists were fetched with (`queue.max_enumerate`), 1 to 200; used to detect truncation |
| `--base-branch B` | required | the branch whose runs count for health |
| `--now ISO` | the current time | test hook and stamp for every time-dependent output |
| `--hours N` | `digest.default_hours` (24) | window length, 1 to 168 |
| `--stale-days N` | `digest.stale_days` (7) | age in days at which an open item is stale, 1 to 365 |

At most one of the three inputs may be `-`.

| Exit | Meaning |
|---|---|
| 0 | digest computed |
| 2 | bad input: unreadable or non-list JSON, two inputs on stdin, an invalid `--now`, a value out of range |
| 7 | refused: the pack is disabled |

## Output: `digest/v1`

| Key | Type | Meaning |
|---|---|---|
| `schema` | string | `digest/v1` |
| `now` | string | the instant used as now |
| `window` | object | `since` (now minus the hours, inclusive) and `hours` |
| `limit` | integer | the `--limit` given |
| `truncated` | object | `issues`, `prs`, `runs`: each true when that list holds at least `limit` entries |
| `done` | object | `prs_merged` and `issues_closed`: the items finished inside the window |
| `in_flight` | object | `prs_open` and `issues_open`: the items still open |
| `attention` | list | open items that need a look; each carries `reasons` |
| `health` | object | `base_branch`, `last_run` and `failing_runs_in_window` |
| `counts` | object | `prs_merged`, `issues_closed`, `prs_open`, `issues_open`, `attention` |
| `notes` | list | strings, for example how many closed-unmerged PRs were ignored |

Items in `done`, `in_flight` and `attention` carry `number`, a redacted `title` and `url`. Open PRs add `draft`,
`checks`, `review` and `age_days`; open issues add `age_days` and `stale`; an `attention` item adds `kind` (`pr` or
`issue`) and `reasons`.

## Rules the helper applies

- Window: since is now minus hours, inclusive.
- Merged PR: state MERGED and `mergedAt` at or after since. Closed issue: state CLOSED and `closedAt` at or after
  since. A PR that is CLOSED and not merged is ignored and counted in `notes`.
- Age: `age_days` is the whole days from `updatedAt` to now (floor). An open item is stale when `age_days` is at
  least `--stale-days`.
- PR checks, from the status-check rollup: empty is `none`; any FAILURE, TIMED_OUT, CANCELLED, STARTUP_FAILURE,
  ACTION_REQUIRED or ERROR is `failing`; otherwise any entry not completed is `pending`; otherwise `passing`.
- Review: the review decision; an empty string is null.
- Attention reasons are a subset of `checks-failing`, `changes-requested` and `stale`. Order: pull requests first,
  then issues, each by number ascending.
- Health uses only the runs on `--base-branch`. `last_run` is the latest run whose status is `completed`, by
  creation time. `failing_runs_in_window` counts runs with conclusion `failure` created at or after since.
- Truncation: `truncated.<list>` is true when the list holds at least `limit` entries. Then the list may be
  incomplete, and the conductor says so; it never says "nothing else".
- Titles go through the shared redaction and are cut at 120 characters.

## Sections rendered

Done, In flight, Needs attention, Health, in that order, with a short truncation line when any `truncated` flag is
true, and the `notes`. The digest is printed in chat only.
