# Onboarding options

The question table, key whitelist, refusal checks and hash gate for `/onboard` and the `onboard` skill. The
option labels below are the helper's constants in `.claude/scripts/onboard_tools.py`. Show them verbatim. Each is
a third-person or imperative label; none is written from the assistant's point of view.

## Questions

A question is asked only when its option labels can be filled. Each question has two to four options.

| Question | Asked when | Option label | Patch |
|---|---|---|---|
| account | a login was detected | `Pin the detected account <login>` | `github.account` = the detected login |
| account | a login was detected | `Leave the account unpinned (confirm each run)` | `github.account` = `""` |
| identity | both a name and an email were detected | `Enforce the detected commit identity (enables the Gatekeeper check)` | `git.identity.name` and `git.identity.email` = the detected values |
| identity | both a name and an email were detected | `Do not enforce a commit identity` | `git.identity.name` = `""`, `git.identity.email` = `""` |
| repo | a repo was detected | `Pin the detected repo and base branch` | `repo.slug` and `repo.base_branch` = the detected values |
| repo | a repo was detected | `Keep auto-detection` | no change |
| budget | always | `No spend allowance (bounded by counts only)` | `budget.allowance_usd` = null |
| budget | always | `Set a spend allowance` | `budget.allowance_usd` = the number the King types in the automatic Other option |

At most four questions are asked, because the AskUserQuestion tool allows four.

## Key whitelist (`ONBOARD_KEYS`)

Only these keys can appear in a patch. Any other key exits 7.

| Key | Written from | Check |
|---|---|---|
| `github.account` | the account question | string; `""` leaves it unpinned |
| `git.identity.name` | the identity question | string |
| `git.identity.email` | the identity question | string; an email address is allowed here (it is an identity, not a credential) |
| `repo.slug` | the repo question | string, `owner/name` |
| `repo.base_branch` | the repo question | string |
| `repo.integration_branch` | not asked | string |
| `budget.allowance_usd` | the budget question | number or null |
| `budget.ceiling_pct` | not asked | checked by the config validator |
| `language` | not asked | checked by the config validator |
| `economy.default_days` | not asked | integer, 1 to 90 |
| `hygiene.window_tokens` | not asked | integer, 10000 to 2000000 |
| `hygiene.propose_pct` | not asked | `0 < propose_pct < urgent_pct` |
| `hygiene.urgent_pct` | not asked | `propose_pct < urgent_pct <= 100` |
| `retro.transcripts_root` | not asked | string; `""` means the harness default |

## Refusal and error checks

| Check | Result |
|---|---|
| a key outside the whitelist | exit 7, nothing written |
| a value that matches a credential pattern (the retrospective helper's secret patterns, except the email-address label) | exit 7, nothing written |
| the `.gitignore` at the config root does not contain the exact line `kingdom.config.local.json` | exit 7, nothing written |
| the call carries `mode: semi-unattended` (`--mode semi-unattended`) | exit 7, nothing written |
| the target path is a symlink | refused, exit 7, nothing written |
| `--apply` without `--expect-hash`, or with a hash that does not match | exit 2, nothing written |
| the existing local file is not valid JSON | exit 2; the file is left as it was |
| the merged config fails the config validator | exit 2, nothing written |

The target is always `kingdom.config.local.json` at the config root. No flag chooses another path. Unrelated keys
already in the local file survive the merge. The written file uses LF line endings.

## Hash gate

`patch_hash` is the first 16 hexadecimal characters of the SHA-256 of the canonical whitelisted patch: keys sorted,
compact separators. The dry run prints it. `--apply` recomputes it from the same patch and writes only if it equals
`--expect-hash`.

## Output shapes

Proposal (`onboard-proposal/v1`): `current_local`, `detected` (each with `value`, `source` and `others`),
`warnings` and `questions`.

Dry run: `{mode: "dry-run", path: "kingdom.config.local.json", changes: [{key, old, new}], unchanged: [...],
patch_hash, config_valid: true}`.

Apply: `mode` is `"applied"` and `written` is `true`.

## Gatekeeper warning text

Shown at the confirm gate, before the yes:

> Enforcing a commit identity turns on the Gatekeeper's commit-identity check for this repo. This writes only the
> local kingdom config. No git identity setting is changed.
