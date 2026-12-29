# branch

Create a feature branch from the up-to-date base.

## Inputs
type (one of `git.commit_types`), issue number, slug, base branch (from **resolve**).
Name: `git.branch_template` with `{type}`, `{issue}`, `{slug}` filled (`config_resolver.py --get git.branch_template`).

## Steps
1. `git status --porcelain`: if dirty, STOP and report (the conductor decides: commit, on a new branch if needed, or use a worktree).
2. `git fetch origin`, then `git switch -c <name> --no-track origin/<base>`.
   No remote: `git switch -c <name> --no-track <base>` from the local base and say so.
   `--no-track` is mandatory: without it `origin/<base>` becomes the upstream, so `git pull` and
   `git status` compare against the base and, under `push.default=upstream` or a copied explicit
   push of HEAD to the base, a push can hit it.
3. `git branch --show-current` to confirm, and `git config --get branch.<name>.remote`, which must print
   nothing (exit 1 with no output is the expected result).

## Output
Branch name, the sha it started from, and `upstream: none (set on first push)`.

## Failure handling
- Name exists: report it; never reuse or reset it. Ask for a different slug or an explicit switch.
- Fetch fails: report; do not branch from a stale local base without the conductor's yes.
- Step 3 prints a remote: STOP and report verbatim. Never run `git branch --unset-upstream` or
  `--set-upstream-to` without the conductor's explicit yes.

## Never
- Never branch from a feature branch unless told.
- Never create a branch from a remote-tracking ref without `--no-track`.
- Never `git checkout -B`, never delete or reset an existing branch.
- Never pick the slug or type yourself.
