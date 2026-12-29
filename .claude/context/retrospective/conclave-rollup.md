# Conclave roll-up

Applies when the retro issue is a Conclave plan issue: it carries the label named by the `labels.conclave`
config key (read it with `python .claude/scripts/config_resolver.py --get labels.conclave`). The King can
confirm or refuse Conclave mode at R1 (orchestrated: the `conclave-rollup` RETRO-CALL field).

## When declined

If the King declines the roll-up at R1 (or `conclave-rollup: no` is passed), run a NORMAL retro on the plan
issue: no `### Conclave roll-up` section, lint WITHOUT `--conclave`, no child discovery, no `child-merged`
items and no per-child retro follow-ups. Add the Session notes bullet `- [issue] Conclave roll-up declined at
R1`. The plan issue has no PR, so the normal rule applies: the retro never closes it and reports "ready to
close manually".

## Forward contract

A Conclave plan issue keeps a task list of its children in the body, one per line: `- [ ] #<n>`. The Conclave
phase now produces this under the `## Children` heading (format: `.claude/context/conclave/plan-issue-format.md`),
and the roll-up depends on it. Only `## Children` has checkbox lines. These child task-list lines are
excluded from `criteria-done`.

## Child discovery

Union of all of these, de-duplicated by issue number (read-only, through `git-manager` **inspect** or
**relationships**):

1. Task-list references (`- [ ] #12`, `- [x] #12`) in the parent body.
2. Sub-issues: `gh api repos/{owner}/{repo}/issues/<n>/sub_issues` (GET).
3. Dependencies: `Blocked by #<m>` comments, and the dependencies GET where available.
4. PRs referencing each child, from the sweep's PR search.

If no children are found, say so and fall back to a normal retro.

## Per-child facts

For each child: issue state; linked PR number, state, base and head; review decision; check conclusion;
changed files (`gh pr view <p> --json files`); priority label; blocked-by list; and the latest retro status
found by `retro_tools.py pending` on the child's comments (`none` if no retro).

## Roll-up section

`### Conclave roll-up` holds a table, then the merge order:

| Child | PR | State | Checks | Review | Retro |
|---|---|---|---|---|---|

Merge order comes from `retro_tools.py order` (input: the child list as JSON, from a file via `--children
<file>` or stdin via `--children -`). It orders by blocked-by and stacked PRs (a PR whose base is another
PR's head merges after it), tie-broken by priority P0 to P3 then PR number. Print its `why` per entry and
surface every warning (file overlap, closed-unmerged PR, missing PR). Exit 4 means a dependency cycle:
report it and stop the roll-up for the King.

### `order` input fields

A bare JSON list, or an object `{"children": [...]}`. One object per child:

| Field | Meaning |
|---|---|
| `issue` | Child issue number |
| `pr` | The child's PR number (absent or null when none) |
| `state` | PR state: `open`, `closed` or `merged`, any case (gh returns uppercase) |
| `base` | PR base branch |
| `head` | PR head branch |
| `priority` | Priority label name, `P0` to `P3` |
| `blocked_by` | List of issue numbers this child is blocked by |
| `files` | List of changed file paths, from `gh pr view --json files` |

## Parent Pending

- One HARD `child-merged:<n>` per child that is not done. `child-merged:<issue>` holds when the child issue
  is CLOSED and its PR(s) are MERGED.
- One SOFT `follow-up` item "run retrospective on #<n>" per child with no retro.
- The parent retro does not re-run child retros and does not edit them.

## Parent closure

The parent has no PR. It is eligible for closure only if every child issue is CLOSED, every child PR is
MERGED (re-verified now via **inspect**), and no HARD item is unchecked. Closure goes through
**post-merge-closure**, which takes the parent issue and, for the parent, lists the child PRs instead of one
PR, and only with the King's separate yes. The rule "an issue with no PR is never closed by retro" applies to
non-Conclave issues only.
