# Merge and cleanup

The wrap-up of Phase 3 of the `legion` skill. The Legion never merges: a human merges, and the Gatekeeper blocks
`gh pr merge`.

## Roll-up table

One row per child: issue, status (`pr-open`, `failed`, `halted`, `deferred`, `skipped`), PR number, branch by
full ref, worktree path, spend (per child only if attribution was verified, else per wave and total), and the
reason for any non-success. Children halted to unblock a `ceiling-stop` or `stopped` run are listed with
their `--reason`: a terminal run rejects child changes, so every in-flight child is advanced to `halted`
BEFORE the run status advances. At wrap-up the run goes `state-advance --run-id R --to complete`, legal only
when every child is terminal or `halted`. Every value comes from a re-read of the state file and live commands in this
session, not from memory.

## Merge guidance

- Write the PR children to a file and run `python .claude/scripts/retro_tools.py order --children <file>`
  through **inspect**; present the order it prints. Fields are documented in
  `.claude/context/retrospective/conclave-rollup.md`.
- Every branch is named by its full ref.
- Under `--chain`, each stacked PR targets its parent's branch. List the retarget guidance in one line per
  pair: after the parent merges, retarget the child PR to the base branch (or let GitHub do so when the head
  branch is deleted on merge), then rebase if needed through **rebase** on the King's instruction. The Legion
  does none of it.
- Deferred children (`needs-merge:#m`, conflict, unknown plan) are listed with the exact follow-up: run
  `/legion <issue>` again, or `/task #<n>`, after the blocker merges.

## Gated worktree cleanup

For each worktree the Legion created, after the King says so:

1. Ask for an own yes per worktree, naming its path and branch.
2. **worktree** teardown only: the worktree must be clean and the branch pushed, else STOP and report what
   would be lost. Never `--force`, never `rm -rf`.
3. A merged branch may then go through **cleanup**, again on its own yes.

A worktree whose child is not at `pr-open` is left in place and listed with the one command for the King to
run. Nothing is cleaned up on the King's silence.

## Claim release

Offer to release the claim on every issue the Legion claimed that did not reach a PR (and, if the King wants,
the rest), through **assign-grab** with the release text. Each release needs the King's own yes.

## Retros

No retro runs in-run. Hand off `/retrospective #<n>` per child with `caller: legion`; each is its own session
and its own yes.

## Never

- No merge, no auto-merge, no close, no branch deletion, no forced removal.
- No cleanup in any unattended form: there is no semi-unattended Legion, and
  `.claude/context/captain/semi-unattended.md` classifies `worktree` and `cleanup` as prohibited there.
