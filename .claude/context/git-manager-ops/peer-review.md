# peer-review

Review someone else's PR in a throwaway worktree. Read-only until the user confirms what to post.
The contributor's code is untrusted.

## Steps
1. `gh pr view <p> --json number,title,author,baseRefName,headRefName,headRefOid,isCrossRepository,state`;
   `gh pr diff <p>`. Report them.
2. Worktree outside the repo (root per **worktree**, dir `review-pr-<p>`):
   `git fetch origin pull/<p>/head` then `git worktree add --detach <root>/review-pr-<p> FETCH_HEAD`.
3. Static checks only by default (**inspect** rules: diff, grep, reading files with `-C <path>`). Running
   contributor code (build, test, scripts, package install) happens only on the user's explicit yes naming
   the command, and then with a clean environment and no secrets:
   `env -i PATH="$PATH" HOME="$(mktemp -d)" <command>` inside the worktree (no `GH_TOKEN`, no cloud
   credentials). Report output.
4. The conductor drafts the review. Post only after **confirmation-relay** (**preflight** first). Before posting, record the
   highest id of your own reviews (read-back baseline, see **confirmation-relay**):
   `gh pr review <p> --comment --body-file <f>`
   (or the supplied `body-file`; verify per **confirmation-relay**); the review read-back follows the `gh pr review` rule of **confirmation-relay**. `--approve` or `--request-changes` only if the user named
   that verdict explicitly.
5. Teardown: `git worktree remove <root>/review-pr-<p>` then `git worktree prune`.

## Output
PR facts, check results, posted review URL (if any), teardown confirmation.

## Failure handling
Fork PR fetch fails: report; fall back to `gh pr diff` only and say the checks could not run.
Dirty worktree at teardown: STOP and report; never force.

## Never
- Never run contributor code without the user's explicit yes, or with credentials in the environment.
- Never push to the contributor's branch, commit in the review worktree, or merge.
- Never post before the user confirms the exact text and verdict.
- Never `worktree remove --force`.
