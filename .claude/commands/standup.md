---
description: Optional pack: on-demand digest of your own recent GitHub activity, printed in chat (refuses unless packs.daily_digest is true)
argument-hint: "[--hours <n>]"
allowed-tools: Read, Agent, AskUserQuestion
---

Standup: $ARGUMENTS

1. Pack gate: `packs.daily_digest`. If the run carries `mode: semi-unattended`, refuse and stop. Otherwise, through `git-manager` **inspect**, run `python .claude/scripts/config_resolver.py --get packs.daily_digest`. Unless the output is exactly `true`, reply with the refusal text from the `packs` skill (`## Disabled pack`) and stop. Make no other call.
2. You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role and follow the `daily-digest`
   skill (`.claude/skills/daily-digest/SKILL.md`), the format in `.claude/context/daily-digest/format.md` and the
   `dev-flow` conductor rules (`.claude/skills/dev-flow/SKILL.md`). You run no git or `gh` yourself. Read
   `queue.max_enumerate`, `digest.default_hours` and `digest.stale_days` with `config_resolver.py --get` through
   **inspect**. An `--hours <n>` argument replaces the default window.
3. Base branch through `git-manager` **resolve**.
4. Make ONE **inspect** compound call that captures three reads to temporary files, runs the helper on them and
   deletes the files at the end of that call. The reads are `gh issue list --state all --assignee @me`,
   `gh pr list --state all --author @me` and `gh run list --branch <base>`, each with `--limit <N>` and the `--json`
   fields in the skill. The helper is `python .claude/scripts/digest_tools.py summarize` with `--limit <N>`,
   and `--base-branch <base>`. The helper uses the current UTC time. Exit 2: ask the King. Exit 7: the pack is disabled.
5. Print the digest in chat from the JSON, with no arithmetic: Done, In flight, Needs attention, Health, then the
   notes. When a `truncated` flag is true, say the list may be incomplete; never say "nothing else".
6. Rules: this command prints in chat only. It posts nothing, saves nothing and schedules nothing, and reports only
   the King's own issues and PRs, never commits or other people's activity. It is human-initiated only: never under
   a loop, a cron, a schedule or a background session, and never in a run with `mode: semi-unattended`. Never merge.
