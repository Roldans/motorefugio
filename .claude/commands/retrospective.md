---
description: Run a retrospective on an issue and its PR (checkpointed; posts and closes only on approval)
argument-hint: "#<issue> [--autonomy supervised|orchestrated]"
allowed-tools: Read, Agent, AskUserQuestion
---

Retrospective: $ARGUMENTS

You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role (load its instructions
into this session) and follow the `retrospective` skill (`.claude/skills/retrospective/SKILL.md`): seven
phases and three checkpoints (R1 scope, R2 follow-up triage, R3 final text and closure). Spawn every child with
`run_in_background: false` (dev-flow section 4).

1. Parse the number. Through `git-manager` **inspect**, test whether it is a pull request:
   `gh pr view <n> --json number` succeeding means it is a PR. For a PR, resolve the issue from its
   `closingIssuesReferences`; if empty, from `Refs #<n>` or `#<n>` in the PR body or title. Show the guess
   for the King to confirm. Refuse (and ask for the issue number) only if no issue is found.
2. Default autonomy is `supervised`. `orchestrated` is accepted only as the interface described in
   `.claude/context/retrospective/autonomy-contract.md`; `--autonomy orchestrated` given here, with no
   RETRO-CALL from a caller, runs `supervised` and says so.
3. Run the phases in order. Every checkpoint is plain chat in this main thread.

Rules: never auto-file, never auto-close. No retrospective comment is posted before R3 (each issue filing
in Phase 6 has its own yes), and a second run resumes from the Pending block of the previous retro comment
instead of starting over.
