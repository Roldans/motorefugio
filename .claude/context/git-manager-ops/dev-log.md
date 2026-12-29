# dev-log

Milestone comment on the issue, so its thread records progress. A record-only system comment (CLAUDE.md):
the conductor (or `comment-writer`) composes the text; you post it verbatim and never compose it.

## Milestones
plan approved, branch created, implementation done, review done, PR opened, PR merged. One comment each.

## Inputs
Issue number, milestone name, and the exact text. Suggested shape for the conductor: header
`Dev log: <milestone>`, then up to 4 lines (branch, sha, PR URL, one-line status), only facts from this
session's evidence. The Captain's plan-issue milestone comments use the `milestone` marker
(`<!-- kingdom-captain v1 kind=milestone run=<id> at=<ISO Z> -->`) and the line grammar
(`Dev log: ...`, then up to four of `Branch`, `Base`, `Sha`, `PR`, `Status` lines), rendered by
`python .claude/scripts/queue_tools.py render --class milestone`.

## Steps
1. **preflight**, then **confirmation-relay** on the exact text.
2. `gh issue comment <n> --body-file <f>` (or the supplied `body-file`; verify per **confirmation-relay**).
3. Report the comment URL.

## Output
Comment URL.

## Failure handling
Issue closed or not found: report; do not reopen it or post elsewhere.

## Never
- Never compose or edit the text; never include secrets, tokens, customer data or long logs (link instead).
- Never edit or delete earlier dev-log comments.
- Never post a milestone that has not happened in this session's evidence.
