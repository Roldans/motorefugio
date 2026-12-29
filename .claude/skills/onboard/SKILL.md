---
name: onboard
description: >-
  Operating contract for interactive onboarding: detect the GitHub account, repo and git identity, ask
  the King, dry-run the local config patch, and write only the local kingdom config after a yes. Use when
  running /onboard.
---

# Onboard

Onboarding writes one file: the gitignored local config, `kingdom.config.local.json`, at the config root. It
never changes a git identity, never stores a credential, and never writes any other file. The repo's own
`CLAUDE.md` overrides anything here. The main thread is the conductor. It adopts `.claude/agents/dev-guru.md` as
its role under the `dev-flow` conductor rules (`.claude/skills/dev-flow/SKILL.md`), and it runs no git or `gh`
itself: every read goes through `git-manager` **inspect**.

Onboarding is a live flow with a human answering each question. It never runs in a run that carries
`mode: semi-unattended` (`--mode semi-unattended`).

## Context files

- `.claude/context/onboard/options.md`: the question and option table (labels verbatim from the helper), the
  key whitelist, the refusal checks, the hash gate and the Gatekeeper warning text.
- `.claude/context/git-manager-ops/inspect.md`: the read commands allowed here, and the one confined write.

## Helper

`python .claude/scripts/onboard_tools.py`, global option `--config-root DIR`. Subcommands: `propose` (read-only;
reads the inspect outputs and returns the questions) and `write-config` (dry run by default; `--apply` with
`--expect-hash` writes). Exit codes: 0 ok, 2 bad input or a merged config that fails validation, 7 refused.

Read values afterwards with `python .claude/scripts/config_resolver.py --get <key>`.

## Flow

Step 0: when the run carries `mode: semi-unattended`, refuse and stop before any read.

1. Reads, through **inspect**: `gh auth status` (never `--show-token`), `gh repo view --json nameWithOwner,defaultBranchRef`,
   `git config --get user.name`, `git config --get user.email`. A missing value is null.
2. Input: build the JSON from those outputs only (`gh_auth_status`, `git_user_name`, `git_user_email`, `repo`).
   Run `onboard_tools.py propose --input -`. The helper redacts the raw account text and extracts logins only.
3. Questions: ask at most four, through AskUserQuestion, with labels verbatim from `options.md`. A question
   that has only one usable option is not asked.
4. Patch: merge the chosen answers into one patch of whitelisted keys.
5. Dry run: `onboard_tools.py write-config --patch -`. Show `changes` and `patch_hash`. Nothing is written.
6. Confirm gate, in plain chat: a yes or no. Enforcing a commit identity turns on the Gatekeeper's commit-identity
   check for this repo; no git identity setting is changed.
7. Apply, only on a yes: `onboard_tools.py write-config --patch - --apply --expect-hash <patch_hash>`, with the
   same patch. When the run carries `mode: semi-unattended`, add `--mode semi-unattended`; the helper refuses with exit 7.
8. Verify: `config_resolver.py --get <key>` for each key written, then `validate.py`.
9. Report: the keys written, the keys unchanged, and the next step. Re-running is safe.
   If `github.account` is still unset, say preflight will keep asking to confirm the active account.
   If `git.identity` is still unset, say preflight will not check the git identity (the Gatekeeper's
   commit-identity check stays off).

## Never

- Never change a git identity setting. The commit identity is enforced only through the local kingdom config,
  and only after the King's yes at step 3 and at step 6.
- Never write a credential, a token or a secret. The helper refuses credential-shaped values; do not work around
  the refusal by renaming a key.
- Never use `gh auth status --show-token`, and never print an account token.
- Never write any file other than `kingdom.config.local.json`, and never pass a path flag to choose another one.
- Never apply without `--expect-hash` taken from the dry run of the same patch.
- Never write in a run with `mode: semi-unattended` (`--mode semi-unattended`): the apply is refused there.
- Never run `gh` write commands from this flow.
