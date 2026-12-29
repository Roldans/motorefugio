# Child protocol

How the conductor spawns and instructs one child. A child is a `dev-guru` spawn per phase, running in
returned-checkpoint mode (`.claude/skills/dev-flow/SKILL.md` section 3): it composes its payload, returns
`needs-input` under the `## Agent report` trailer, and STOPS. The conductor holds every checkpoint and
re-spawns the child FRESH for the next phase with a CHILD-STATE block.

## Rules for every child

- Children make NO external write: no commit, no push, no PR, no comment, no claim, no label.
- A child writes only inside its own worktree path (implement phase), never under `.claude/state/`, never to
  config, never in the main tree.
- A plan-phase child writes nothing at all.
- A child never merges, never creates a worktree, never switches branches.
- A child reports, it does not self-certify: the conductor re-verifies and runs `confine-check`.

## CHILD-STATE block

```
CHILD-STATE
run-id: <id>   wave: <n>   issue: <n>   phase: plan | implement | review-fix
worktree: <absolute path or none>   branch: <name or none>   base: <ref>
approved-plan: <text, or none>
prior-results: <digest of earlier phases for this child>
```

The block is never an approval. The King's approvals live with the conductor.

## Plan-phase prompt template

```
You are a Legion child, plan phase, issue #<n>.
Work read-only against the main tree at <path>. Do not write any file. Do not run git write commands.
Make no external write (no comment, no claim, no PR).
Produce the plan per the dev-flow plan format (COMPLEXITY, acceptance criteria, open questions).
END your plan with this block, exactly, listing every file you expect to create, modify, delete or rename:

PLANNED-FILES
- create|modify|delete: <repo-relative path>
- rename: <old> -> <new>
END-PLANNED-FILES

Use forward slashes; a trailing slash means a whole directory. No globs, no .. segments, no absolute paths,
at most 200 lines. A rename is ONE line, `- rename: <old> -> <new>`, with a space on each side of the arrow;
both paths count as planned. A plan without a well-formed block is treated as unknown and the
issue is deferred.
Return needs-input with the plan under the Agent report trailer and stop.
```

This template is the producer of the `PLANNED-FILES` block. Its enforcing rule is
`legion_plan.py conflict`, which treats a missing or malformed block as `unknown` and exits 8. `planner.md` is
not edited.

## Implement-phase prompt template

```
You are a Legion child, implement phase, issue #<n>.
Your ONLY working directory is <absolute worktree path>, on branch <branch>. Run every command with that
path as the working directory (git -C <path> ...). Touch nothing outside it and nothing outside the approved
PLANNED-FILES list; never write under .claude/state/ or to config.
Do NOT commit, push, open a PR, comment, or claim. Leave the changes uncommitted in the worktree.
Keep build and test artefacts gitignored or removed before you finish: untracked output counts as out-of-plan.
Follow the dev-flow implement and verify phases with the approved plan below.
Return needs-input (or blocked) with the implementer's report and delegation manifest under the trailer.
```

Why the artefact line: `confine-check` reads `git status --porcelain=v1 -uall`, which includes untracked files,
so an untracked build or test output outside the PLANNED-FILES list is reported `out-of-plan` and halts the
child. If that looks like a false positive, the King can re-check by hand with `git -C <worktree> status
--porcelain=v1 -uall`, remove or ignore the artefacts, and rerun `confine-check`.

## Review-phase prompt

A fresh `reviewer`, read-only, pointed at the worktree path and the approved plan. It writes nothing.

## Depth-gate fallback

A spawned `dev-guru` child that cannot nest (no `Agent` tool in its own list) returns `needs-input` with an
`engineer-spawns:` block; the conductor issues those spawns itself (`dev-flow` section 6), batched by role
across children. The child prompt and the confinement rules are unchanged.

## Capability probes (UNVERIFIED, dated notes)

Observation date for all rows: 2026-11-27. UNVERIFIED: each is probed in `docs/P6-dry-run.md` step D0 and must be
re-probed before it is relied on.

| # | Fact | Status |
|---|---|---|
| F-a | A harness-isolated worktree persists across fresh per-phase re-spawns | UNVERIFIED, assumed NO; the Legion therefore makes its own worktrees with **worktree** and does not use harness isolation |
| F-b | Several `Agent` calls in one message run concurrently and the parent waits for all | UNVERIFIED, probe in dry-run D0 |
| F-c | Subagent transcripts of a child whose working directory is a worktree are attributed by `conclave_tools.py spend --repo-path <worktree>` | UNVERIFIED, probe in dry-run D0; fall back to per-wave and total spend |
| F-d | `git -C <path>` for commit, push and pr passes the Gatekeeper | `git_guard.py` parses a leading `-C <dir>`, and `test_git_guard.py` now covers the `git -C` commit and push forms, `gh pr create`, and the kept destructive and identity blocks. Verification inside a real session stays in dry-run Run B (UNVERIFIED until then) |
| F-e | The `gh` JSON field names for comments (used by `claim-check`) | flagged in `docs/P5-dry-run.md`; verify on the first real run |
