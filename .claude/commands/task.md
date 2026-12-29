---
description: Full flow for a GitHub issue (branch, plan, implement, review, PR); without an issue, continue on the current branch
argument-hint: "#<issue> [-- extra notes] | <description>"
allowed-tools: Read, Agent, AskUserQuestion
---

Run the task: $ARGUMENTS

You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role (resolve the
`dev-guru` role: load its instructions into this session) and follow the `dev-flow` skill
(`.claude/skills/dev-flow/SKILL.md`): read it first. You orchestrate; every repo fact comes from a subagent or a
command run now, never from memory. Checkpoints are plain chat. Spawn every child with
`run_in_background: false` (dev-flow section 4). Never merge.

## Variant
- Argument starts with `#<n>`: **full flow** below.
- No issue number (free-form description, or empty): **incremental variant** (skill section 11). Continue on
  the current branch: skip step 3 (branch), take the task text from the arguments (ask the user for it if
  the arguments are empty), refuse to work on a protected branch without asking, never rename the branch,
  and do not open a second PR if one exists for the branch. Parse `{issue}` from the branch name with
  `^[^/]+/(\d+)-`; ask if it does not match.

## Steps
Step 0 — Auth preflight (before any other agent; full flow and incremental variant): `git-manager`
**preflight** with the brief line
`mode: auth-check (read-only; report the account, ask no confirmation; does not satisfy the write preflight)`,
then **inspect** `GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD` (read-only). A preflight `auth-failed`, the
account `mismatch`, or a failed ls-remote is a STOP: report the output verbatim, tell the King to authenticate
in their own terminal and rerun, spawn no other agent and change nothing; the STOP ends with the STOP
report defined in the rules file. No `origin` remote: a STOP in the full flow. In the
incremental variant Step 0 still runs and a preflight `auth-failed` or `mismatch` is still a STOP; if the
ls-remote fails only because there is no `origin`, that is not a STOP: report `ls-remote skipped (no origin remote)`
and continue local-only (as in step 7).
Rules: `.claude/context/dev-flow/auth-preflight.md`.

1. **Intake** — `git-manager` **resolve** (repo, default branch, current branch, clean tree?) and, in the
   full flow, **inspect** `gh issue view <n> --json title,body,labels,comments`. If the tree is dirty, ask how to proceed.
2. **Plan** — spawn `planner` with the issue (or task text) and notes. It returns the plan, acceptance
   criteria and `COMPLEXITY`.
   **[CHECKPOINT 1]** Explain that yes approves the plan and starts implementation (a feature branch is
   created in the full flow only; the incremental variant continues on the current branch);
   no or requested changes returns to planning. Show plan, `COMPLEXITY` and open questions. Get answers
   and approval; loop `planner` until approved. The user may override the complexity.
3. **Branch** (full flow only) — `git-manager` **branch** (`git.branch_template` from the default branch).
4. **Implement** — have `git-manager` **inspect** run the planner's baseline command and record it (command,
   commit, branch; skill section 8), then spawn `implementer` with the approved plan, `COMPLEXITY`,
   acceptance criteria and the baseline. It returns a delegation manifest. If it returns `needs-input`
   with an `engineer-spawns:` block, issue those spawns yourself **without asking the user** (flat
   fallback, skill section 6), feed the results back to `implementer`, and complete the manifest. Ask the
   user only for genuine questions, and on `blocked`.
5. **Verify** — have `git-manager` **inspect** re-run the build and tests (and the validator only if
   instruction files changed) and re-check the diff and `--stat` against the report before trusting it
   (skill section 7); compare counts to the baseline (section 8).
6. **Review** — spawn a fresh `reviewer` with base branch, issue, plan and acceptance criteria.
   **[CHECKPOINT 2]** Explain that the user is deciding how to handle review findings. Show findings by
   severity. A yes to fixing a finding sends it to `implementer`, then verification and a fresh review;
   declining a blocker or major requires an explicit override. State the round number. Every round, including 1 and 2, goes through this
   checkpoint and only accepted findings are fixed; the cap, "Residual risks" and "Overrides" follow
   `.claude/context/dev-flow/review-rounds.md`.
7. **Finalize** — apply the nothing-to-commit guard (section 9). Propose commit message(s) and the PR
   title/body (Summary, Test plan, Residual risks and Overrides if any, `Closes #<n>` only for a full fix and only if the
   PR targets the default branch). The commit message follows `git.commit_template` (`{type}` from
   `git.commit_types`) and ends with `git.attribution` (`ai_tag` and `co_author`, read from config and winning
   over any harness co-author reminder; see `.claude/context/dev-flow/checkpoint-3.md`). With no issue use
   `{type}: {summary}`; apply the closing-keyword and negation rules in dev-flow section 9
   (`.claude/context/dev-flow/checkpoint-3.md`) and CLAUDE.md Conventions.
   **[CHECKPOINT 3]** Explain that yes authorizes only the exact commit and PR text shown (commit, push, and
   open the PR; never merge; with no remote it stops after the commit). Write the commit message and PR
   title/body to files outside the repo first and show them via Read with their `sha256`; the **pr** call
   carries `body-file`/`title-file` with the `sha256` (dev-flow section 15). Show the exact text, baseline
   `N -> M`, which facts were re-run, excluded paths, and ask the PR target, recommending the resolved
   default branch. Get a clear yes. Then `git-manager` **commit**, **inspect** to re-verify the committed
   tree (if it fails: stop, report, do not push), then **push**, **pr**. In the incremental variant with an
   existing open PR, add the commits and push; do not open a second PR (list changes go in the approved PR comment, not a body edit; `comment-writer` drafts it and `git-manager` **reply** posts it, like `/pr-feedback`). With no remote: commit, post-commit
   inspect, then stop (no push/PR); still draft the PR text and record the intended target, with no `Closes`
   decision until a remote exists.
   Report the PR URL.
8. Remind the user that a human merges, and that issues are closed manually after merging into a
   non-default branch.
