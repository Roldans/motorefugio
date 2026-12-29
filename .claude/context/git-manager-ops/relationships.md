# relationships

Link a PR and its issue, set parent/child (sub-issues), and record "blocked by".

## PR <-> issue
- At PR creation: the body carries a closing reference (target is default) or `Refs #<n>` (see **pr**).
- Existing PR: `gh pr view <p> --json body`, then `gh pr edit <p> --body-file <f>` (or the supplied `body-file`; verify per **confirmation-relay**) with the full approved
  new body, composed by the conductor (**confirmation-relay**). Verify with
  `gh pr view <p> --json closingIssuesReferences`.

## Sub-issues (parent/child)
1. **preflight**. Ids: `gh api repos/{owner}/{repo}/issues/<child> --jq .id` (the REST id, not the number).
2. Add: `gh api -X POST repos/{owner}/{repo}/issues/<parent>/sub_issues -F sub_issue_id=<id>`.
3. List: `gh api repos/{owner}/{repo}/issues/<parent>/sub_issues` (GET).

## Blocked by
1. Ids as above. Add: `gh api -X POST repos/{owner}/{repo}/issues/<n>/dependencies/blocked_by -F issue_id=<id>`.
2. List: GET the same path.
3. A 404 or "not found" on first use means the endpoint is unavailable in this repo: report it, then fall
   back to a comment line `Blocked by #<m>`, a record-only system comment (CLAUDE.md) composed by the
   conductor and posted through **confirmation-relay**.

## Output
The relation created (parent -> child, or issue -> blocker) and the list call's confirming output.

## Failure handling
Verify an endpoint against its real response; never assume it exists. Report API errors verbatim.

## Never
- Never remove a relation: `gh api -X DELETE` is blocked by the Gatekeeper; report the exact call and let
  the user run it.
- Never relate issues across repos unless named; never edit issue bodies to fake a relation.
- Never compose the fallback comment text yourself.
