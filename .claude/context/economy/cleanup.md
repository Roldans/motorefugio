# Context pressure and cleanup

How `/auto-cleanup` reads the session's context pressure, what it proposes, and what it never does. The reading is
an estimate from the session transcript.

## Thresholds

| Setting | Default | Meaning |
|---|---|---|
| `hygiene.window_tokens` | 200000 | the assumed context window; UNVERIFIED |
| `hygiene.propose_pct` | 60 | level `propose` at or above this percentage |
| `hygiene.urgent_pct` | 85 | level `urgent` at or above this percentage |

The config validator requires `0 < propose_pct < urgent_pct <= 100`.

## Reading

- `context_tokens` is input plus cache creation plus cache read of the last assistant message in the session that is
  not a sidechain message.
- `pct` is `context_tokens` as a percentage of `window_tokens`, as the helper prints it.
- `level` is `ok`, `propose`, `urgent` or `unknown`.
- The session is the transcript whose session id equals `--session-id`. The default id is the
  `CLAUDE_CODE_SESSION_ID` environment variable (probe E-b in `docs/P7-dry-run.md`). Without a match, the session is
  the newest main transcript with a cwd under a repo path.
- `unknown` when no session file matches, or when the session is older than `--max-age-minutes` (default 30). The
  helper's `note` says which.
- The newest-transcript fallback can pick the wrong session when parallel sessions run in the same repo. Say so.

## Digest template

Composed in chat, from this session's visible conversation only. Nothing is written to disk.

```
Goal: <one line: what this session is for>
Decisions: <bullets: decisions already made, with the reason>
State: <bullets: what is done, what is in flight, branch and PR if any>
Open checkpoints: <bullets: checkpoints and questions still waiting for the King>
Next step: <one line>
Rules to keep: <bullets: standing constraints, such as no merge, the identity, the scope>
```

When the helper's `issue` is not null, add the line `Suggested session title: #<issue> <slug>`.

Rules for the digest:

- Use only facts that this session's conversation shows. Mark anything unknown as unknown.
- No secrets, tokens or personal data. Use placeholders.
- It is a handover for the next session, not a log. Keep it short.
- Propose-only: the digest is a proposal. The King decides whether to use it. Producing it never clears, compacts,
  deletes or writes anything.

## Compaction

The King passes the digest to the harness compaction command himself. The cleanup command never runs the harness
compaction command, never clears the session and never ends it.

## Repo leftovers

Proposed only when the King asks for them, and each item is its own proposal with its own yes:

- Worktrees from `git worktree list`: a leftover goes through **worktree** teardown.
- Branches from `git branch --merged <base>`, confirmed with `gh pr list --state merged --head <branch>`. The base
  branch, the default branch, the integration branch and every entry of `git.protected_branches` are excluded.
  A branch goes through **cleanup**.

## Cleanup-operation caller rules

- Each call carries exactly one item.
- Each call goes through **preflight** and **confirmation-relay**, and the King's yes is for that item only.
- Never batched, never `git branch -D`, never a forced delete.
- Refused in any semi-unattended run: worktree removal and cleanup are prohibited there.
- A refusal from **git-manager** is reported as it came. It is not retried with other flags.
