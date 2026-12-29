# Retrospective sweep sources

Phase 4 evidence. Everything here is read-only and runs through `git-manager` **inspect**; the conductor
never runs it directly. Repo identity comes from **resolve**. `gh` JSON field names drift between versions:
check them against the installed `gh` (`gh <cmd> --help`) at run time and adjust.

## Sources

| Tag | Source | Command (read-only) |
|---|---|---|
| `[git]` | Commits that mention the issue | `git log --all --grep "#<n>" --format="%h %an %ad %s" --date=short` |
| `[git]` | Branch work not yet in base | `git log <base>..<branch> --oneline` and `git diff --stat <base>...<branch>` |
| `[issue]` | Issue facts | `gh issue view <n> --json number,title,body,state,labels,comments,createdAt,closedAt` |
| `[issue]` | Event history | `gh api repos/{owner}/{repo}/issues/<n>/timeline` (GET only) |
| `[pr#<n>]` | PRs that reference the issue | `gh pr list --state all --search "\"#<n>\" in:body" --json number,closingIssuesReferences,title,state,baseRefName,headRefName,mergedAt,url` |
| `[pr#<n>]` | Review threads | **bot-review** Poll for the PR (read-only) |
| `[run]` | Workflow runs | `gh run list --branch <b> --json databaseId,conclusion,headSha,workflowName,createdAt,url` |
| `[run]` | PR checks (informational) | `gh pr checks <p>` |
| `[session]` | Local session transcripts | `python .claude/scripts/retro_tools.py transcripts --issue <n> --repo-path <path> [--repo-path <worktree>...] [--branch <b>] [--since <ISO>]`, only with R1 consent |

Window: the whole history on run 1; on a re-run only since the previous marker `at` (the new marker's `at` comes from `date -u +%Y-%m-%dT%H:%M:%SZ` via `git-manager`
**inspect**, never invented), plus a fresh re-check
of every HARD item by its kind. The window for the `[git]` and `[run]`/gh sources is a CLIENT-SIDE filter on
commit date or `createdAt` against the previous `at` (`gh run list` has no `--since`); fetch, then filter.

PR discovery also uses `closingIssuesReferences` from the PR JSON in addition to the `"#<n>" in:body` search.
The body search finds mentions too, so classify each hit: a PR whose `closingIssuesReferences` lists the issue,
or whose body carries `Refs #<n>` or whose head branch is named for the issue, is this issue's PR (one HARD
`pr-merged:<pr>` while it is not merged). Any other hit is "mention only": evidence tagged `[pr#<n>]`, never a
HARD item unless the King confirms it at R1.

`checks-green:<pr>` re-check: the conclusion of the NEWEST `gh run list --branch <headRef>` entry by
`createdAt`, per workflow. All workflows whose newest run exists must be `success`. `statusCheckRollup` and
`gh pr checks` are informational only and never decide the item.

## Transcript sweep

- Needs an explicit yes at R1 (orchestrated: `transcripts: yes`); recommended yes, silence is no. Scope:
  sessions from this repo and its worktrees only. Pass the repo path and EVERY worktree path from the
  Phase 1 worktree list as repeated `--repo-path`. The helper matches a session only when its cwd is under a
  given path or its git branch equals `--branch`; a session that mentions `#<n>` or the branch only in text,
  in another project, is excluded (mentions are extra evidence, never the match). A protected branch (main,
  master, develop) never matches by itself. A session matched only by cwd (`matched_on` is just `cwd`: no
  branch, no mention) is unconfirmed: use it only if the King confirms it, and never surface its prompts as
  evidence otherwise.
- The helper emits digests only (counts, tools, branches, short redacted prompt excerpts). It never emits
  assistant text, tool inputs or tool results. Read its `note` field: a missing root or a skipped file is
  reported, not hidden.
- Use digests to answer "how much effort, which tools, where did errors cluster". Do not reconstruct
  conversations from them.

## Evidence ledger

Keep a ledger while sweeping and compose Phase 5 from it. One line per fact:

```
<tag> <fact in one line> | source: <command or url>
```

A fact with no ledger line is not written into the comment. Where a source returned nothing, the ledger line
is `not observed via <source>`; the comment repeats that wording and does not guess.

## Summarize, never paste

- Paraphrase logs, diffs and transcripts. No log blocks in the comment; at most 15 words quoted.
- Name commits by short hash and subject, PRs by number, runs by workflow and conclusion.
- Drop anything secret-shaped, any email address and any home-directory path before it reaches a draft.
- If a command fails or is denied, record the failure in the ledger and continue; never retry with a
  broader command.
