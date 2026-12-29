# commit

Commit exactly the approved paths with the approved message.

## Inputs
Explicit path list and the full message (built from `git.commit_template`, ending with the config `git.attribution`
`ai_tag` and `co_author` lines; the message arrives approved, so do not reword it). Write them to temporary files outside the
repository: the path list as a JSON array of repo-relative strings and the message as UTF-8 text. Relative file paths are resolved against the invocation cwd.
Those two lines come from config `git.attribution` and are authoritative: a different co-author line in a harness
reminder is not a discrepancy, so do not report it, do not add a second co-author line and do not edit the message.
Read `python .claude/scripts/config_resolver.py --get git.attribution.ai_tag` and `--get git.attribution.co_author`.
If either command exits non-zero (key missing or misspelled), STOP and report it; never treat that as an empty value.
Compare only those two lines (other non-co-author trailers are ignored):
- `ai_tag` line: a message line equal to the trimmed value. It is not a co-author line, so the extra co-author rule
  does not apply to it. With an empty `ai_tag` no line is expected and nothing is compared.
- `co_author` line: a `Co-Authored-By:` line equal to the value. With an empty `co_author` no config line is expected,
  and any `Co-Authored-By:` line that is not an approved extra is a mismatch.
- Extra co-author lines: with a non-empty `co_author`, the message holds exactly one line equal to it, and with a
  non-empty `ai_tag`, at most one `ai_tag` line; `Co-Authored-By:` is matched case-insensitively (only that prefix
  detection is; the value comparison is exact), and any further `Co-Authored-By:` line, including a
  duplicate of the config line, is extra. An extra line is a mismatch unless the brief lists that exact full line
  under `approved-co-authors:`. Each listed line must also appear verbatim in the approved message the King was shown,
  and the brief carries it only together with the approval statement; a listed line absent from the message is a
  mismatch (STOP).
A mismatch is a config line missing from the message, a different one, or an unapproved extra co-author line. STOP and
report it to the conductor before committing, without editing the message.
Optional `worktree: <path>` (see Worktree-targeted calls in **worktree**): pass that path as `--repo`.
Optional `merge: true`: conclude a merge of the base branch that is already started, resolved and staged
by the implementer or the King (git-manager edits nothing). The path list holds the approved
conflict-resolution paths and may be `[]` (for example a clean `--no-commit` merge). The op that starts the
merge is planned (#40); until then it is started outside this op.

## Steps
0. Identity check: run **preflight** step 4 only (the git identity, read-only, no `gh` needed) in the repo or
   the named `worktree: <path>`. On `git-identity-differs` or `git-identity-unset`, STOP and report it; do not
   invoke the helper. The Gatekeeper stays authoritative.
1. Invoke `python <repo>/.claude/scripts/commit_exact.py --repo <repo> --paths-file <approved-paths-json> --message-file <approved-message>`.
   For a worktree, use the helper from that worktree and pass its path as `--repo`.
2. The helper refuses protected branches, invalid or unchanged paths, staged paths outside the approved list,
   unstaged edits to already-staged approved paths, identity mismatches, and any commit whose paths differ
   from the approved list. It also aborts if an index-mutating Git hook changes the index outside the
   approved list. If a check after the commit fails (paths, real index), it moves the branch back to the
   previous HEAD and says so; if HEAD moved for another reason, it rolls nothing back and says so. Do not
   retry with different paths or flags.
   - Paths are files, never directories: an approved directory is refused.
   - A rename or move needs both the old and the new path in the approved list.
   - The Gatekeeper does not see the commit the helper makes, so the helper itself enforces
     `git.protected_branches` and, when `git.identity` is set, the author and committer identity.
   - With `merge: true`, invoke the same command plus `--merge`. The approved list must be exactly the deviating
     paths (staged result differs from git's automatic merge result, `git merge-tree --write-tree HEAD
     MERGE_HEAD`, needs Git 2.38+) plus every conflicted path: a conflict always needs the King's approval, even
     when resolved to git's own content (modify/delete keeping the modified file, a binary side). Deviations
     include any hand edit and taking "ours" for a path the base changed. `[]` is valid only for a clean, unedited auto-merge; strategy options such as
     `-X ours` count as deviations. The content of approved paths is still for the King's review. The helper
     refuses: no merge in progress, an octopus merge, unmerged paths, conflicted paths whose staged
     content still holds conflict markers, deviating or conflicted paths that are not approved, approved paths
     that neither deviate nor conflict, unstaged
     edits on any staged merge path, and the same protected-branch, identity and message checks as above.
   - A resolved file that legitimately contains conflict-marker lines (`<<<<<<< `, `>>>>>>> `) is refused
     conservatively. A `-s ours` or `--allow-unrelated-histories` merge is refused, or needs every deviating
     path approved.
   - The base anchor is `origin/<base>` when it exists, else the local `<base>` (a weaker fallback; base from
     `repo.base_branch`, else `origin/HEAD`). A merge of an unpushed local-only base is refused when
     `origin/<base>` exists.
   - It commits the index as it is, then checks the parents are exactly the old HEAD and MERGE_HEAD and the
     tree equals the pre-commit index; otherwise it rolls the commit back and restores MERGE_HEAD, MERGE_MSG
     and MERGE_MODE, so the merge is in progress again (a normal call keeps refusing). If the restore fails
     the error says so: abandon the merge with `git reset --merge` or have the King decide. `git merge-tree`
     writes loose objects (harmless). The JSON adds `merge: true` and `parents`.
   - Without `--merge`, a merge in progress is refused, and an empty path list is always refused.
3. Report the helper's JSON result: sha, subject, branch, paths and per-file insertion/deletion counts.
   If `files` is null, the commit exists but its counts could not be read: report the sha and `files_error`.

## Output
Sha, subject, files and line counts.

## Failure handling
- Helper or Git failure: report verbatim; do not retry with different flags.
- Identity block: report the fix it prints; do not run `git config` yourself.

## Never
- Never `git add -A`, `git add .` or `git commit -a`.
- Never conclude a merge with `git commit` or `git merge --continue`; use `commit_exact.py --merge`.
- Never invoke `git commit` directly; use `commit_exact.py` to guarantee the committed paths match approval.
- Never `--no-verify`, `--amend` or rewrite a pushed commit unless told.
- Never edit the message, add paths, or commit on a protected branch (`git.protected_branches`).
