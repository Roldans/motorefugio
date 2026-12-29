---
name: dev-flow
description: >-
  Operating contract for the checkpoint-gated development flow (intake, plan, implement, verify,
  review, finalize, PR) shared by dev-guru, planner, implementer, reviewer and git-manager. Use when
  running /task, /plan, /review or /pr-feedback, or any multi-phase issue-to-PR work.
---

# dev-flow

The contract every agent in the dev flow shares. Repo-specific rules (build, test, style, branch and
commit conventions) live in the target repo's own `CLAUDE.md` and **override** anything here. Values such
as branch and commit templates, protected branches and the AI attribution come from
`kingdom.config.json` via `python .claude/scripts/config_resolver.py --get <key>`, never from prose.

## 1. Phases

```
intake -> plan -> [CHECKPOINT 1] -> branch -> implement -> verify -> review -> [CHECKPOINT 2]
       -> finalize -> [CHECKPOINT 3] -> commit/push/PR
```

| Phase | Who | Output |
|---|---|---|
| Intake | `git-manager` **resolve** and **inspect** (`gh issue view`) | repo identity, base branch, clean/dirty tree, issue text |
| Plan | `planner` (optionally `codebase-sme` first) | plan, `COMPLEXITY`, acceptance criteria, open questions |
| CHECKPOINT 1 | conductor | user answers questions and approves the plan |
| Branch | `git-manager` **branch** | feature branch from the up-to-date base |
| Implement | `implementer` (and engineers) | code + tests, delegation manifest |
| Verify | conductor, re-runs via `git-manager` **inspect** (section 7) | confirmed diff, test results, counts |
| Review | fresh `reviewer` | findings by severity (section 10) |
| CHECKPOINT 2 | conductor | user accepts/rejects findings; fixes loop back to Implement |
| Finalize | conductor drafts, `git-manager` executes | commit message(s), PR title and body |
| CHECKPOINT 3 | conductor | clear yes on exact commit and PR text |
| Commit/PR | `git-manager` **commit**, **inspect** (re-verify), **push**, **pr** | PR URL |

After the PR: remind the user that a human merges, and that an issue is closed manually after a merge into
a non-default branch (GitHub only auto-closes from the default branch).

## 2. Conductor in the main thread

The main-thread session is the conductor. It is either the session itself following this skill, or the
session having adopted `dev-guru`. Either way:

- **Every `[CHECKPOINT]` is plain chat in the main thread.** Never delegated, never hidden inside a file
  or widget. Present the payload, ask the user, wait for a clear answer.
- Explain every checkpoint in everyday language: state exactly what the user is deciding, what a yes
  authorizes next, and what happens on no or amend. Expand internal labels the first time they appear;
  never rely on a label such as "claim", "gate" or "finalize" to explain the action.
- The conductor orchestrates and judges; it does not write code or run git/`gh`. Mechanics go to
  `git-manager` (including re-running the build, tests or validator through **inspect**); code goes to
  `implementer`.
- Every repo fact (branch, remote, default branch, test counts) comes from a child's output or a command
  result in this session, not from memory or from an earlier session.
- Approvals are per action and per session. A yes to the plan is not a yes to push.
- Step 0 auth check of `/review`, `/plan`, `/task`, `/legion`: `.claude/context/dev-flow/auth-preflight.md`.

## 3. Returned-checkpoint contract

A spawned `dev-guru` (or any spawned orchestrator) has no `AskUserQuestion` and no way to reach the user.
Therefore:

1. On reaching a `[CHECKPOINT]`, it composes the **complete payload**: what to decide, the plan or
   findings or proposed text, open questions each with a recommended default, and the exact resume
   input it needs back.
2. It returns that payload under the `## Agent report` trailer with `status: needs-input` and **STOPS**.
   It never waits, polls, or proceeds on an assumed answer.
3. The caller (the main thread) shows the payload to the user, collects the answer, and re-spawns the
   orchestrator **fresh** with the answer and the state so far (branch, approved plan, prior results).
   Do not rely on resuming a previous spawn unless the runtime demonstrably exposes a resume tool.

Checkpoint delivery is a separate constraint from spawn depth: even a spawned orchestrator that can
spawn children still cannot ask the user.

## 4. Synchronous child-spawn

A parent that spawns a child waits for that child's result **inline** before doing anything that depends
on it. It never reports "in progress", never proceeds on a guess, never backgrounds a child whose result
gates the next phase. If a child returns `blocked` or `needs-input`, the parent re-spawns with what is
missing or surfaces the question; it never invents the child's result.

