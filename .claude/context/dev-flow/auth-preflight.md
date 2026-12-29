# auth preflight (Step 0)

Shared rules for the Step 0 of `/pr-feedback`, `/review`, `/plan`, `/task` and `/legion`: no planning,
review or implementing agent runs until the read-only preflight (`gh auth status` and the pinned account) and
`git ls-remote` have passed; the ls-remote alone only proves the remote is reachable, since a public repo needs
no credentials. The rules follow `.claude/commands/pr-feedback.md` Step 0 and dev-flow section 12 step 0; the
command files carry a condensed form, and for `/pr-feedback` its own text governs.

## The two calls
1. `git-manager` **preflight** with the brief line
   `mode: auth-check (read-only; report the account, ask no confirmation; does not satisfy the write preflight)`.
2. `git-manager` **inspect** `GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD` (read-only; writes nothing).

Preflight and inspect are the only operations that run before this check passes; no planner, reviewer,
implementer, comment-writer or other agent runs first, and in `/legion` it runs after the refusal screen
(which uses no agent or tool) and before `parse-args`.

## STOP
A preflight `auth-failed`, the account `mismatch`, or a failed `GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD`
is a STOP: report the failing command output verbatim, tell the King to authenticate in their own terminal (for
example `gh auth login` or credential setup) and rerun, spawn no other agent and change nothing. The STOP ends
with a minimal STOP report: (a) the failing command output verbatim; (b) every later step of the command listed as
`skipped (auth preflight failed)`; (c) the next action for the King: authenticate in their own terminal, then
rerun. `/pr-feedback` keeps its own step 5 final report.

## Information only
- An unpinned account (`github.account` empty) is not a failure for this read-only check: report the active
  account to the King as information and continue.
- `git-identity-differs` and `git-identity-unset` are reported, never a STOP, in this check.
- This auth check does not satisfy the write preflight: write steps later in the flow keep their own full
  preflight, including the unpinned-account confirmation.

## No-remote rule
No remote is detected from the ls-remote failure itself (no `origin`: `'origin' does not appear to be a git
repository` or `No such remote 'origin'`); no extra operation is needed.
- `/review`, `/plan`, `/legion` and the full-flow `/task` need GitHub: a missing `origin` is a STOP.
- Incremental `/task` (no issue number) still runs the preflight: `auth-failed` or `mismatch` is a STOP. If the
  ls-remote fails only because there is no `origin`, that is not a STOP: report
  `ls-remote skipped (no origin remote)` and continue local-only as in dev-flow section 11 (commit, then stop).
- Behaviour change (intended): `/review` and `/plan` used to work in a local-only or offline repo and now
  STOP when `origin` is missing or unreachable.
- `/pr-feedback` keeps its own Step 0 (in its command file and dev-flow section 12) and is outside this
  no-remote rule: it needs a PR, so a missing `origin` is a STOP there.
