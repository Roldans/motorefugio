# assign-grab

Claim an issue: assign the authenticated user and leave a "grab" comment. A record-only system comment
(CLAUDE.md): the conductor composes the text.

## Inputs
Issue number and the exact comment text (conductor-composed and approved). Suggested shape: the `claim`
marker line (`<!-- kingdom-claim v1 run=<id> by=<captain|legion> at=<ISO Z> -->`) followed by `Grabbing this.`
(or `Grabbing this; branch <name>.`), rendered by `python .claude/scripts/queue_tools.py render --class claim`.

## Steps
1. **preflight**.
2. `gh issue view <n> --json state,assignees,title`. If closed, or assigned to someone other than the
   active account, STOP and report who holds it.
3. **confirmation-relay** the comment text BEFORE assigning (pass 1 returns the payload; assign only in pass 2).
4. `gh issue edit <n> --add-assignee @me`.
5. `gh issue comment <n> --body-file <f>` with the approved text (or the supplied `body-file`; verify per **confirmation-relay**).
6. `gh issue view <n> --json assignees` to confirm; report the comment URL.
7. Re-read the issue comments (`gh issue view <n> --json comments`) and run
   `python .claude/scripts/queue_tools.py claim-check --comments - --run-id <id> --by <captain|legion>`;
   report `mine` or `lost` (any other status is reported as is).

## Output
Assignee login, comment URL.

## Failure handling
- Already assigned to self: skip step 4, still post the comment only if asked.
- Permission error on assignment: report verbatim; do not post the comment alone without saying so.

## Never
- Never reassign or unassign another person (`--remove-assignee` on someone else).
- Never grab a closed issue or several issues in one call; one issue per invocation.
- Never edit or compose the comment text; never assign before the text is approved.
