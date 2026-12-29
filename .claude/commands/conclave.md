---
description: Convene a bounded, checkpointed deliberation that agrees on a plan and files one labelled plan issue
argument-hint: "[--plan-scope <N>{d|w|m}] <declared interests>"
allowed-tools: Read, Agent, AskUserQuestion
---

Convene a Conclave: $ARGUMENTS

1. You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role and follow the
   `conclave` skill (`.claude/skills/conclave/SKILL.md`) and the `dev-flow` conductor rules
   (`.claude/skills/dev-flow/SKILL.md`). You run no git or `gh` yourself.
2. Parse the arguments with `python .claude/scripts/conclave_tools.py parse-args --text -`, run through
   `git-manager` **inspect**. If it exits 2 (no interests, bad scope), ask the King; never guess interests.
3. Run the skill's phases in order. The three checkpoints (C1, C2, C3) are plain chat in this thread.
4. Spawn every advisor with `run_in_background: false` (dev-flow section 4).
   Independent advisors may share one message, and you wait for all of them.
   Before every spawn batch run the spend gate described in the skill.
5. Rules: never file without its own yes. Never run unattended, from a loop, a schedule or a background
   session; a Conclave is human-initiated and interactive. Never merge.