Every Agent spawn passes `run_in_background: false` explicitly. Current Claude Code runs Agent spawns in the
background unless told otherwise; a background spawn returns before the child finishes and breaks this rule.
This holds for each spawn in a same-message batch. If the Agent tool does not expose that parameter, omit it (a
schema with `additionalProperties: false` rejects unknown parameters) and still wait for the child's result
before the next dependent step.

Independent children (for example backend and frontend work with no shared files) may be spawned in the
same message, but the parent still waits for all of them before the next phase.

## 5. Complexity routing and acceptance criteria

`planner` ends its plan with:

```
COMPLEXITY: low | medium | high
```

and an **Acceptance criteria** checklist, each item observable and testable. The implementer routes by it:

| COMPLEXITY | Meaning | Routing |
|---|---|---|
| `low` | One small area, no new interfaces, mechanical edit or doc change | Implement inline (or one engineer); run build and tests |
| `medium` | Several files in one layer, or a new test surface | One engineer per layer touched plus `test-engineer` |
| `high` | Cross-layer, public interface, migration, security boundary, or unclear blast radius | Engineers per layer, `test-engineer`, `manual-test-engineer`, `docs-engineer` if docs change; conductor may add `codebase-sme` first |

Examples: a new public function in an existing module is `low` unless it branches beyond a guard clause
(then `medium`); a typo or comment fix is `low`; a new endpoint plus its tests in one service is `medium`;
a schema migration, an auth change, or a change spanning API and UI is `high`.

Tests written alongside a change do not by themselves raise complexity. At `low` with one engineer,
`test-engineer` is optional.

A **layer** is a backend/frontend split. If the repo has none, use the closest single engineer for the
code and `test-engineer` for tests. `manual-test-engineer` runs only for `high`.

If the planner's rating looks wrong once the code is open, the implementer reports the discrepancy in its
delegation manifest and routes by what it finds, never silently lower. The conductor can override the
rating at CHECKPOINT 1.

## 6. Delegation manifest and the runtime depth gate

### Delegation manifest

The `implementer` ends its report with a manifest the conductor must see:

```
## Delegation manifest
depth-gate: available | version-gated | observed-unavailable
complexity: <low|medium|high> (as planned | adjusted: <why>)
spawned: <engineer>: <scope> -> <status>, ...
inline: <work done by the implementer itself and why no engineer>
```

An empty `spawned:` list is valid only with an `inline:` reason (specific, for `medium`/`high`). A
manifest that claims engineers were spawned that left no trace in the diff is a verify-phase red flag
(section 7).

### Three-state depth gate

Nested delegation (implementer to engineers) is a **runtime capability**, not a version number.

| State | Condition | Routing |
|---|---|---|
| available | The `Agent` tool is present in the implementer's **own tool list** at runtime | Delegate to engineers per section 5 |
| version-gated | The runtime is known to be too old to nest | Flat fallback |
| observed-unavailable | The tool is **not** in the child's own tool list despite the runtime version | Flat fallback |

Rule: **verify the `Agent` tool is in your own tool list before relying on nested delegation. Never infer
availability from a version string.** A frontmatter `tools:` grant is a request, not proof.

### Flat fallback

When nesting is unavailable the `implementer` does the inline work it can, then returns `needs-input`
with a block the conductor acts on:

```
engineer-spawns:
- engineer: <name> | slice: <files and scope> | order: <1..n>
```

The conductor issues those spawns directly as siblings, **without asking the user** (it asks only genuine
questions), in this order: engineers (per layer), then `test-engineer`, then `docs-engineer` if docs
change, then `manual-test-engineer` (only for `high`). It feeds each result back to the implementer (a
fresh spawn with the state so far) and **owns completing the manifest** (`spawned:` filled from the real
trailers, `depth-gate: version-gated` or `observed-unavailable`). Phases and checkpoints do not change;
only who issues the spawn does. The same applies to a spawned `dev-guru` that cannot nest or lacks an
engineer in its grant: it returns `needs-input` listing the spawns for the main thread. The fallback is a
degraded path, not a second workflow.

If the implementer has no pending inline work after the engineer spawns, skip the re-spawn: the
conductor composes the manifest itself and goes to verify.

Engineers named here (`backend-engineer`, `frontend-engineer`, `test-engineer`, `manual-test-engineer`,
`docs-engineer`) are optional squad members. If one does not exist in the repo yet, the implementer does
that work inline and records it under `inline:`.

## 7. Verify-before-trust

