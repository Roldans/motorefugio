---
description: Optional pack: read-only sequencing of a multi-repo migration plan issue; reports the next step and hands off in text (refuses unless packs.multi_repo_migration is true)
argument-hint: "#<issue>"
allowed-tools: Read, Agent, AskUserQuestion
---

Migrate: $ARGUMENTS

1. Pack gate: `packs.multi_repo_migration`. If the run carries `mode: semi-unattended`, refuse and stop. Otherwise, through `git-manager` **inspect**, run `python .claude/scripts/config_resolver.py --get packs.multi_repo_migration`. Unless the output is exactly `true`, reply with the refusal text from the `packs` skill (`## Disabled pack`) and stop. Make no other call.
2. You are the conductor (main thread). Adopt `.claude/agents/dev-guru.md` as your role and follow the
   `multi-repo-migration` skill (`.claude/skills/multi-repo-migration/SKILL.md`), the plan format in
   `.claude/context/multi-repo-migration/plan-format.md` and the `dev-flow` conductor rules
   (`.claude/skills/dev-flow/SKILL.md`). You run no git or `gh` yourself. The argument is one plan issue number.
3. Trusted logins: read `captain.approvers` with `config_resolver.py --get` through **inspect**; when it is empty,
   use the active `gh` account from `git-manager` **preflight**. Read `migration.max_steps` the same way.
4. Through **inspect**, run `gh issue view <n> --json body,author,state` piped into
   `python .claude/scripts/migration_tools.py parse --issue-json - --trusted <logins> --max-steps <N>`. Exit 7 or
   exit 2: report the reason and stop.
5. For each tracked step, through **inspect**, read `gh issue view <n> --repo <slug> --json state` or
   `gh pr view <n> --repo <slug> --json state`. The slug comes only from the validated parse output. Reads only.
6. Build the facts JSON from those outputs only and run `python .claude/scripts/migration_tools.py status` with
   `--steps` and `--facts`, at most one of them on stdin. Exit 6 means a step is unknown: show it, never guess.
7. Render the table `| Step | Repo | Status | Waiting on | Gate |` from the JSON, with no arithmetic, then the
   `warnings`.
8. For each `gated` step, ask the King in chat through AskUserQuestion whether the gate is satisfied.
9. On a yes, re-run `status` with `--confirmed` listing exactly the confirmed ids and re-render the table.
   The confirmation is this run's live answer only: never from an issue comment, never stored.
10. Hand-off in text only. A ready step with no issue: "file the issue in <repo> from a session opened there, then add
    `track:issue#<n>` to the plan body by hand". An in-progress step: "continue with `/task #<n>` in a session
    opened in <repo>". Rules: this command writes nothing in any repo and never edits the plan. It advances once and
    never waits or loops. It is human-initiated only: never under a loop, a cron, a schedule or a background
    session, and never in a run with `mode: semi-unattended`. Never merge.
