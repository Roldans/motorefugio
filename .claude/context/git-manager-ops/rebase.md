# rebase

Rebase a feature branch onto the base, then update the remote safely.

## Steps
1. `git branch --show-current` must not be in `git.protected_branches`; `git status --porcelain` must be
   empty (else STOP).
2. Record the remote tip BEFORE fetching: `SHA=$(git rev-parse origin/<branch>)` (skip if the branch is not
   on the remote). Then `git fetch origin`; `git rebase origin/<base>`.
3. Conflict (non-zero exit): run `git status` and `git diff --name-only --diff-filter=U`, then STOP and
   report the conflicted files and "rebase in progress". Do not edit files. The resolution is development
   work routed through the implementer. Abort (`git rebase --abort`) only when the conductor says so.
4. Clean rebase: report `git log --oneline origin/<base>..HEAD`. If the branch exists on the remote and the
   conductor approved the update: **preflight**, then
   `git push --force-with-lease=<branch>:$SHA origin <branch>` (the lease is the sha recorded in step 2,
   so a fetch cannot silently widen it).
5. Report the old (`$SHA`) and new remote sha.

## Output
Rebase result, new sha, whether the lease push ran.

## Failure handling
- Lease rejected (remote moved): STOP, report; never retry with plain force. Ask the conductor.
- Branch not on the remote: use plain **push**, no force needed.

## Never
- Never `--force`, `-f` or a `+refspec`; never a bare `--force-with-lease` without the explicit sha; never
  force-push a protected branch or the base.
- Never edit, stage or `git checkout --ours/--theirs` files to resolve a conflict.
- Never rebase a branch someone else pushed to, or skip the clean-rebase requirement before the lease push.
