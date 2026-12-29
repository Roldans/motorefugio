---
description: Investigate a bug or unexplained behaviour and report the likely root cause (read-only)
argument-hint: "#<issue> | <description>"
allowed-tools: Read, Agent, AskUserQuestion
---

Investigate: $ARGUMENTS

You are the conductor (main thread). Follow the `dev-flow` skill's conductor rules
(`.claude/skills/dev-flow/SKILL.md`): you do not run git or `gh` yourself.
Spawn every child with `run_in_background: false` (dev-flow section 4).

1. `git-manager` **resolve** for repo identity and base branch, then **inspect** for the context: for an
   issue number, `gh issue view <n> --json title,body,labels,comments`; always `git log -n 30 --oneline`.
   When both `#<issue>` and a description are given, read the issue and append the description.
2. Spawn `investigator` with the issue or description, the repo path and those results.
3. If it returns `needs-input` with an `inspect-requests:` block (and a `progress:` block of its hypotheses
   so far), run each request through `git-manager` **inspect**. Allowed requests are the **inspect**
   Allowed verbs plus the repo validator. Refuse any write, redirect, install, `--output`, or `gh api -X`
   with a non-GET method, and pass each refusal back inside the results block. Re-spawn `investigator`
   FRESH with the results and the `progress:` block passed back verbatim. That is the first spawn plus at
   most 3 re-spawns; on the last spawn pass `final: true` and the investigator must return the full Output
   sections. After that, report what is still unknown.
4. Show the report in chat, including any Suggested checks (reported, not run). Then ask what next: draft a fix issue (via `/issue`), plan it (`/plan`), or stop.

This command writes nothing: no files, no issues, no comments, no git changes.
