# reply

Post a PR comment or a review-thread reply with the exact supplied text, and request reviewers when the
payload asks. Contract used by `/pr-feedback`; fields match the `comment-writer` payload.

## Inputs
Target repo, `TARGET` (`pr` = PR-level comment; `thread` = review-thread reply), `PR` number, `COMMENT-ID` (the thread comment's `databaseId`, for a thread reply; `n/a` for a PR-level comment),
`REQUEST-REVIEW` (handles or `none`), and the approved body.

## Steps
1. **confirmation-relay** (text approved), then **preflight** (a `mode: auth-check` run does not count).
2. `TARGET pr`: PR-level comment: `gh pr comment <PR> --body-file <f>` (or the supplied `body-file`; verify per **confirmation-relay**).
3. `TARGET thread`: thread reply: `gh api repos/{owner}/{repo}/pulls/<PR>/comments/<COMMENT-ID>/replies -F body=@<f>` (or the supplied `body-file`; verify per **confirmation-relay**)
   (ids from the **bot-review** Poll or `gh api repos/{owner}/{repo}/pulls/<PR>/comments`).
4. Request reviewer, only when `REQUEST-REVIEW` is not `none`: `gh pr edit <PR> --add-reviewer <handle>[,<handle>]`
   (users only; a bot goes through **bot-review** Request). Do it after the comment.
5. Report each comment URL and the requested reviewers; one reply per thread, plus one PR-level comment when body rows exist (single-body or mixed).

## Output
Comment or reply URLs, in the order posted, and the reviewers requested.

## Failure handling
Comment id not found or PR closed: report verbatim and post nothing; never turn a `TARGET thread` reply into a `TARGET pr` comment without asking.
Reviewer request refused (not a collaborator, author of the PR): report verbatim.

## Never
- Never resolve a thread here (only **bot-review** `resolve-thread`, after user approval).
- Never edit or shorten the text, mention people not named in it, or reply to threads not listed.
- Never post without the relay's approval; never request reviewers not named in `REQUEST-REVIEW`.