Between Implement and Review the conductor **re-verifies** what the implementer claims. It does not run
commands itself: it asks `git-manager` **inspect** to run them (the repo's build and test commands and,
only when instruction files changed, `python .claude/scripts/validate.py`) and report real output.

- The diff exists and touches the files the report lists (`git status`, `git diff --stat <base>` covers
  committed plus uncommitted changes; check untracked files via status). Claimed files that are absent, or
  changed files not listed, are findings.
- `git diff --check` is clean and `git ls-files --eol <changed paths>` shows no unexpected line-ending change.
- `git diff --stat` line counts are proportionate to the change. Whole-file rewrites or churn far beyond
  the described edit (line endings, reformatting) are findings.
- The build and tests pass **when run again now**, not "as reported".
- Reported counts (tests run, passed, added) match the fresh output.
- Every acceptance criterion is mapped to evidence (a test, a command output, a diff hunk).
- Package names, versions, flags and paths introduced by the change actually exist.
- Checks: one per call, `not finished` is no pass: `.claude/context/dev-flow/verify-checks.md`.
- An invalid depth-gate value, or a `medium`/`high` manifest with no spawns and no `inline:` reason, is a
  red flag: re-spawn the implementer if the gate is `available`; else complete the manifest (flat
  fallback, section 6).

Show the user the **verified** facts and say which were re-run and which were taken from the report. A
mismatch is reported as a mismatch; the conductor does not smooth it over.

## 8. Test-count baseline provenance and post-commit re-verification

A test count is only meaningful against a baseline.

- **Baseline owner:** the conductor. After CHECKPOINT 1 and before the `implementer` is spawned, at the branch tip, it runs the planner's
  baseline command through `git-manager` **inspect** and records `<N> tests, from <command>, at <commit sha>, on <branch>`.
  It passes that to the `implementer`, which does not retake it. A baseline taken from a different branch,
  an old CI run, or memory is labelled `unverified`.
- After implementation, report `<N> -> <M>` with the same command. A drop in count is a finding even if
  everything passes; skipped or newly ignored tests are listed.
- **Post-commit re-verification:** after `git-manager` **commit** (and again before the PR is opened if
  anything was rebased), the conductor has **inspect** re-run the build and tests on the committed tree
  and confirms the count still matches. If it fails: **stop, report, and do NOT push.**
- If the repo has no test runner, say so explicitly and fall back to the plan's manual checks; never
  report a count that was not produced.

## 9. Nothing-to-commit guard

Before proposing a commit at CHECKPOINT 3, the conductor confirms there is something to commit: a fresh
`git status --porcelain` and `git diff --stat` via `git-manager` show real changes **inside the approved
scope**. If the tree is clean, stop and report: a clean tree after a "completed" implementation means the
implementer did nothing or the work landed elsewhere (wrong branch, wrong worktree). Do not create an empty
commit and do not open a PR with no diff. If the changes include files outside the plan's scope (secrets,
`.env`, generated artifacts, unrelated edits), list them and exclude them from the commit paths.

**CHECKPOINT 3 payload** and the commit-message, PR-target and no-remote rules (closing keywords, `{type}`, `Closes #<n>`): `.claude/context/dev-flow/checkpoint-3.md`.

## 10. Severity guide

The `reviewer` classifies each finding; the conductor does not inflate or deflate it.

| Severity | Definition | Blocks? |
|---|---|---|
| blocker | Wrong behaviour, data loss, security hole, broken build or test, violated acceptance criterion | Yes |
| major | Likely defect or missing error path with a concrete failing scenario; absent tests for a risky path | Yes unless the user overrides |
| minor | Real but low-impact issue, readability that risks misuse | No; fix if cheap |
| nit | Style, naming, preference | No; backlog |
| uncertain | Reviewer could not verify | No; verify before acting |

**Block only on correctness or safety.** Refactors and future work go to the backlog, not into this PR.
The `reviewer` is read-only and runs no mutation checks; it lists them as `uncertain` suggested checks. The
conductor reports them to the King and does not run them. No operation creates a throwaway copy of the branch
under review with its uncommitted changes, so running one is a separate step the King approves, outside the repo
working tree. `readonly_guard.py` filters their Bash through an agent-scoped hook (partial; defence in depth, not a sandbox; observed working once (2026-12-28); plugin support UNVERIFIED), so the contract still binds.
After fixes, spawn a **fresh** `reviewer`; never resume the previous one. The round cap (3), the "Residual
risks" and "Overrides" lists and `uncertain` handling are in `.claude/context/dev-flow/review-rounds.md`.

