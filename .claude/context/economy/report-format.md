# Report format

Reference for `.claude/scripts/economy_tools.py`. Every figure is an estimate computed from local session
transcripts. The helper is read-only; the global option `--config-root DIR` goes before the subcommand.

## Scope flags (report, pricing-check, context; `--pricing-file` only on report and pricing-check)

| Flag | Default | Meaning |
|---|---|---|
| `--root DIR` | the transcripts root, resolved as the retrospective helper does | where the session transcripts are read from |
| `--repo-path P` (repeatable) | the current directory | a session counts only when a record's cwd is under a repo path |
| `--all-repos` | off | ignores the cwd gate; the output never contains any path |
| `--max-bytes N` | 100000000 | a transcript larger than this is skipped, with a note |
| `--max-files N` | 2000 | cap on the number of transcript files read |
| `--now ISO` | the current time | test hook for every time-dependent output |
| `--pricing-file F` | `.claude/context/pricing.json` | the price file (report and pricing-check only); the output says `default` or `custom`, or `config` when a non-empty `budget.rates_usd_per_mtok` overrides it |

## report flags

| Flag | Default | Meaning |
|---|---|---|
| `--days N` | `economy.default_days` (7) | a window of N days ending at `--until`; mutually exclusive with `--since` |
| `--since ISO` | none | window start, inclusive |
| `--until ISO` | now | window end, exclusive |
| `--issue N` | none | the issue number to drill into; attribution is in `attribution.md` |
| `--top N` | 15 | keeps the top N buckets of `by_skill` and `by_issue`; the rest fold into `(other)`. `by_model` and `by_day` are never folded |
| `--strict` | off | exit 6 when there is any alert |
| `--format json\|md` | json | `md` renders the same numbers as `json` |

Bad input (`--days 0`, `--days` with `--since`, an invalid ISO date, a non-integer `--issue`) exits 2.

## Output: `economy-report/v1`

| Key | Type | Meaning |
|---|---|---|
| `schema` | string | always `economy-report/v1` |
| `window` | object `{since, until}` | ISO UTC bounds of the window |
| `scope` | object `{all_repos, repo_paths}` | `repo_paths` is a count only |
| `sessions` | integer | transcript files that matched the scope |
| `messages` | integer | counted messages after de-duplication |
| `coverage` | object `{oldest_record_at, newest_record_at}` | the transcript coverage; days older than the oldest record are unmeasured, not zero |
| `pricing` | object `{as_of, stale, source, source_file}` | `source_file` is `default`, `custom` or `config`; with `config`, `as_of`, `stale` and `source` are null |
| `totals` | bucket | the whole window |
| `by_model` | object keyed by model id, each a bucket | per model |
| `by_day` | object keyed `YYYY-MM-DD` (UTC), each a bucket | per day |
| `by_skill` | object keyed by skill label, `(none)` or `(other)`, each a bucket | per skill label |
| `by_issue` | object keyed `#N`, `(none)` or `(other)`, each a bucket | per issue |
| `attribution` | object `{messages_with_skill, messages_with_issue, messages_total}` | how many messages carry a label |
| `unpriced` | array of model ids | models with no price in the file |
| `alerts` | array of `{kind, model, tokens, action}` | today only `kind: "unpriced-model"` |
| `unverified` | array of strings | the UNVERIFIED items, see `attribution.md` |
| `notes` | array of strings | every string passes redaction |

A bucket is `{input, output, cache_write, cache_read, usd, usd_priced}`. The four token fields are integers.
`usd` is null when any message in the bucket has an unpriced model; `usd_priced` is always the sum over the priced
messages only.

Rules:

- USD is computed with decimal arithmetic from the rate strings, rounded once to six places at output, so that
  each dimension sums to its total exactly.
- `--top` applies to `by_skill` and `by_issue` only. It keeps the N buckets with the largest `usd_priced` (exact
  micro-USD; ties by tokens, then by name). The rest fold into `(other)`; the sums are preserved.
- When per-bucket rounding does not add up to the total, the few micro-USD of difference land on a few buckets, so
  every dimension still sums exactly.
- In `context`, when the last turn is stale, `context_tokens` and `pct` are the last known values and `level` is `unknown`.
- Zero matching sessions: `usd` is null and the note reads "no matching transcripts; spend cannot be measured".
  It is never `$0`.
- The output never contains a cwd, a path, a prompt, a tool input or message text.

## Markdown layout (`--format md`)

The same numbers, in tables. Keep the table headers as below; `<n>` stands for a value the helper printed.

Totals:

| Input | Output | Cache write | Cache read | Estimated USD | Priced USD |
|---|---|---|---|---|---|
| `<n>` | `<n>` | `<n>` | `<n>` | `<n or unknown>` | `<n>` |

Per-dimension tables (`by_model`, `by_day`, `by_skill`, `by_issue`) use the first column for the key and the same
six bucket columns as the totals table.

## Alert block

Shown before any table when `alerts` is non-empty:

> **Alert: unpriced model** `<model>` (`<tokens>` tokens). Dollar totals that include it are unknown, not low.
> Action: `<action from the alert>`.

## Other subcommand outputs

`pricing-check` prints `{valid, as_of, age_days, stale, entries, unpriced, notes}`. `unpriced` is an array of
`{model, tokens}`.

`context` prints `{session, last_turn_at, model, context_tokens, window_tokens, pct, level, issue, note}`. Its
meaning and thresholds are in `cleanup.md`. `session` is the first 8 characters of the session id.

## Exit codes

| Code | Meaning | Used by |
|---|---|---|
| 0 | ok | all subcommands |
| 2 | bad input: flags, ISO dates, or an invalid pricing file | all subcommands |
| 6 | alert: `report --strict` with any alert; `pricing-check` with an unpriced model or a stale file | `report`, `pricing-check` |
| 1, 3, 4, 5, 7 | unused | none |
