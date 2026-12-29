# post-merge-closure

Close an issue explicitly, with a merge note, when its PR merged into a non-default branch (GitHub only
auto-closes from the default branch). A record-only system comment (CLAUDE.md).

For a Conclave parent issue (no PR of its own) the conductor passes the parent issue and the list of child
PRs: run step 1 for each child PR and proceed only if every one is `MERGED`; the merge note lists them.

For an issue referenced by several merged PRs the conductor passes every merged PR that references it: run
steps 1-2 for each PR (check each `baseRefName` against the default branch) and post ONE closing note
listing them all.

## Steps
1. `gh pr view <p> --json state,baseRefName,mergedAt,mergeCommit,url,closingIssuesReferences`.
   Proceed only if `state` is `MERGED`. Not merged: STOP and report.
2. Default branch from **resolve**. If `baseRefName` equals it, the issue should have auto-closed: check
   `gh issue view <n> --json state`; report, and close only if the conductor still asks.
3. `gh issue view <n> --json state,title`. Already closed: report and stop.
4. Report the facts (PR URL, target branch, merge commit sha, merge date) to the conductor. The conductor
   composes the note ("closed manually because the PR did not target the default branch") and gets it
   approved (**confirmation-relay**); you post it verbatim and never write it.
5. **preflight**, then post the note first: `gh issue comment <n> --body-file <f>`
   (or the supplied `body-file`; verify per **confirmation-relay**); then
   `gh issue close <n> --reason completed` (no `--comment`).
6. `gh issue view <n> --json state,closedAt` and report.

## Output
Issue URL, closed state, note URL.

## Failure handling
Cannot read the PR or no merge commit: report verbatim, close nothing. Note posted but close failed:
report both; do not post the note twice.

## Never
- Never close an issue whose PR is open, closed-unmerged or unknown.
- Never close without the merge note, or several issues in one invocation unless each was named.
- Never reopen issues or delete comments.
