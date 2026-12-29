# Headless mechanism (contract only)

`legion.mechanism` accepts `agent` (default) or `headless`. In this release ONLY `agent` is supported. A
`headless` mechanism would run each child as its own non-interactive harness process, one per worktree. It is
documented here as a contract so a later release has a fixed target; the skill refuses it now.

## Refusal in this release

- `legion_plan.py parse-args` prints `mechanism` and `mechanism_supported`; `mechanism_supported` is false for
  `headless`, and the Legion refuses and stops at Phase 0 step 1.
- No git-manager operation runs a headless harness process, and none will be added by the Legion.
- A headless child cannot return a checkpoint: it has no channel to the King. That alone breaks the rule that
  every checkpoint is held by the conductor, so it cannot be bolted on without a new contract.

## What a future headless mechanism would have to guarantee

1. Every checkpoint still reaches the King in the main thread; a child that reaches one must exit with the
   complete payload and be re-launched fresh with a CHILD-STATE block.
2. Children make no external write, and `confine-check` runs after every child exit.
3. A spend cap per child enforced by the launcher before launch, since no in-flight check is possible.
4. No scheduler, loop or background wrapper: the launch is human-initiated and the conductor waits.
5. Its own dry-run in `docs/` and its own validator rules, added in the release that supports it.

Until all five exist and are verified, `headless` stays refused.