## 11. Incremental variant

`/task` without an issue number continues on the **current branch** and skips branch creation and issue
parsing. Intake becomes: `git-manager` **resolve** (branch, base, dirty/clean), confirm the branch is not a
protected branch (`git.protected_branches`) and is the one the user means, capture the free-form task as
the issue text. Then the same plan, implement, verify, review, finalize phases and checkpoints run, with
these differences:

- Skip **branch**. If an open PR already exists for the branch, finalize adds commits and pushes; it does
  not open a second PR unless the user asks. Review rounds: `.claude/context/dev-flow/review-rounds.md`.
- The baseline (section 8) is taken by the conductor after CHECKPOINT 1, before the implementer spawn, at the branch tip.
- If the arguments are empty, ask the user for the task text first.
- The issue number is parsed from the branch name with `^[^/]+/(\d+)-`; if it does not match, ask the user
  for the `{issue}` value rather than inventing one. The branch is never renamed.
- The PR target is always asked at CHECKPOINT 3, recommending the resolved default branch.
- If the current branch is a protected branch, stop and ask whether to create a feature branch.

## 12. Review-feedback loop (`/pr-feedback`)

0. Before any agent, `git-manager` **preflight** (`mode: auth-check`) then **inspect**
   `GIT_TERMINAL_PROMPT=0 git ls-remote origin HEAD`. STOP on `auth-failed`, the account `mismatch` or an ls-remote
   failure (`git-identity-differs` and `git-identity-unset` are reported, not a STOP, in this auth
   check): report the output verbatim; the King authenticates in their own terminal and reruns; spawn no
   other agent and change nothing. An unpinned account is reported, not asked. Write steps keep their own
   preflight: the auth check does not satisfy the write preflight.
1. `git-manager` **inspect** fetches the PR and its comments; **bot-review** Poll gets the unresolved threads,
   review bodies and PR comments. Sources, trust and drops (mixed or single-body):
   `.claude/context/dev-flow/pr-feedback-sources.md`. Same batch, a read-only **Resume check**
   (`git-manager` **inspect**; no literal login): nothing to resume is a fresh start; else show the King and do
   only the missing work; "unclear" asks the King (`.claude/commands/pr-feedback.md` step 1). None: stop.
2. The conductor classifies each comment:
   - **fix**: valid, in scope, doable now.
   - **discuss**: ambiguous, a design disagreement, or needs a user decision. The reply asks or proposes.
   - **decline**: out of scope, handled, or incorrect; the reply gives the reason.
3. **[CHECKPOINT]** show the classification table and the draft replies. A yes approves the classification
   and the drafts and lets accepted fixes proceed; nothing is posted until step 5.
4. Approved **fix** items go to `implementer` with the comment text and `file:line`; verify (sections 7,
   8) and a fresh `reviewer` check the new diff (rounds: `.claude/context/dev-flow/review-rounds.md`).
5. **[CHECKPOINT]** confirm commit, push and exact reply text. `git-manager` **commit** (message and brief per `.claude/context/dev-flow/checkpoint-3.md`: the config `git.attribution` lines, verbatim), **push** and **reply**
   per thread, plus one `TARGET pr` summary for body rows (single-body or mixed); each posting call carries
   `approved: yes`, the user's own words, a statement that the text is unchanged since shown, and the `body-file` path(s) and `sha256`
   written before the checkpoint (section 15). Never resolve a thread opened by the human reviewer
   without the user's go.
6. New commits meanwhile: **rebase** only on instruction; on conflict `git-manager` stops and reports, and
   resolution is implementer work, checkpointed.
7. Delegation: the conductor drafts no reply and edits no code, in any mode, including headless or any
   unattended mode: comment-writer drafts the replies, implementer makes the fixes, a fresh reviewer does the
   review, and git-manager does every git/gh operation (commit, push, reply). Classification and the
   checkpoints are the conductor's own. Headless or unattended mode skips no CHECKPOINT: without the King's
   yes the conductor stops and reports. Exception: when implementer returns `needs-input` with an
   `engineer-spawns:` block, the conductor issues those spawns itself without asking the user (section 6,
   flat fallback), feeds the results back to implementer, and the engineers get their own rows in the final
   report. Stop if an agent cannot be spawned. The final report names the agent for each step (step, agent,
   outcome; `conductor` for classification and checkpoints); a step not run says skipped (reason), and any
   stop, including at step 0 or a failed spawn, still ends with that report.

