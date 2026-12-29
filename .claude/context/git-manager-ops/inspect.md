# inspect

Read-only inspection and verification. Never changes tracked state.

## Allowed
`git status`, `git diff [--stat] [<a>...<b>]`, `git log`, `git merge-base`, `git show`, `git blame`,
`gh issue view|list`, `gh pr view|list|diff|checks`, `gh run view|list`, `gh api` with GET only, and any
read-only verification command the conductor supplies (the repo's build, test or validator command).
Also explicitly allowed: `python .claude/scripts/retro_tools.py <sub> ...`,
`python .claude/scripts/conclave_tools.py <sub> ...`,
`python .claude/scripts/queue_tools.py <sub> ...`,
`python .claude/scripts/legion_plan.py <sub> ...`,
`python .claude/scripts/economy_tools.py <sub> ...`,
`python .claude/scripts/onboard_tools.py <sub> ...`,
`python .claude/scripts/migration_tools.py <sub> ...`,
`python .claude/scripts/digest_tools.py <sub> ...`,
`python .claude/scripts/shepherd_tools.py <sub> ...`,
`python .claude/scripts/config_resolver.py --get <key>`, `date -u`, `git worktree list`,
`git config --get user.name|user.email`, `gh auth status` (never with `--show-token`),
`gh repo view --json nameWithOwner,defaultBranchRef`,
the read forms above run as `git -C <path>` where `<path>` is a worktree listed by `git worktree list`
(never the main worktree, never an unlisted path),
`git branch --merged`, `git for-each-ref`, `git ls-remote --heads origin <branch>` (a read of the remote
branch list: it never writes and is confined to reading; the Legion uses it for `remote_branch_exists`),
`GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD` (a read-only reachability check that writes nothing; it
proves credentials only when the remote requires them, e.g. a private repo; the variable makes git fail
instead of prompting; a GUI credential helper may still prompt),
and a `gh ... | python ...` pipe into an allowed helper.

`--repo <owner/name>` is allowed on `gh issue view` and `gh pr view` when the slug comes from a validated plan step
of the migration helper (`migration_tools.py parse`); it is a read-only override of the default `repo.slug`.
A `gh <read form> --json ... > <mktemp file>` capture is allowed when `digest_tools.py summarize` reads that file in
the same call and the call deletes it at the end.

Worktree runs of build and test commands: when the conductor supplies a build or test command for a worktree
(named `worktree: <path>`), first verify the path as in **worktree** (listed, not the main worktree, outside the
repo), then run it in that directory as `cd <path> && <command>` in one Bash call, so the command runs against
the worktree and never the main tree. That is the only allowed use of `cd` here, and the command must still be
read-only verification. Report the path, the `git -C <path> rev-parse --short HEAD` sha and the branch.

For text the conductor supplies (for example a draft to lint): write it verbatim to a `mktemp` file with a
quoted heredoc, run the supplied command on it, then delete the file. A helper that reads stdin
(`--body-file -`, `--comments -`, `--children -`, `--text -`, `--plan-text -`) may take the text directly instead. This stays read-only:
never edit tracked files.

Exception, confined: of the queue helper's subcommands only `state-init` and `state-advance` write, and only to
the gitignored `.claude/state/captain/` directory (never a tracked path; the helper enforces the confinement and
refuses anything else). Its `wait` subcommand only sleeps, up to 600 seconds. Likewise, of the Legion helper's
subcommands only `state-init` and `state-advance` write, and only to the gitignored `.claude/state/legion/`
directory (the helper enforces the confinement): the state file `<run-id>.json` and, from `state-advance
--plan-text -`, one approved-plan sidecar `<run-id>/child-<N>.plan.txt` (the plan text arrives on stdin). Of the
onboarding helper's subcommands only `write-config --apply` writes, and only to `kingdom.config.local.json` at the
config root; it is refused when the call carries `mode: semi-unattended` (`--mode semi-unattended`). Every other subcommand of every
helper here is read-only.

## Steps
1. Run exactly the commands handed over; add `--json` fields when the conductor names them.
2. For verification commands, record command, exit code, counts (tests passed/failed/skipped) and the
   commit sha and branch they ran on (`git rev-parse --short HEAD`, `git branch --show-current`).
3. Run each verification command bare in its own Bash call with the longest timeout the tool allows: no pipe
   (a `| tail` hides the real exit code), no chaining, no redirect. Take the exit code from the Bash result and
   cut long output in the report, not in the command. If a call times out or goes to the background, report the
   command as `NOT FINISHED` with the partial output; do not retry it in a loop.
4. After running tests, run `git status --porcelain` and list new untracked files (caches) as excluded
   paths for the conductor's checkpoint.

## Output
Real output verbatim, including exit codes and counts. Long output (test logs too): keep the failing lines
and totals and cut the rest; each cut is marked on its own line as `[... N lines omitted ...]` (N is the
exact number of lines cut), the only way to show what was cut. List every check that did not finish as
`NOT FINISHED`. Diff, file and command excerpts are copied exactly from the tool output, never retyped or
reconstructed, and never given extra context lines that the tool did not print (the context lines of
`diff -u` are tool output and stay). The omission marker is the one permitted insertion. Output that the
tool itself truncated is reported as truncated, not presented as complete.

## Failure handling
A non-zero exit is a result, not an error to hide: report it with the output. If a command is not
read-only, refuse and name the operation that owns it.

## Never
- Never use `gh api` with POST, PATCH, PUT or DELETE here; never `gh api graphql` mutations.
- Never edit files, stage, commit, or clean up caches.
- Never summarize away a failure.
