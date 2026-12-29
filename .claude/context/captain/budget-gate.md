# Budget gate

The Captain reuses the Conclave spend machinery and adds one pure decision subcommand. Nothing here
reimplements ceiling or gate arithmetic.

## Allowance semantics

`budget.allowance_usd` is the King's acceptance for one run, with the same meaning as for a Conclave run. A
null allowance means the run is bounded only by `captain.max_issues` and the wait caps; the Captain says so in
plain words and never treats it as unlimited. The Captain never reads the key itself: the ceiling comes from
`conclave_tools.py ceiling [--override-usd X]` unchanged (a hard ceiling, or `none`). `--cap-usd` at the
command line is passed as `--override-usd` and can only lower the ceiling.

## Commands

| Command | Use |
|---|---|
| `conclave_tools.py ceiling` | the hard ceiling or `none` (reused unchanged) |
| `conclave_tools.py spend --since <started_at>` | measured spend since the run started (reused unchanged) |
| `queue_tools.py drive-gate` | the stop, ask or continue decision (wraps the Conclave decision) |

`state-init` sets the run's frozen ceiling: an omitted or `none` `--ceiling-usd` adopts the config ceiling when
one exists, and a value above it exits 2 (it can only lower). The pre-drive gate runs before state exists, so it
uses the argv form (`--ceiling-usd`, `--max-issues`); after `state-init` every call passes `--run-id R`.

## Gate points

Before the first issue (`--phase pre`), before each issue (`--phase issue`), before each repoll cycle
(`--phase repoll`), and before resuming a parked item. Exit 0 continues, exit 5 stops, exit 6 asks (spend
cannot be measured). The `rounds` reason of the Conclave decision is reported as `queue-cap`.

## Honest limits

- Overshoot within one issue is possible: cost is observed between issues, not during one.
- The projected rule uses the costliest issue so far as the estimate for the next.
- A parallel session inflates measured spend, which errs toward stopping early.
- An unpriced model gives an unknown total, which is an ask (exit 6), not a pass.
- `spend` can report `usd: null` when no transcripts match, a model is unpriced, or `--repo-path` does not cover the
  work. The Captain is serial in the main tree and `spend` defaults to the cwd; pass `--repo-path <repo root>`
  only when running elsewhere (worktree paths are a Legion concern: `.claude/context/legion/budget-and-caps.md`).
  Until then the run shows "spend unmeasured", never an invented figure; a run with some issues unmeasured shows
  `spend_status: partial` and lists them in `unmeasured_items`.

## Ceiling-stop path

The Captain starts no new issue and spawns nothing more. For the in-flight issue it stops at the next safe
boundary: it never abandons a half-verified diff silently. It reports what is done and what is not, offers the
roll-up, and offers discard or a FRESH run with an allowance edited by hand in config. The cap is never raised
inside a run. The run status `ceiling-stop` is terminal and never resumable.

## Replacement point

A later economy module may take over `spend` if it emits the same JSON; this is the same replacement point as
in `.claude/context/conclave/budget-measurement.md`.
