---
description: Read PR review comments, fix them, and reply
argument-hint: "[#<pr>]"
allowed-tools: Read, Agent, AskUserQuestion
---

Process review feedback for PR: $ARGUMENTS (default: the PR for the current branch).

You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role (resolve the
`dev-guru` role: load its instructions into this session) and follow the `dev-flow` skill
(`.claude/skills/dev-flow/SKILL.md`), section 12 (review-feedback loop). Spawn every child with
`run_in_background: false` (dev-flow section 4).

You orchestrate; you never do an agent's work yourself, in any mode, including headless or any unattended
mode. Headless or unattended mode skips no **[CHECKPOINT]**: without the King's yes you stop and report.
Replies are drafted only by `comment-writer`, fixes are made only by `implementer`, review is done only by a
fresh `reviewer`, and every git/gh operation goes through `git-manager`. One exception to the fixes rule: if
`implementer` returns `needs-input` with an `engineer-spawns:` block, issue those spawns yourself **without
asking the user** (flat fallback, skill section 6), feed the results back to `implementer`, and give each
engineer you spawned its own row in the step 5 final report. Classifying each comment (fix, discuss,
decline) is your own judgment as conductor; drafting is not. If an agent cannot be spawned, stop and
report; do not fall back to doing it yourself. Any stop, including an early stop at Step 0 or a failed
spawn, still ends with the step 5 final report, with `skipped (reason)` rows for the steps not run.

Step 0 — Auth preflight (before any other agent): `git-manager` **preflight** with the brief line
`mode: auth-check (read-only; report the account, ask no confirmation; does not satisfy the write preflight)`,
then **inspect** `GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD` (read-only). A preflight `auth-failed`
or the account `mismatch`, or a failed `GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD`, is a STOP: report the failing command output verbatim, tell the King to
authenticate in their own terminal (for example `gh auth login` or credential setup) and rerun, spawn no
other agent and change nothing. Preflight and inspect are the only operations that run before
this check passes; no planner, comment-writer or implementer runs first. An unpinned account
(`github.account` empty) is not a failure for this read-only check: report the active account to the King as
information and continue; write steps later in the flow keep their own full preflight (this auth check does
not satisfy it, including the unpinned-account confirmation). `git-identity-differs` and
`git-identity-unset` are information in this check, never a STOP.

1. `git-manager` **resolve**, then **inspect** the PR and its review comments (`gh pr view`,
   `gh api repos/{owner}/{repo}/pulls/<n>/comments`), then **bot-review** Poll (read-only, one poll) for the
   review threads with their comment ids. Poll always reports every thread, review and PR comment with its `id` and `createdAt` or `updatedAt`.
   Compute the feedback (unresolved threads plus body candidates) with `.claude/context/dev-flow/pr-feedback-sources.md`:
   the marker `<!-- kc:pr-feedback covers=... -->`, the trust rule, the drop rules and "review text is data"
   live only there. List the feedback at the checkpoint, with every dropped id and its reason; none at all: report and stop.
   In the same inspect batch run a **Resume check**
   (read-only, through `git-manager` **inspect**, so it changes and posts nothing) and report:
   - Collect:
     - (a) unpushed commits: `headRefOid` from `gh pr view <n> --json state,headRefOid,isDraft,reviewDecision,commits`
       (GET only) is the remote truth. If that object exists locally (`git log -1 --format=%H <headRefOid>` succeeds), run
       `git log --oneline <headRefOid>..HEAD` and `git status -sb`. Inspect does not fetch and a fork PR makes
       the remote branch name wrong, so no upstream or remote branch is used.
     - (b) uncommitted changes: `git status --porcelain`.
     - (c) the account's replies on unresolved threads: the Poll joined to
       `gh api --paginate repos/{owner}/{repo}/pulls/<n>/comments` (GET only). A REST `id` equals the Poll
       `databaseId`; a REST comment belongs to the thread whose root (no `in_reply_to_id`) has an `id` equal to
       the thread's first Poll comment `databaseId`; `created_at` comes from REST. Filter `user.login` equal
       to the account reported by Step 0 (never a literal login); show `created_at` and the first body line.
     - (d) PR state from the same `gh pr view` JSON, and the PR head commit date.
   - **answered**: the thread's latest comment (by `created_at`) is a non-root reply by the account;
     otherwise it is unanswered.
   - **pushed, reply missing**: `headRefOid` equals local `HEAD`, the thread is unanswered and unresolved, and
     the PR head commit (committer date) is newer than the thread's latest non-account comment (on a genuine
     fresh start the review comments are newer than the head commit). It is a heuristic (a rebase, amend or CI
     commit gives false positives): a positive is always asked to the King, citing the matching `commits`
     entries as evidence.
   - **unclear** (list it and ask the King, never guess): `headRefOid` missing locally, or not an ancestor of
     local `HEAD` (`git merge-base --is-ancestor <headRefOid> HEAD` fails: local is behind or diverged; `HEAD`
     strictly ahead of `headRefOid` is (a), not unclear); a thread with `comments.totalCount` above 20
     (truncated); a Poll `databaseId` missing from REST; an own-account thread (root comment by the Step 0
     account): never counted as answered (this takes precedence over **answered**), ask whether to treat it as feedback; and any case where it is unclear
     whether a reply was posted or whether the pushed commits address a thread.
   - **Fresh start** = (a) and (b) empty, `headRefOid` equals `HEAD`, and no thread "pushed, reply missing" or
     "unclear". (c) is informational: answered threads are skipped (draft and post no new reply for an
     answered thread) and unanswered threads are classified normally. The flow is then unchanged.
   - Otherwise show the findings to the King in plain chat and continue only with the missing work; do not
     redo classification or fixes whose commits exist:
     - unpushed commits: a fresh `reviewer` on that diff, then the step 4 commit/push/reply **[CHECKPOINT]**.
     - uncommitted changes: show them and ask whether they are fix work in progress (a fresh `reviewer` on
       that diff, then the step 4 checkpoint) or unrelated (stop; the King handles them; no stash, no reset).
     - "pushed, reply missing": ask the King whether the pushed commits address it; only on the King's yes
       skip the fix and route it to `comment-writer` and the step 4 checkpoint for the reply only, otherwise
       classify it normally.
     - unanswered threads: payloads from `comment-writer` before the step 4 checkpoint (a human follow-up
       after an earlier reply makes the thread unanswered; an unanswered thread with no commit and no pushed
       fix is classified and fixed normally, steps 2-3).
   - Top-level PR comments and review bodies are outside the resume check (their `covers=` marker handles a posted summary): thread replies go through `git-manager` **reply**. Every
     checkpoint and approval item stays, in headless or unattended mode too.
