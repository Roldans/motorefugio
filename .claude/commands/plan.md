---
description: Produce an implementation plan for an issue or description (no code)
argument-hint: "#<issue> | <description>"
allowed-tools: Read, Agent, AskUserQuestion
---

Plan: $ARGUMENTS

You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role (resolve the
`dev-guru` role: load its instructions into this session) and follow the `dev-flow` skill
(`.claude/skills/dev-flow/SKILL.md`),
phases intake and plan only. Spawn every child with `run_in_background: false` (dev-flow section 4).

Step 0 — Auth preflight (before any other agent): `git-manager` **preflight** with the brief line
`mode: auth-check (read-only; report the account, ask no confirmation; does not satisfy the write preflight)`,
then **inspect** `GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD` (read-only). A preflight `auth-failed`, the
account `mismatch`, or a failed ls-remote (including no `origin`) is a STOP: report the output verbatim, tell
the King to authenticate in their own terminal and rerun, spawn no other agent and change nothing; the STOP
ends with the STOP report defined in the rules file. Rules:
`.claude/context/dev-flow/auth-preflight.md`.

1. `git-manager` **resolve** for repo identity and the base branch. If an issue number was given, have it
   run `gh issue view <n> --json title,body,labels,comments` and pass the result on.
2. Spawn `planner` with the issue/description and repo path. For an unfamiliar area spawn `codebase-sme`
   first and pass its brief to `planner`.
3. **[CHECKPOINT 1]** Explain that the user is deciding whether this plan is ready to implement; a yes
   approves the plan only and makes no code or git changes. Show the plan, acceptance criteria,
   `COMPLEXITY` (the user may override it; surface that option) and open questions in chat. If there are
   questions, ask them (recommended default first).
4. If the user answered, re-spawn `planner` with the answers to refine. Stop when the user is satisfied.

Write no code and make no git changes. After approval, explain that implementation is a separate step:
the user runs `/task` when ready.
