# Pricing

The price table is `.claude/context/pricing.json`, tracked in the repo and shipped as the default. Both
`conclave_tools.py` (through its pricing loader) and `economy_tools.py` read this file format. A different file
can be given with `--pricing-file`.

## Schema

The top level has exactly these six keys:

| Key | Type | Rule |
|---|---|---|
| `version` | integer | must be `1` |
| `currency` | string | must be `USD` |
| `unit` | string | must be `per_million_tokens` |
| `as_of` | string | a real calendar date, `YYYY-MM-DD`: the day the price page was checked |
| `source` | string | non-empty; the name of the vendor's public pricing page, with no personal or company text |
| `models` | object | keys are model ids or version prefixes; each value is an entry |

Each entry has exactly four keys: `input`, `output`, `cache_write`, `cache_read`. Each is a number, not a boolean,
and not negative. The unit is USD per million tokens.

Rules that both loaders enforce (the loader in `conclave_tools.py` and the validator in `validate.py` are separate
implementations, and a parity test keeps them in step):

- A duplicate key anywhere in the file is an error.
- A model key matches `[a-z0-9][a-z0-9._-]*`.
- Extra keys, missing keys and wrong types are errors.

## Matching

A key matches any model id that contains it as a substring. An exact key match wins; otherwise the longest matching
key wins. Use the full version prefix of a model. Do not use a bare family word, because one key would then price
several different models at one rate.

## Precedence

| Order | Source | Used by |
|---|---|---|
| 1 | `--rates-file F`: a flat rates object, as before | `spend` only |
| 2 | `budget.rates_usd_per_mtok`, when non-empty | `spend`, `report` and `pricing-check` |
| 3 | `.claude/context/pricing.json`, or `--pricing-file F` | `spend`, `report` and `pricing-check` |

`budget.rates_usd_per_mtok` ships empty, so the shipped default is the pricing file. `report` and `pricing-check`
follow the same precedence as `spend`: a non-empty `budget.rates_usd_per_mtok` overrides the pricing file, and
`--pricing-file` ranks below the config table. Spend and report therefore agree in every case.

## Update procedure

The King makes every price change. Prices come from the vendor's public pricing page, never from model memory or
from a model's own answer.

1. Open the vendor's public pricing page and read the four rates for each model.
2. Edit the `models` entries: the rate values per million tokens, as the page gives them. Add an entry only for a
   model the transcripts show.
3. Set `as_of` to the date you checked the page, and `source` to the name of the page.
4. Run `python .claude/scripts/validate.py` and `python .claude/scripts/economy_tools.py pricing-check`. The
   validator must pass. `pricing-check` must exit 0 for the window in question.
5. Review the change like any other tracked config edit before it is committed.

## Unpriced-model alert

An unpriced model keeps its tokens. Its `usd` is null, and every total that contains it is null, meaning unknown and
not low. `usd_priced` still sums the priced part. The model is listed in `unpriced` and in `alerts`. `report
--strict` exits 6 on it; `pricing-check` exits 6 on it.

## Staleness

`age_days` is the number of days from `as_of` to now (`--now` overrides "now" for tests). The file is `stale` when
`age_days` is greater than `economy.pricing_stale_days` (default 90), or greater than `--max-age-days` when that
flag is given. A stale file makes `pricing-check` exit 6.

## Unpriced parts of a price

Long-context, fast-mode, batch and server-tool surcharges are not priced. The one-hour cache-write tier is not
priced separately: all `cache_creation` tokens use the single `cache_write` rate. These gaps are listed in the
UNVERIFIED list in `attribution.md`.
