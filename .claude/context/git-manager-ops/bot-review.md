# bot-review

Request an automated review, poll for it, reply to each thread, resolve threads only with user approval.
Actions: Request, Poll, Reply, `resolve-thread` (an action of this op, not the **resolve** op).

## Request
**preflight**, then ask for the review.
- Human reviewer login: `gh pr edit <p> --add-reviewer <login>`.
- Bot reviewer: UNVERIFIED that `gh pr edit --add-reviewer <bot>` works for bots; prefer GraphQL with the
  bot's node id: `PR=$(gh pr view <p> --json id --jq .id)` then
  `gh api graphql -f query='mutation($pr:ID!,$bot:ID!){requestReviews(input:{pullRequestId:$pr,botIds:[$bot],union:true}){pullRequest{number}}}' -f pr="$PR" -f bot=<botNodeId>`.
  The bot node id is handed by the conductor, or read from an earlier review:
  `gh api graphql -f query='query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){reviews(first:50){nodes{author{login ... on Bot{id}}}}}}}' -f o=<owner> -f r=<repo> -F n=<p>`.
- Verify afterwards from `gh pr view <p> --json reviewRequests,reviews`; never assume the login.

## Poll (read-only; one poll per invocation; the conductor decides when to poll again, no sleep loops)
- `gh pr view <p> --json reviews,comments,reviewDecision,statusCheckRollup`
- Threads, paginated (100 per page, cursor loop via `--paginate`):
  `gh api graphql --paginate -f query='query($o:String!,$r:String!,$n:Int!,$endCursor:String){repository(owner:$o,name:$r){pullRequest(number:$n){reviewThreads(first:100,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{id isResolved path line comments(first:20){totalCount nodes{databaseId author{login} body}}}}}}}' -f o=<owner> -f r=<repo> -F n=<p>`
  Report ALL threads (id, resolved?, path:line, author, body verbatim) and end with the count of unresolved
  ones. If `comments.totalCount` exceeds 20 for a thread, say the thread is truncated.
- Always (not only with 0 threads) report every review (`id`, author, state, `submittedAt`, body verbatim; skip
  empty review bodies) and every PR comment (`id`, author, `createdAt`, `updatedAt`, body verbatim) from the first
  command, so the conductor can take the single-body path, or the mixed path (per-thread replies plus one
  summary), of `/pr-feedback`. `updatedAt` for a comment: `gh api --paginate repos/{owner}/{repo}/issues/<p>/comments`
  (`updated_at`, matched by `node_id` = `id`); if unavailable say `updatedAt: unverified`. Poll only reports;
  the conductor applies the source rules in `.claude/context/dev-flow/pr-feedback-sources.md`.
- For every PR comment whose first line starts with `<!-- kc:pr-feedback`, also report its `covers=` list
  (or `none`) and its author login.
- `id` = the `id` field of `gh pr view --json reviews,comments` (GraphQL node id), never a `databaseId`.

## Reply
**confirmation-relay**, then **reply**. One reply per thread, plus one PR-level summary (`TARGET pr`) when body rows exist, with the exact approved text.
The summary answers the review-body rows, whether or not threads exist. A summary answering a bot reviewer is a record-only bot-review summary (`CLAUDE.md` carve-out).
A bot re-review is optional, only on the King's ask, a separate approved write (Request above).

## `resolve-thread` (only after the user approves, per thread or batch)
1. **preflight** (a mutation is a write).
2. Show the exact mutation and the thread ids; wait for a clear yes (**confirmation-relay**).
3. `gh api graphql -f query='mutation($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{id isResolved}}}' -f id=<threadId>`
4. Report `isResolved` from the response.

## Output
Review state, thread table, reply URLs, resolved thread ids.

## Failure handling
No review yet: report "pending", with the request time. Mutation error: report verbatim, do not retry blindly.

## Never
- Never resolve a thread without the user's explicit approval of that mutation; never unresolve.
- Never dismiss a review, approve, or merge. Never edit reply text.
