# attachments-index

Keep one index comment on an issue listing its artifacts (plans, briefs, reports, logs, PRs). A record-only
system comment (CLAUDE.md): the conductor composes the full body; you post it verbatim.

## Marker
First line of the index comment: `<!-- kingdom:attachments-index -->`. Exactly one per issue, authored by
the active account.

## Steps
1. **preflight** (gives the active account), then find it:
   `gh api repos/{owner}/{repo}/issues/<n>/comments --paginate --jq '.[] | select(.body | contains("<!-- kingdom:attachments-index -->")) | {id, url: .html_url, author: .user.login, body}'`.
   Keep only comments whose `author` equals the active account; report any marker comment by someone else
   and never edit it.
2. Report the current body (or "none") to the conductor. The conductor composes the full new body
   (earlier entries kept, new `name | link or repo path | date | one-line note` rows appended) and gets
   it approved (**confirmation-relay**).
3. None found: `gh issue comment <n> --body-file <f>` (or the supplied `body-file`; verify per **confirmation-relay**).
   Found: `gh api -X PATCH repos/{owner}/{repo}/issues/comments/<id> -F body=@<f>` (or the supplied `body-file`; verify per **confirmation-relay**).
4. Read the comment back: `gh api repos/<slug>/issues/comments/<id> -q .body` (id = the one found, or the
   `#issuecomment-<id>` printed on create) and compare it per **confirmation-relay** step 3. Report
   `match`, `differs` or `unverified` with the URL and entry count.

## Output
Index comment URL, entries listed.

## Failure handling
Two of our index comments found: report both, edit neither, ask the conductor which to keep.

## Never
- Never upload or paste file contents; index links and repo paths only (GitHub has no attachment API here).
- Never include secrets, tokens, customer data or local absolute paths.
- Never delete an index comment or drop earlier entries without being told.
- Never edit a comment authored by another account.
