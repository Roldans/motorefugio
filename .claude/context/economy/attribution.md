# Attribution

How each counted message gets a skill label and an issue label. These are heuristics. Attribution figures are
estimates, and the labels are not an audit trail.

## Counted records

1. Files: transcript files matched by the same glob as `spend`: `*.jsonl`, `*/*.jsonl` and `*/*/subagents/*.jsonl`,
   under the transcripts root.
2. A file counts as a session only when some record's cwd is under a repo path (or with `--all-repos`). Files whose
   modification time is before `--since` are skipped.
3. A counted record has `type` equal to `assistant`, a `message.usage` object, a `message.model` string that does
   not start with `<`, and a `timestamp` that parses and lies in `[since, until)`.
4. Day is the UTC date of the counted record.
5. De-duplication by `message.id`. A record with no id is its own message, keyed by file and line. Duplicate ids
   take the per-field maximum across all copies, including copies in other files. A duplicated copy in another
   file therefore does not add tokens twice.
6. Attribution (model, day, skill, issue) comes from the earliest-timestamp record of that id. A tie goes to the
   lexicographically smaller file path.

## Skill label

The helper reads message content for three signals only, and only a sanitised label leaves it.

| Signal | Where it is read | Label |
|---|---|---|
| a user message containing `<command-name>NAME</command-name>` | the user message | `NAME` |
| an assistant `tool_use` named `Skill` | its `input.skill` | that value |
| an assistant `tool_use` named `Read` whose `input.file_path` matches `(^\|[\\/])\.claude[\\/]skills[\\/]([A-Za-z0-9._-]+)[\\/]SKILL\.md$` | the directory name of the skill | the directory name |

Rules:

- A signal applies to the messages after it, in file order, until the next signal. Before any signal a message is
  `(none)`. The most recent signal wins.
- A label must match `^[A-Za-z0-9._:-]{1,64}$`. Any other label is `(other)`.
- Harness built-in command names never start a label. The list is the helper's `HARNESS_COMMANDS` constant and is
  not copied here.
- A `Read` whose path does not match the pattern never starts a label.

## Issue label

Read from the `gitBranch` of each record. The regex is built from `git.branch_template` (default
`{type}/{issue}-{slug}`): the template is escaped, then `{type}` becomes `[A-Za-z0-9_.-]+`, `{issue}` becomes
`(?P<issue>[1-9]\d*)` and `{slug}` becomes `.+`, anchored at both ends.

- A branch listed in `git.protected_branches` is `(none)`.
- A branch that matches the template gives `#N`, where N is the issue number. For example `feat/12-demo` gives `#12`.
- Any other branch is not attributed: `(none)`.

## Subagent inheritance

Subagent files carry no signals. Each subagent file inherits the parent's skill label and issue label as they stand
at the subagent file's first-record timestamp. The parent is the session file next to the session directory that
contains `subagents/`: for `<proj>/<sessionId>/subagents/<file>.jsonl` the parent is `<proj>/<sessionId>.jsonl`.
When the parent file is missing, both labels are `(none)`.

## Meaning of (none)

`(none)` means not attributed. It never means "no spend". The `attribution` object reports how many messages
carry a skill label and how many carry an issue label, so the gap is visible.

## Privacy

Message content is read only for the three signals above. Labels are sanitised before they leave the helper. The
helper is read-only and has no write path.

## UNVERIFIED

Items the helper marks as unverified. They appear in the report's `unverified` array.

- The shapes of the Skill `tool_use`, the `<command-name>` text and `gitBranch`: fixtures only, until probe E-a in
  `docs/P7-dry-run.md` is run.
- Subagent records' `gitBranch` and the location and fields of subagent transcript files: the same probe.
- Surcharges are not priced: the one-hour cache-write tier, long-context, fast-mode, batch and server-tool
  surcharges. All `cache_creation` tokens use the single `cache_write` rate.
- Transcript retention: `coverage.oldest_record_at` is printed, and days older than it are unmeasured, not zero.
  This is a dated observation; re-probe it with E-e in `docs/P7-dry-run.md`.
- The context window size, `hygiene.window_tokens` (default 200000), is an assumption.
- Skill attribution is a heuristic.
