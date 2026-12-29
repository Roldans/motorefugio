# push

Publish a feature branch.

## Inputs
Optional `worktree: <path>` (see Worktree-targeted calls in **worktree**): run every git command below as
`git -C <path>`.

## Steps
1. **preflight** (account check) before the first push of the run (a `mode: auth-check` run does not count). Preflight step 4 (git identity) is reported on a push, never a
   STOP: push authors nothing.
2. `git branch --show-current`; if it is in `git.protected_branches`, STOP and report.
3. `git push --set-upstream origin <branch>:<branch>`. The remote branch is always named: never run a bare
   `git push` or `git push origin`, and never push `<src>:<dst>` with `<dst>` different from `<branch>`.
4. Report the remote URL line, `git status -sb` and `git rev-parse --abbrev-ref @{u}`, which must equal
   `origin/<branch>`.

## Output
Branch, remote ref, new sha, upstream.

## Failure handling
- Rejected (non-fast-forward): report verbatim; do not force. Suggest **rebase** to the conductor.
- No remote or auth error: report; do not change remotes or credentials.
- `@{u}` is not `origin/<branch>`: STOP and report verbatim. Do not repair the upstream, remotes or config
  without the conductor's explicit yes.

## Never
- Never `--force` or `-f`; never a `+refspec`. The only forced push is `--force-with-lease` inside **rebase**.
- Never push to or delete a protected branch.
- Never push tags here (see **release-cut**).
