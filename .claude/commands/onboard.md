---
description: Interactive onboarding: detect the GitHub account, repo and git identity, ask, dry-run, then write only the local config after a yes
argument-hint: ""
allowed-tools: Read, Agent, AskUserQuestion
---

Onboard: $ARGUMENTS

1. If the run carries `mode: semi-unattended`, refuse and stop: onboarding needs a live human. Otherwise you are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role and follow the `onboard`
   skill (`.claude/skills/onboard/SKILL.md`), the question table in `.claude/context/onboard/options.md`, and the
   `dev-flow` conductor rules (`.claude/skills/dev-flow/SKILL.md`). You run no git or `gh` yourself.
2. Through `git-manager` **inspect**, run these reads: `gh auth status` (never with `--show-token`),
   `gh repo view --json nameWithOwner,defaultBranchRef`, `git config --get user.name` and
   `git config --get user.email`. A missing value is recorded as null, not as an error.
3. Build the input JSON from those outputs only, with the keys `gh_auth_status`, `git_user_name`,
   `git_user_email` and `repo`. Run `python .claude/scripts/onboard_tools.py propose --input -` through
   **inspect**, passing the JSON on stdin. Exit 2: stop and report.
4. Ask the helper's questions, at most four, through AskUserQuestion. Use the option labels verbatim from
   `options.md`. A free-text answer comes through the automatic Other option.
5. Merge the chosen answers into one patch that uses whitelisted keys only. Run
   `python .claude/scripts/onboard_tools.py write-config --patch -` through **inspect** (dry run, no `--apply`).
   Show the `changes` list and the `patch_hash`. Exit 2 or 7: stop and report; nothing is written.
6. Confirm gate, in plain chat: ask for a yes or no. State plainly that enforcing a commit identity turns on the
   Gatekeeper's commit-identity check for this repo, and that no git identity setting is changed. Only the local
   kingdom config file is written.
7. On a yes only, run `python .claude/scripts/onboard_tools.py write-config --patch - --apply --expect-hash <patch_hash>`
   through **inspect**, with the same patch on stdin. If the run carries `mode: semi-unattended`, add
   `--mode semi-unattended` to that line (the helper refuses and exits 7). Exit 2: the hash or the validation failed; stop and report.
   Exit 7: refused; stop and report.
8. Verify: for each key written, run `python .claude/scripts/config_resolver.py --get <key>` through **inspect**,
   then run `python .claude/scripts/validate.py` through **inspect**.
9. Report which keys were written and which were left unchanged, with the values and no secrets. Rules: never
   change a git identity, never write a credential, never write any file other than the local kingdom config, and
   never run this in a semi-unattended run. Re-running is safe: keys that already hold the chosen value appear as
   unchanged.
