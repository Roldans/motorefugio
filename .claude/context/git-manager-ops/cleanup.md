# cleanup

After a merge, remove the finished feature branch (and its worktree, via **worktree** teardown first).

## Steps
1. `gh pr view <p> --json state,headRefName,baseRefName,author` must show `MERGED` (or the conductor states
   the branch is abandoned and the user said to delete it). Branch must not be in `git.protected_branches`
   and must not be the default or integration branch.
2. Verify the branch is ours: the PR `author.login` equals the active account from **preflight**, or every
   commit on the branch (`git log --format=%ae <base>..<branch>`) carries the configured identity email.
   Otherwise STOP and report whose branch it is.
3. Worktree for the branch, if any: run **worktree** teardown first.
4. `git fetch origin --prune`, `git switch <base>`, `git pull --ff-only`.
5. Local: `git branch -d <branch>`. If git refuses ("not fully merged"), report it; do not escalate.
6. Remote, only if the conductor asked: **preflight**, then `git push origin --delete <branch>`.
7. `git branch -a` and report what remains.

## Output
Branches deleted (local, remote), current branch, remaining branches.

## Failure handling
Dirty tree or unpushed commits: STOP and report. Remote branch already gone: report, not an error.

## Never
- Never run `git branch -D`, `git clean` or `git reset --hard` (report the command for the user to run);
  never `gh api -X DELETE` (blocked by the Gatekeeper).
- Never delete a protected, default or integration branch, or someone else's branch.
- Never delete the remote branch unless the conductor asked.
