# Budget measurement

How a Conclave run measures spend and decides whether to keep spawning. All arithmetic lives in
`.claude/scripts/conclave_tools.py`; the conductor runs it through `git-manager` **inspect** and never
computes a ceiling or a total itself.

## Config keys

- `budget.allowance_usd`: what the King accepts spending on one Conclave run. Null means no allowance.
- `budget.ceiling_pct`: share of the allowance that triggers a stop.
- `budget.rates_usd_per_mtok`: prices in USD per million tokens, keyed by model alias or id, each with
  `input`, `output`, `cache_write`, `cache_read`. It ships empty. Precedence for `spend`: `--rates-file` (flat,
  as before) first, then a non-empty `budget.rates_usd_per_mtok`, then `.claude/context/pricing.json`;
  `--pricing-file` picks another pricing file. `pricing.json` supplies shipped defaults; its format and update
  procedure are in `.claude/context/economy/pricing.md`.
- `conclave.max_rounds`, `conclave.max_objection_cycles`, `conclave.max_tasks`: structural caps that apply
  whatever the allowance.
- `retro.transcripts_root`: where session transcripts are read from.

The helper is the only interpreter of a null allowance. Do not read `budget.allowance_usd` through the
config CLI to make decisions.

## Commands

| Step | Command | Result |
|---|---|---|
| Ceiling | `python .claude/scripts/conclave_tools.py ceiling [--override-usd X]` | `{mode, ceiling_usd, allowance_usd, note}` |
| Spend | `python .claude/scripts/conclave_tools.py spend --since <started_at> [--repo-path P] [--pricing-file F]` | `{since, sessions, by_model, usd, unpriced, note}` |
| Gate | `python .claude/scripts/conclave_tools.py gate --ceiling-usd <x\|none> --spent-usd <x\|unknown> --round <n> [--batch-costs a,b]` | `{decision, reason, remaining_usd}` |

Ceiling mode is `hard` (allowance times percentage) or `none`. With no allowance the run is bounded by the
round cap, the objection-cycle cap and the task cap only, and C1 says so in plain words. It is never
treated as unlimited and never silently as zero. `--override-usd` is a C1-time option only: it can lower
the configured ceiling, or set a ceiling when no allowance exists. It must be positive and can never raise
a configured ceiling. The ceiling is never raised inside a run.

## Gate before every spawn batch

1. Run `spend`, then `gate`, passing `--spent-usd unknown` when `usd` is null.
2. Exit 0: continue. Exit 5: stop spawning and take the ceiling-stop path. Exit 6: spend cannot be
   measured (an unpriced model or no transcripts); ask the King whether to continue, stop, or supply rates.
   Exit 6 at the very first gate, with 0 sessions measured, is expected when no usage record exists yet
   since `started_at`; ask the King as usual.
3. `--batch-costs` is the list of the previous batches' measured costs; the gate stops early when the
   next batch, priced like the costliest so far, would cross the ceiling.

## Ceiling-stop path

Spawn nothing more and ask scribe nothing. The conductor composes the best-available draft itself from the
notes so far, with status `ceiling-stop`, and shows the King three options: file the flagged draft (its
own yes), discard it, or edit the allowance in config by hand and start a FRESH run. The cap is never
raised inside a run, and the run never continues past a stop. Lint is not required to pass for this draft
(Interest check and Verdicts may be missing); the King files it flagged as-is or discards it.

## Honest limits

- Spend counts every matching session since `started_at`, so a parallel session in the same repo inflates
  it. That errs toward stopping early; run one session at a time.
- Cost is observed between batches, so one batch can overshoot the ceiling; the projected-cost rule in the
  gate reduces this.
- A model with no entry in the rates is unpriced; the total is then unknown rather than low.
- The figure published in the plan issue is what the helper measured, or the word `unmeasured`. It is
  never an estimate.

## Replacing the measurement

The economy report (`economy_tools.py report`) is a reporting view and does not replace `spend`. `spend` stays the
authoritative gate measure, and the report must match it for the same scope and window. A later module may take
over `spend` only if it emits the same JSON shape, or is swapped in at the one command in the table above.
