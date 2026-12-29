---
name: economy
description: >-
  Operating contract for estimated spend and context pressure: the economy report over local session
  transcripts, the pricing check, and the context-pressure reading behind /auto-cleanup. Use when running
  /economy-report or /auto-cleanup.
---

# Economy

Every figure here is an estimate computed from local session transcripts. It is not an invoice and not a bill
from any provider. Each dollar figure is labelled "estimated USD, from local transcripts, not an invoice". The
repo's own `CLAUDE.md` overrides anything here.

The main thread is the conductor. It adopts `.claude/agents/dev-guru.md` as its role under the `dev-flow`
conductor rules (`.claude/skills/dev-flow/SKILL.md`), and it runs no git or `gh` itself. It does no arithmetic on
any figure: the helper computes every number, and the conductor only renders them.

## Helper

`python .claude/scripts/economy_tools.py <sub> ...`, run through `git-manager` **inspect**. Its subcommands are
`report`, `pricing-check` and `context`. All three are read-only and write nothing. Global option before the
subcommand: `--config-root DIR`. The exit codes are 0 ok, 2 bad input, 6 alert; the output shapes and flags are
in `.claude/context/economy/report-format.md`.

Read values with `python .claude/scripts/config_resolver.py --get <key>`; never hardcode them. Keys used:
`economy.default_days`, `economy.pricing_stale_days`, `hygiene.window_tokens`, `hygiene.propose_pct`,
`hygiene.urgent_pct`, `budget.rates_usd_per_mtok`, `git.branch_template`, `git.protected_branches`,
`retro.transcripts_root`.

## Context files

- `.claude/context/economy/report-format.md`: the report JSON (`economy-report/v1`), table layouts, the alert
  block, the `--top` folding rule, the other subcommand outputs, the exit codes.
- `.claude/context/economy/pricing.md`: the pricing file, its schema, the precedence, the update procedure and
  the unpriced-model alert.
- `.claude/context/economy/attribution.md`: how skill and issue labels are derived, the "(none)" rule, and the
  UNVERIFIED list.
- `.claude/context/economy/cleanup.md`: the context-pressure thresholds, the digest template, the proposal rules
  for cleanup.

## Cast

| Role | Who | Job |
|---|---|---|
| Conductor | main thread, `dev-guru` role | runs the helper through **inspect**, renders the output, asks the King |
| Quartermaster | `git-manager` | **inspect** for every helper call; **cleanup** or **worktree** only for an item the King approved one by one |

## Ground rules (both commands)

- Human-initiated only. Never run under a loop, a cron, a schedule or a background session, and never in a run
  that carries `mode: semi-unattended`.
- Writes nothing. Any write (an issue that adds a price, a branch or worktree removal) is a separate proposal
  with its own yes.
- Never merges, deploys, raises a cap or changes a config value.
- Never prints or asks for a transcript excerpt, a prompt, a tool input or message text. The helper emits none of
  them; the conductor does not request them.
- A null figure means unknown, never zero. Render it as unknown and show the helper's note.

## Report

Used by `/economy-report`, steps 2 to 4.

1. Build the flags from the King's words: `--days <n>` or `--since <iso>` (never both), and `--until`, `--issue`,
   `--all-repos` when given. With no window flag the helper uses `economy.default_days`.
2. Run `python .claude/scripts/economy_tools.py report <flags> --format json` through **inspect**. Exit 0: parse the
   JSON. Exit 2: bad input; ask the King and never guess a window.
3. If `alerts` is non-empty, show the alert block (`report-format.md`) before any table.
4. Render `totals`, `by_model`, `by_day`, `by_skill`, `by_issue`, `attribution`, `coverage`, `sessions` and
   `messages` exactly as printed. Where `usd` is null, show `usd_priced` next to it and mark the unknown part.
   Show the `(none)` and `(other)` buckets as they come: they are not errors.
5. Show the helper's `notes` strings. They are already redacted; show them unchanged.

## Pricing

Used by `/economy-report`, step 3, and by the pricing check on request.

1. Run `python .claude/scripts/economy_tools.py pricing-check <scope flags>` through **inspect**, with the same
   scope flags as the report, and `--max-age-days <n>` only when the King set one.
2. Exit 0: every model in the window is priced and the file is fresh. Exit 6: `unpriced` is non-empty, or the
   file is `stale`. Exit 2: the pricing file is invalid; ask the King.
3. An unpriced model keeps its tokens. Its `usd` is null, and every total that contains it is null, read as
   "unknown, not low". Never invent a price for it, and never fill it from memory.

## Context pressure

Used by `/auto-cleanup`, steps 2 and 3.

1. Run `python .claude/scripts/economy_tools.py context` through **inspect**. Exit 2: ask the King.
2. Read `level`: `ok`, `propose`, `urgent` or `unknown`. The thresholds are in `cleanup.md`. The conductor never
   recomputes `pct` or `context_tokens`.
3. `ok`: one line with the figure, then stop, unless the King passed `--force`. `unknown`: say why, using the
   helper's `note`, and stop. `propose` or `urgent`: compose the digest from the template in `cleanup.md`.
4. Show the helper's `note` with the figure. The reading is an estimate, and when parallel sessions run in the
   same repo the "newest transcript" can be the wrong session. Say so.
5. The conductor never runs the harness compaction command itself and never clears or ends the session.

## Never

- No arithmetic, rounding or re-totalling in the conductor.
- No price from memory and no invented price.
- No write, no delete, no commit and no merge from this skill.
- No dollar figure without the label "estimated USD, from local transcripts, not an invoice".
- No loop, cron or background run, and no run inside a spawned agent.
