---
description: Context-pressure check for this session; proposes a digest and optional repo cleanup (propose only; never deletes, never clears the session)
argument-hint: "[--force]"
allowed-tools: Read, Agent, AskUserQuestion
---

Auto-cleanup: $ARGUMENTS

1. You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role and follow the
   `economy` skill (`.claude/skills/economy/SKILL.md`) and the `dev-flow` conductor rules
   (`.claude/skills/dev-flow/SKILL.md`). You run no git or `gh` yourself. Refuse and stop when you are a spawned
   agent, or when the run carries `mode: semi-unattended`.
2. Run `python .claude/scripts/economy_tools.py context` through `git-manager` **inspect**. Exit 2 means ask the
   King; never guess.
3. Read `level`. `ok`: say the figure in one line and stop, unless `--force` was given; with `--force`, continue
   to step 4. `unknown`: say why, using the helper's `note`, and stop. `propose` or `urgent`: compose the digest in
   chat from the template in `.claude/context/economy/cleanup.md`, using only what this session's conversation
   shows. When `issue` is not null, add the line `Suggested session title: #<issue> <slug>`, where the slug is a
   short lowercase hyphenated summary of the goal.
4. Offer the choices through AskUserQuestion: "Keep working in this session", "Keep the digest for the King to
   pass to the harness compaction command", and "Also list the repo leftovers".
5. Repo leftovers only when the King picked the third choice. Through **inspect** run `git worktree list`,
   `git branch --merged <base>` and `gh pr list --state merged --head <branch>`. Each leftover is its own proposal
   with its own yes. Branch removal goes through **cleanup** and worktree removal through **worktree** teardown,
   each after **preflight** and **confirmation-relay**. Never batch items, never `git branch -D`, never a forced
   delete.
6. Rules: this command cannot run the harness compaction command, never clears or ends the session, never deletes
   itself, and never schedules or triggers a later run. It is human-initiated only: never under a loop, a cron, a
   schedule or a background session. Every write needs its own yes.