## 13. Repo identity from artifacts

Which repo, owner, default branch and remote you are working in is read from **artifacts in this session**:
`git rev-parse --show-toplevel`, `git remote get-url origin`, `gh repo view --json nameWithOwner,defaultBranchRef`,
and the `repo.*` config keys when set. Not from memory, not from a path you remember, not from the last
project. Pass the resolved identity to every child that needs it. Before any `gh` write, confirm
`gh auth status` shows the intended account and, before any commit, that the effective git identity matches
`git.identity` when configured. If artifacts disagree (remote differs from the config slug, detached HEAD,
wrong worktree), stop and ask.

## 14. Merge conflicts and content edits

Resolving a conflict, or any edit to code or instruction files (`.claude/`, `CLAUDE.md`, config), is
development work. It goes through the implementer and review, never through `git-manager` or the
conductor directly. `git-manager` stops and reports a conflict; it does not edit files.

Instruction files are code: a change to an agent, command or skill must keep every referenced agent,
command, skill, phase and operation name resolvable. Run `python .claude/scripts/validate.py` before the
review and report its real output.

## 15. External writes

Issues, comments, PRs and pushes are external writes. Write the exact text first to a file outside the repo
(Write tool to a temp path, or `mktemp` with a quoted heredoc; a `title-file` for a title), then show its
content as read back from the file (a Read, not re-typed) with its absolute path, its `sha256` and the target. A clear yes covers that
exact file. Pass `git-manager` that path as `body-file: <path>` (and `title-file: <path>`) with its `sha256` of the file bytes (`sha256sum "<path>"`, or the python hashlib line in `confirmation-relay`),
stating it is approved; never re-type or re-write it after the yes. If the text changes, write a new file
and ask again. `git-manager` re-hashes the file (a different hash is pass 1), reads the
published text back and reports `match`, `differs` or `unverified` (see `confirmation-relay`); on `differs` or
`unverified` the conductor stops and asks the King. No unattended or overnight loops; no auto-merge, ever.

## 16. Agent report trailer

Every agent in the flow ends with the trailer from `CLAUDE.md`:

```
## Agent report
agent: <name> | status: done|blocked|needs-input | summary: <one line>
```

The trailer is the primary signal. A missing optional first-line announcement is never a reason to
re-spawn; a missing or malformed trailer is.

When `packs.agents_shepherd` is `true`, apply the `agents-shepherd` skill (`.claude/skills/agents-shepherd/SKILL.md`)
to every agent return in the flow. Read the key once per run, through **inspect**, with
`python .claude/scripts/config_resolver.py --get packs.agents_shepherd`; anything but the exact output `true` means
the shepherd is off and this paragraph is skipped. Captain and Legion follow this skill per issue, so they inherit
the shepherd with no change of their own.

## 17. Command map

| Command | Uses |
|---|---|
| `/task #<n>` | Full flow, sections 1 to 10 |
| `/task <description>` (no issue) | Incremental variant, section 11 |
| `/plan` | Intake and Plan with CHECKPOINT 1 only; no code, no git changes |
| `/review` | Review of the current branch with severity guide; no edits |
| `/pr-feedback` | Review-feedback loop, section 12 |
| `/captain` | Queue driver: follows sections 1 to 10 per issue, serially; see the `captain` skill |
| `/queue` | Alias of `/captain` |
| `/legion` | Parallel fan-out in waves, one worktree per child; each child follows sections 1 to 10; see the `legion` skill |
| `/recon` | Optional pack `repo-recon`: read-only recon of the repo's build, test and run recipe; refuses unless `packs.repo_recon` is `true`; see the `repo-recon` skill |
| `/migrate #<n>` | Optional pack `multi-repo-migration`: read-only sequencing of a migration plan issue; refuses unless `packs.multi_repo_migration` is `true`; see the `multi-repo-migration` skill |
| `/standup` | Optional pack `daily-digest`: on-demand digest of the King's own activity, printed in chat; refuses unless `packs.daily_digest` is `true`; see the `daily-digest` skill |

## 18. Legion children: main-thread-held checkpoints, CHILD-STATE block, no external writes

When the `legion` skill runs several issues in parallel, each child is a `dev-guru` spawn per phase in the
returned-checkpoint mode of section 3:

- The conductor (main thread) holds EVERY checkpoint for every child. A child composes its payload, returns
  `needs-input` and stops; it never asks the King.
- The CHILD-STATE block, the no-external-write rule, worktree confinement and verify per child: `.claude/context/dev-flow/legion-children.md`.
