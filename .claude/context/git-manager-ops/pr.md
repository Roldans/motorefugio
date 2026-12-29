# pr

Open a pull request with the approved title and body.

## Inputs
Target branch (the conductor asked the user; default recommendation is the resolved default branch), head
branch, title, body, optional `--draft`, optional labels.
Optional `worktree: <path>` (see Worktree-targeted calls in **worktree**): run the git commands below as
`git -C <path>`; `gh pr create` names the head explicitly.

## Steps
1. **preflight**, then **confirmation-relay** (title, body and target must already be approved).
2. `git branch --show-current` equals the head branch and is not in `git.protected_branches` (else STOP);
   `git status -sb` shows it is pushed (else STOP: run **push** first).
3. Closing keyword rule: the body may contain a closing reference to an issue only when target == default
   branch (from **resolve**). Scan the body, case-insensitive, for `close`, `closes`, `closed`, `fix`,
   `fixes`, `fixed`, `resolve`, `resolves`, `resolved` followed by `#<n>` or `owner/repo#<n>`. If found and
   target is not default, STOP and report the mismatch; `Refs #<n>` is fine. Also STOP and report a negated form
   on any target (the keyword preceded in the same sentence by `not`, `no`, a contraction ending in n't (e.g.
   doesn't) or `never`, e.g. "does not close #<n>"): GitHub still closes the issue, so suggest `Refs #<n>`.
4. Post from the supplied `body-file`/`title-file` and verify per **confirmation-relay** (a quoted heredoc to a
   `mktemp` file, never inline, is only for drafting the pass 1 payload):
   `T=$(cat "<title-file>"); gh pr create --base <target> --head <branch> --title "$T" --body-file "<body-file>"`
   (add `--draft`, `--label <name>` only when handed).
5. `gh pr view <url> --json number,url,baseRefName,headRefName,state` and report it.

## Output
PR URL, number, base and head.

## Failure handling
- A PR for this head already exists: report its URL; do not create another or edit it.
- Label missing: report; ask for **issue** first-run label setup instead of creating it here.

## Never
- Never `gh pr merge`, `--auto`, or `gh pr ready` unless told. Never improvise title or body.
- Never open a PR from a protected branch or into a branch the user did not name.
- Never use `--fill`.