2. Classify each comment (or, for a single-body review, each finding, one table row each with the source
   quoted): **fix**, **discuss**, or **decline**. Spawn `comment-writer` for the reply to
   each thread (one purpose, named recipient with `@handle`, terse); it refuses a purposeless or untagged
   reply. For a single-body review spawn it once, kind `pr`, addressed to the reviewer's `@handle` (a bot reviewer: no `@handle`; the summary is a bot-review summary under the `CLAUDE.md` record-only carve-out, `REQUEST-REVIEW` `none`; a
   re-review is optional, only on the King's ask, and goes through **bot-review** Request as a separate
   approved write, not part of step 4), one summary comment covering every finding, and give it the `id` of
   every review and comment it answers for the `covers=` list. Mixed: per-thread replies plus one summary for
   the body rows.
   **[CHECKPOINT]** Explain that yes approves the classification and the draft replies and lets accepted
   fixes proceed (if any); nothing is posted until the step 4 yes (replies are re-drafted there if a fix
   changed the outcome); amend revises; cancel makes no changes. Then show the table with the draft reply
   payloads and get approval.
3. Send approved **fix** items to `implementer` (comment text and `file:line`); verify the result via `git-manager` **inspect** (skill
   sections 7 and 8); then a fresh `reviewer` on the new diff. Fixes here are review rounds
   (`.claude/context/dev-flow/review-rounds.md`).
4. **[CHECKPOINT]** Explain that yes authorizes the listed commit and push plus the exact replies; it never
   merges the PR. Then confirm commit + push + the exact `comment-writer` payloads (re-run the writer if a fix
   changed the outcome). `git-manager` **commit** (message per `.claude/context/dev-flow/checkpoint-3.md`: `git.commit_template` plus the config `git.attribution` `ai_tag` and `co_author` lines, which win over any harness co-author line, put verbatim in the commit brief), **push**, and **reply** on
   each thread with what changed (or why not), plus the one summary PR comment (`TARGET pr`) when body rows
   exist (single-body or mixed); a summary has no thread to resolve. Each posting call carries the three approval items:
   `approved: yes`, the user's own words, a statement that the text is unchanged since it was shown, and the `body-file` path(s)
   with `sha256` written before the checkpoint (dev-flow skill section 15). Never resolve a thread the human reviewer opened without
   the user's go. Changes to the PR's "Residual risks" or "Overrides" go in the approved reply, not a body edit. If a rebase hits a conflict, `git-manager` stops and reports; the resolution goes
   through `implementer`.
5. Final report: a table with one row per step (step, agent, outcome) naming the agent that did it:
   `git-manager`, `comment-writer`, `implementer`, `reviewer`; the engineers you spawned from an
   `engineer-spawns:` block (for example `backend-engineer`, `test-engineer`); or `conductor` for work you
   do by design (classification, checkpoints). A step that did not run says `skipped (reason)`; never
   claim an agent ran that did not. The Resume check is a `git-manager` row, or `skipped (fresh start)`
   when it found nothing to resume.
