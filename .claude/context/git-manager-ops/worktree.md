# worktree

Create and tear down a per-issue git worktree.

## Location
`git.worktree_root` (`python .claude/scripts/config_resolver.py --get git.worktree_root`). Empty = sibling
directory `<repo-parent>/<repo-name>-worktrees`. Worktree dir: `<root>/<issue>-<slug>`. Report the resolved
path and confirm it is outside the repo root.

## Worktree-targeted calls
When any call names `worktree: <path>`, first verify that the path appears in `git worktree list`, is NOT the
main worktree, and lies outside the repo root; otherwise refuse and make no write. Then run that operation's
git commands as `git -C <path>`. This applies to teardown below, and to every operation the conductor
addresses to a worktree (commit, push, pr, inspect reads). The same rule is a hard rule in
`.claude/agents/git-manager.md`.

## Create
1. `git fetch origin`; `git worktree list` (refuse if the path or branch is already checked out).
2. New branch (name per **branch** op): `git worktree add --no-track -b <branch> <path> origin/<base>`.
   `--no-track` is mandatory: without it `origin/<base>` becomes the upstream, so `git pull` and
   `git status` compare against the base and, under `push.default=upstream` or a copied explicit
   push of HEAD to the base, a push can hit it.
   Existing branch: `git worktree add <path> <branch>`.
3. `git -C <path> status -sb`, then check the upstream:
   - New branch: `git -C <path> config --get branch.<branch>.remote` must print nothing (exit 1 with no
     output is the expected result).
   - Existing branch: `git -C <path> rev-parse --abbrev-ref @{u}` must fail (no upstream) or print exactly
     `origin/<branch>`; any other upstream (for example `origin/<base>`) is a failure.

   Report the path, branch and start sha. All later work for that issue
   uses `-C <path>`. The absolute path is passed back to the conductor, which records it and names it as
   `worktree: <path>` on every later call for that issue.

## Teardown
1. `git -C <path> status --porcelain` must be empty and the branch pushed (`git -C <path> log origin/<branch>..HEAD`
   empty); otherwise STOP and report what would be lost.
2. `git worktree remove <path>`, then `git worktree prune`, then `git worktree list`.

## Output
Path, branch, sha (create); remaining worktrees (teardown).

## Failure handling
Add/remove errors: report verbatim; never retry with `--force`.
- Upstream check fails: STOP and report verbatim. Never run `--unset-upstream`, `--set-upstream-to` or edit
  config without the conductor's explicit yes.

## Never
- Never `git worktree remove --force`, `rm -rf` a worktree, or remove the main worktree.
- Never create a worktree inside the repo tree, or on a protected branch.
