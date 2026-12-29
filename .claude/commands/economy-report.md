---
description: Estimated spend from local session transcripts, by model, day, skill and issue (read-only; writes nothing)
argument-hint: "[--days <n> | --since <iso>] [--until <iso>] [--issue <n>] [--all-repos]"
allowed-tools: Read, Agent, AskUserQuestion
---

Economy report: $ARGUMENTS

1. You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role and follow the
   `economy` skill (`.claude/skills/economy/SKILL.md`) and the `dev-flow` conductor rules
   (`.claude/skills/dev-flow/SKILL.md`). You run no git or `gh` yourself.
2. Run `python .claude/scripts/economy_tools.py report --days <n> --format json` through `git-manager` **inspect**.
   Use `--since <iso>` in place of `--days <n>` when the King gave a start date, never both. Add `--until`,
   `--issue` and `--all-repos` when the King gave them. Exit 2 means ask the King; never guess a window.
3. If `alerts` is non-empty, show the alert block first. Then offer the choices through AskUserQuestion:
   "Open an issue to add the missing price" (filed through `/issue`, with its own yes) and "Run the pricing
   check" (`economy_tools.py pricing-check`, read-only).
4. Render the tables from the JSON exactly as the helper printed them, with no arithmetic. Label every dollar
   figure "estimated USD, from local transcripts, not an invoice". Where a figure is null, show it as unknown and
   show `usd_priced` beside it. Then offer through AskUserQuestion: "Drill into one issue" (re-run with
   `--issue <n>`) or "Finish here".
5. Rules: this command writes nothing. It is human-initiated only: never under a loop, a cron, a schedule or a
   background session, and never in a run with `mode: semi-unattended`. Never merge. A null figure means unknown,
   never zero.
