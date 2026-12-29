# resolve

Repo identity and context. No GitHub writes; the opt-in base freshness fetch updates only `refs/remotes/origin/<base>`. Contract used by `/task`, `/plan`, `/review`, `/issue`, `/pr-feedback`.

## Commands
1. `git rev-parse --show-toplevel`
2. `gh repo view --json nameWithOwner,defaultBranchRef` (the remote's own repo; no `--repo`)
3. `git branch --show-current`; `git status --porcelain`; `git remote -v`
4. `python .claude/scripts/config_resolver.py --get repo.base_branch`, `repo.integration_branch` and
   `repo.slug` (empty = auto-detect; exit 1 = key missing, treat as empty).

## Slug assertion
If `repo.slug` is set it must equal `nameWithOwner` from step 2 (case-insensitive). Otherwise report
`slug mismatch: config <slug>, remote <nameWithOwner>` and STOP; no other operation proceeds on it.
When it matches, tell the conductor every later `gh` call passes `--repo <slug>` (and `gh api` paths use
`repos/<slug>/...`).

## Base branch
`repo.base_branch` when set, else `defaultBranchRef.name`. If `gh` fails or there is no remote:
`git symbolic-ref refs/remotes/origin/HEAD`, then a local `main` or `master`, else report `unknown` and ask.
Empty repo (no commits): say so, report no base.

## Base freshness (opt-in)
Run only when the conductor asks (`/review` does). Steps, in execution order. If the base is `unknown` or the repo
is empty, skip all of it and say so.
1. Choose the raw value: the base the conductor supplies; else, if `gh pr view --json baseRefName,state` (no number) shows
   `state` OPEN for the current branch, its `baseRefName`; else the base branch detected above. Report which of the
   three it came from. Run no command on it yet.
2. Validate it: in this order, first, by reading the string yourself with NO shell command on it: it must match the
   allowlist `^[A-Za-z0-9._/-]+$` (one token, no whitespace, no shell metacharacters; this also rejects `@{-1}`, `:`
   and `+`) and must not start with `-`, so it does not start with `-`, contains no `:` or `+`. Only then run
   `git check-ref-format --branch '<value>'`, which must succeed. `<base>`, `<value>` and `<x>` are always passed to
   every command as a single-quoted argument. If invalid, report `diff base: unknown` and `invalid base: <value>`,
   run nothing else with it, stop and ask the conductor.
3. Only now strip a leading `origin/`: if the validated value starts with `origin/` and
   `git rev-parse --verify --quiet refs/heads/origin/<x>` fails, use `<x>`. Validate `<x>` again as in step 2. The
   result is `<base>`.
4. Fetch: `git fetch origin -- refs/heads/<base>:refs/remotes/origin/<base>`. The explicit refspec updates only
   `origin/<base>` (never local branches, the index, the worktree or HEAD) and also works in a single-branch clone.
   It has no `+`, so it is fast-forward only: a non-fast-forward rejection (force-pushed base) is reported as a fetch
   failure on purpose, and the merge-base is then against the last-fetched remote tip. If it fails (offline, no remote,
   rejected), report the command and its stderr verbatim and continue; step 9 then adds
   `fetch failed; diff base may be stale`.
5. Use full refs in every later command, never short names (a tag or a branch named `origin/<base>` would shadow them).
   Check which exist: `git rev-parse --verify --quiet refs/remotes/origin/<base>` and
   `git rev-parse --verify --quiet refs/heads/<base>`. No later step runs a command on a ref that does not exist.
6. If neither exists, report `diff base: unknown`, stop and ask the conductor (never guess).
7. Merge-base: `git merge-base HEAD refs/remotes/origin/<base>` when it exists, else `git merge-base HEAD refs/heads/<base>`
   (local). If it exits non-zero (unrelated histories, shallow clone), report its stderr and `diff base: unknown`, stop
   and ask the conductor. Its sha is `diff base`. The compared ref (`origin/<base>`, or local `<base>` with
   `no remote base; using local <base> (may be stale)`) is `base ref`. Only when both refs exist, also run
   `git rev-list --left-right --count refs/heads/<base>...refs/remotes/origin/<base>`. It prints `<ahead> <behind>`:
   commits only on local `<base>`, then commits only on `origin/<base>`. With no local `<base>`, report
   `no local <base>; nothing to compare`.
8. Behind line, only when both exist: behind, `local <base> is N commit(s) behind origin/<base>; compare against origin/<base>`;
   ahead, `local <base> is N commit(s) ahead of origin/<base>`; diverged, `local <base> has diverged from origin/<base>
   (N ahead, M behind)`. Printed lines may use short names.
9. Report `diff base:` = the merge-base sha, `base ref:` = the compared ref, the base source, the counts and any
   behind line. After a failed fetch the counts are relative to the last-fetched `origin/<base>` and may be out of date.

## Output
repo root, `owner/name`, slug check (`unset`, `match` or `mismatch`), base branch (and where it came from),
integration branch (or none), current branch, clean/dirty with the porcelain lines, remotes, and
`git.worktree_root` value if the conductor asked. With base freshness: `diff base` (the merge-base sha), `base ref`, the base
source, the behind/ahead counts and any behind line.

## Failure handling
Report each failing command verbatim and continue with the fallbacks; never guess a value. A slug
mismatch is not a failure to route around: stop.

## Never
- Never change state: no checkout, merge or pull, no moving local branches, no config, index or worktree
  changes. The only write is the opt-in base freshness fetch, which updates `refs/remotes/origin/<base>` alone.
- Never report a branch or base from memory; only from output of this run.
