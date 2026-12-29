---
description: Drive the open-issue queue serially to PRs (checkpointed; never merges; refuses loops)
argument-hint: "[--plan <issue>] [--semi-unattended] [--max-issues <n>] [--cap-usd <x>] [--dry-run] [--resume <run-id>]"
allowed-tools: Read, Agent, AskUserQuestion
---

Drive the queue: $ARGUMENTS

1. You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role and follow the
   `captain` skill (`.claude/skills/captain/SKILL.md`) and the `dev-flow` conductor rules
   (`.claude/skills/dev-flow/SKILL.md`). You run no git or `gh` yourself.
2. Parse the arguments with `python .claude/scripts/queue_tools.py parse-args --text -`, run through
   `git-manager` **inspect**. Exit 7 means refuse and stop. Exit 2 means ask the King; never guess.
3. Run the skill's phases in order. Q1, Q2 and Q3 are plain chat in this thread.
4. `--dry-run` enumerates, prints the queue and the gate result, and stops: no claim, no write.
5. Rules: human-initiated only. Never run under a loop, a cron, a schedule or a background session. Never
   merge. Every external write needs its own yes, or falls under a standing-consent class the King approved
   at Q1.
