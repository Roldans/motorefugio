---
description: Fan out several issues in parallel waves, one worktree per child, each to a PR (checkpointed; never merges; refuses loops)
argument-hint: "[<issue#> ...] [--max-issues <n>] [--wave-size <n>] [--cap-usd <x>] [--child-cap-usd <x>] [--wave-cap-usd <x>] [--chain] [--dry-run] [--resume <run-id>]"
allowed-tools: Read, Agent, AskUserQuestion
---

Fan out: $ARGUMENTS

1. You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role and follow the
   `legion` skill (`.claude/skills/legion/SKILL.md`) and the `dev-flow` conductor rules
   (`.claude/skills/dev-flow/SKILL.md`). You run no git or `gh` yourself.

Refusal screen (before Step 0; you read `$ARGUMENTS` yourself, with no agent and no tool): if the arguments
carry a loop, cron, schedule, background, unattended or daemon form, `--semi-unattended`, or the harness loop
command (/loop), or the run carries `mode: semi-unattended`, refuse and stop: spawn nothing and run no
Step 0. `parse-args` exit 7 stays the authoritative check after Step 0.

Step 0 — Auth preflight (before `parse-args` and any other agent; also under `--dry-run`): `git-manager`
**preflight** with the brief line
`mode: auth-check (read-only; report the account, ask no confirmation; does not satisfy the write preflight)`,
then **inspect** `GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD` (read-only). A preflight `auth-failed`, the
account `mismatch`, or a failed ls-remote (including no `origin`) is a STOP: report the output verbatim, tell
the King to authenticate in their own terminal and rerun, spawn no other agent and change nothing; the STOP
ends with the STOP report defined in the rules file. Rules: `.claude/context/dev-flow/auth-preflight.md`.

2. Parse the arguments with `python .claude/scripts/legion_plan.py parse-args --text -`, run through
   `git-manager` **inspect**. Exit 7 means refuse and stop. Exit 2 means ask the King; never guess.
3. Run the skill's phases in order. The selection checkpoint and every per-child checkpoint are plain chat in
   this thread.
4. `--dry-run` selects, plans and prints the wave table, then stops: no claim, no write, no state, no child
   spawn (the Step 0 `git-manager` calls still run).
5. Rules: human-initiated only. Never run under a loop, a cron, a schedule or a background session, and never
   with `--semi-unattended`. Never merge. Never raise a cap. Every external write needs its own yes.
