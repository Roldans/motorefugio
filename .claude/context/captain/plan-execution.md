# Plan execution (`--plan <issue>`)

Executes a Conclave plan issue item by item. The plan format is `.claude/context/conclave/plan-issue-format.md`;
the Captain never parses the Markdown itself and never edits the plan body.

## Load and verify

1. `gh issue view <n> --json body,labels,state` through **inspect**.
2. The issue must be open and carry the `labels.conclave` label. Otherwise refuse and say why.
3. Pipe the body to `conclave_tools.py tasks --body-file -`.
   - Exit 1: show the violations and refuse.
   - A plan flagged `ceiling-stop` or `rounds-stop` (the `chain` helper reports warning `flagged-plan`) needs
     an explicit yes before anything is driven.
4. Run `queue_tools.py chain` on the result, with `--issue-states` built from the live issue and PR states.

## Q1 for a plan

Q1 also shows:

- the chain table (order, task, base, action);
- one `issue-writer` draft per `issue:new` task (the main thread spawns `issue-writer`); show its `COPILOT-OK:` line per draft; approve `copilot-ok` per draft; a batch yes covers it only for drafts whose `COPILOT-OK:` line was shown;
- the exact sub-issue link list (`parent -> child`, with the `gh api` commands).

In semi-unattended mode a plan containing any `issue:new` task is refused: issue creation is never allowed
there, and the Q1 batch yes does not satisfy it. Tell the King to create those issues in a live,
non-semi-unattended session first (or run the plan supervised), then start a fresh run. The rest of this
section describes the supervised path.

One batch yes covers exactly those texts. Issue creation and linking still pass **confirmation-relay** each
time (each text in a file outside the repo, shown with its `sha256`, posted with `body-file` and the `sha256`: dev-flow section 15): the batch of exact texts shown once is the same precedent as the execution log. In supervised mode Class A for
creation is satisfied because the King saw the full text. Created issue numbers are fed back with
`queue_tools.py state-advance --set-issue`.

## Linking children

Use **relationships** sub-issues, with the plan issue as the parent. The **issue** operation cannot edit a
body, so the plan's `## Children` section is not updated. The retro roll-up discovers children by union
(task list, sub-issues, comments), so the links are enough.

## Execution

- Steps run in `chain` order, each as a normal item of the loop (`queue-loop.md`).
- A step with `action: skip-closed` or `skip-has-pr` is recorded as `skipped`.
- A step whose base is `stack` creates its branch from the parent step's pushed branch. The conductor passes
  that base explicitly to **branch** (the parent branch is pushed because CHECKPOINT 3 already happened).
- A stacked PR targets the parent branch: **pr** with `--base <parent branch>`. Never `Closes`, because the
  target is not the default branch.
- A step whose base is `wait` is parked with the reason `needs merge of <tasks>`. The King merges and resumes.
- Investigate tasks produce no branch and never act as a stack parent.

## Milestone comments

Class `milestone`, on the plan issue, through **dev-log**: one per task event (`PR opened`, `skipped`,
`parked`) and one at the end. Facts only, from this session's evidence.

## After the run

Hand-off: the King merges. Retargeting a stacked PR after its parent merges is manual guidance only (the
**rebase** operation and `gh pr edit --base`, each with its own yes); it is out of scope for the Captain.
Then `/retrospective #<plan>` (Conclave mode) after the children merge.
