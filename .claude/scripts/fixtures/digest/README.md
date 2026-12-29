# Digest fixtures

Synthetic lists in the shape of `gh issue list`, `gh pr list` and `gh run list` `--json` output. Every URL uses
`example.test`, every repo is `demo-org/demo`. The oracle below was worked out by hand, independently of the helper.

Parameters: now `2026-03-10T12:00:00Z`, hours 24 (window starts `2026-03-09T12:00:00Z`, inclusive), stale days 7,
base branch `main`.

## Issues

| # | State | Time | Outcome |
|---|---|---|---|
| 1 | CLOSED | closedAt 03-10 08:00:00 | done |
| 2 | CLOSED | closedAt 03-09 11:59:59 | out of window |
| 3 | CLOSED | closedAt 03-09 12:00:00 | done (the window start is inclusive) |
| 4 | OPEN | updatedAt 03-10 09:00:00 | age 0, in flight |
| 5 | OPEN | updatedAt 03-03 12:00:00 | age 7 (exactly seven days), stale, needs attention |
| 6 | OPEN | updatedAt 03-03 12:00:01 | age 6 (one second short), not stale |

## Pull requests

| # | State | Detail | Outcome |
|---|---|---|---|
| 10 | MERGED | mergedAt 03-10 10:00:00 | done |
| 11 | MERGED | mergedAt 03-08 10:00:00 | out of window |
| 12 | OPEN | CHANGES_REQUESTED, one SUCCESS and one FAILURE check | checks failing; attention: checks-failing, changes-requested |
| 13 | OPEN | draft, no checks, updatedAt 03-01 12:00:00 | checks none, age 9, stale; attention: stale |
| 14 | OPEN | APPROVED, one IN_PROGRESS check, updatedAt 03-10 09:30:00 | checks pending, not stale |
| 15 | CLOSED | not merged | ignored, counted in notes |

## Runs (base branch main)

| Run | Branch | Detail | Outcome |
|---|---|---|---|
| r1 | main | completed, success, 03-10 06:00 | the last completed run |
| r2 | main | completed, failure, 03-09 18:00 | counted as failing in the window |
| r3 | main | completed, failure, 03-08 18:00 | before the window, not counted |
| r4 | main | in progress, 03-10 11:30 | newest but not completed, so not the last run |
| r5 | feature | completed, failure, 03-10 05:00 | other branch, excluded |

## Expected totals

- counts: prs_merged 1, issues_closed 2, prs_open 3, issues_open 3, attention 3
- attention, in order: PR 12 [checks-failing, changes-requested], PR 13 [stale], issue 5 [stale]
- health: last run r1 with conclusion success, failing_runs_in_window 1
- `--limit 6`: truncated issues true, prs true (both lists hold 6), runs false (5 runs)
- `--limit 7`: truncated is false for all three lists
- notes: one line about the one PR closed without merge
