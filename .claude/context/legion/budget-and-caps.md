# Budget and caps

The Legion reuses the Conclave spend machinery and the queue gate arithmetic; nothing here reimplements ceiling
or gate maths.

## Config keys

| Key | Default | Rule |
|---|---|---|
| `legion.mechanism` | `agent` | `agent` or `headless` (headless is refused at run time) |
| `legion.wave_size` | 3 | 1 to 5 |
| `legion.max_issues` | 6 | 1 to 12 |
| `legion.child_cap_usd` | null | null, or a number above 0 (a bool is rejected) |
| `legion.wave_cap_usd` | null | null, or a number above 0 |

The same five keys appear in the CLAUDE.md configuration table, in `kingdom.config.json`, in the validator's
schema and here. `budget.allowance_usd` and `budget.ceiling_pct` give the total ceiling through
`conclave_tools.py ceiling [--override-usd X]`; the Legion never reads them itself.

## Caps can only lower

Every cap flag (`--max-issues`, `--wave-size`, `--cap-usd`, `--child-cap-usd`, `--wave-cap-usd`) can only LOWER
the configured value; a larger value exits 2. `state-init` freezes the caps with `caps_hash`; `gate` reads the
caps from that verified state, and an argv cap may only lower them. No call path raises a cap inside a run.
Raising a cap means editing config by hand and starting a FRESH run.

## Mandatory bounds

- `max_issues` and `wave_size` are always capped (config defaults apply when no flag is given).
- Enumerating (no named ids) requires a hard USD bound: a budget ceiling from config or `--cap-usd`. A null
  allowance and no `--cap-usd` exits 7 with reason `no-budget-cap` at `parse-args`, and again at `state-init
  --enumerate` when the resulting ceiling is null (so a conductor that forgets `--ceiling-usd` cannot arm an
  enumerated run without a bound).
- Named ids are allowed without a USD bound. The Legion says so plainly at the selection checkpoint: "no
  dollar cap for named issues; work is limited by the issue and wave counts". A null allowance is never
  described as unlimited.

## Gate points and scopes

| Scope | Command | When |
|---|---|---|
| pre-run (argv) | `queue_tools.py drive-gate --phase pre --ceiling-usd X --max-issues N --spent-usd S --started 0` | ONLY before state exists |
| `total` | `legion_plan.py gate --run-id R --scope total --spent-usd S_total` | ONCE at each wave start (not before each spawn batch) |
| `wave` | `legion_plan.py gate --run-id R --scope wave --wave N --spent-usd S_wave` | before each spawn batch of that wave |
| `child` | `legion_plan.py gate --run-id R --scope child --child N --spent-usd S_child` | between a child's phases |

Order: argv gate, then `state-init` immediately after the selection go, then only `gate --run-id`. Exit 0
continues (`go`), exit 5 stops, exit 6 asks (spend cannot be measured, or an unpriced model). The `total` scope
delegates to `queue_tools.gate_decision("wave", ...)`; the projected-cost rule is `max(costs) * K` for the K
next children. Its `started` count (the `max_issues` cap) is the children that started in waves EARLIER than the
wave being gated (the first wave that is not `done`); the current wave's own claimed or in-flight children are not
counted, so the gate never trips `queue-cap` mid-wave or on a resume. A genuine cap is an earlier-waves count that
has reached `max_issues` (for example after `--max-issues` lowered it).

## Measuring spend

Each gate scope takes its OWN `--spent-usd` figure, always from `conclave_tools.py spend --since <T> --repo-path
<P> ...`; never pass cumulative run spend to the `wave` or `child` scope.

| Figure | `--since` | `--repo-path` |
|---|---|---|
| total (`S_total`) | the state's `started_at` | the repo path and every worktree of the run |
| wave (`S_wave`) | that wave's `started_at` in the state (set when `--wave-status active` first ran, at the start of the wave's gate step) | the repo path and that wave's worktrees only |
| child (`S_child`) | that child's `started_at` in the state (set by its first `--to claimed`) | that child's worktree path only |

Read `started_at` from `legion_plan.py state-show --run-id R`. It is stamped once, so a resume keeps the original
window.

Every `gate` form carries `--spent-usd` (a number, or `unknown` when it cannot be measured, which is an ask).
`gate --scope total` uses `started_at`, so the total is per run, including across a resume. Whether the transcript tooling attributes a
worktree child's subagent transcripts to its worktree path is UNVERIFIED (probe F-c in `docs/P6-dry-run.md`);
until it is verified, per-wave and total figures are the honest ones, and the report says so.

## Honest limits

- Caps are checked between spawns and phases, not mid-spawn. Overshoot within one spawn is possible, and it
  grows with `wave_size` because the children of a wave run in parallel.
- The projected rule uses the costliest figure so far as the estimate for each next child.
- A parallel session (another Legion, a Captain, anything else) inflates measured spend, which errs toward
  stopping early.
- An unpriced model gives an unknown total, which is an ask (exit 6), not a pass.

## Stop paths

- Total ceiling reached: first advance every in-flight child to `halted --reason` (a terminal run rejects child
  changes), then `state-advance --run-id R --to ceiling-stop`, terminal. No new spawn; in-flight children stop at the next safe
  boundary; the Legion reports done and not done, offers the roll-up, and offers discard or a FRESH run with an
  allowance edited by hand in config.
- Wave cap reached: that wave halts (`state-advance --run-id R --wave N --wave-status halted`), in-flight
  children keep their status, and the run goes `state-advance --run-id R --to wave-stop` then `--to paused`.
  Resume with the SAME caps only.
- Child cap reached: that child is `halted`; the rest of the wave continues unless the wave gate stops it.
