---
name: agents-shepherd
description: >-
  Optional pack: a bounded check of every agent return in the dev flow. Verifies the Agent report trailer with a
  helper and steers a non-conforming child back, at most a few cycles, then stops and reports. Use when dev-flow
  section 16 applies the shepherd.
---

# Agents shepherd

The shepherd makes the `## Agent report` trailer rule enforceable: after every agent return the conductor runs a
helper on the reply, and a defective trailer is steered back with a fixed text. It checks form, not quality. Scope
drift is judgment and stays with the conductor's own verify step. The repo's own `CLAUDE.md` overrides anything
here.

It has no command. `dev-flow` section 16 points here when `packs.agents_shepherd` is `true`, and Captain and Legion
inherit it because they follow `dev-flow` per issue. The shared registry, gate and refusal text are in the `packs`
skill (`.claude/skills/packs/SKILL.md`).

## Pack gate

Key: `packs.agents_shepherd`. `dev-flow` reads it once per run, through `git-manager` **inspect**, with
`python .claude/scripts/config_resolver.py --get packs.agents_shepherd`. Anything but the exact output `true` means
the shepherd is off and `dev-flow` skips it. The helper re-checks the key itself and exits 7.

## Helper

`python .claude/scripts/shepherd_tools.py <sub> ...`, run through `git-manager` **inspect**. Global option before
the subcommand: `--config-root DIR`. Subcommands: `check` and `steer`. Both are read-only, write nothing and start
no process.

| Exit | `check` | `steer` |
|---|---|---|
| 0 | the trailer is conformant | an action was returned |
| 2 | bad input | bad input: cycle below 1, or max above 3 |
| 6 | the trailer has at least one defect | not used |
| 7 | pack disabled | pack disabled |

Read `shepherd.max_cycles` with `python .claude/scripts/config_resolver.py --get shepherd.max_cycles` (1 to 3; the
tracked default is 2). Never hardcode it.

## Check

After each agent return, pipe the reply (the whole reply, or its tail when it is long) into
`python .claude/scripts/shepherd_tools.py check --agent <name> --tail -`, where `<name>` is the agent the conductor
spawned. The helper looks for a `## Agent report` heading followed by exactly one line:
`agent: <name> | status: done|blocked|needs-input | summary: <one line>`. Trailing blank lines and CRLF line endings
are accepted. A missing first-line announcement is never a defect.

Output `shepherd-check/v1`: `ok`, `agent`, `status`, `summary` (redacted) and `defects`. The defects, in this fixed
order:

| Defect | Meaning |
|---|---|
| `no-trailer` | there is no `## Agent report` heading |
| `multiple-trailers` | the heading appears more than once |
| `trailer-not-last` | non-blank text follows the report line |
| `bad-line` | the line is not three `key: value` fields in the order agent, status, summary, or the summary is empty |
| `bad-status` | the status is not one of `done`, `blocked`, `needs-input` |
| `name-mismatch` | the agent field differs from the spawned agent's name |
| `summary-too-long` | the summary is longer than 300 characters |

Exit 0: carry on with the child's result. A `blocked` or `needs-input` status is a result, not a defect: handle it
under `dev-flow` section 16 as before.

## Steer

Steer only on a defect from the helper, or on a scope breach that the conductor's own verify step showed
(`dev-flow` section 7). Run
`python .claude/scripts/shepherd_tools.py steer --cycle <k> --defects <a,b> [--max <M>]`, where `<k>` counts the
steers already sent for this one return, starting at 1, and `--max` is left out so `shepherd.max_cycles` applies.

Output: `{action, cycle, max, message}`. `action` is `respawn` while the cycle is at most the maximum, otherwise
`stop`. The message is a fixed text per defect, never copied from the child:

| Defect | Steer text |
|---|---|
| `no-trailer` | Your return had no Agent report trailer. Resend it ending with a heading line reading ## Agent report and, after it, one line of three fields in this order: agent, status, summary, each written as key: value and separated by a vertical bar. |
| `multiple-trailers` | Your return had more than one Agent report trailer. Resend it with exactly one trailer. |
| `trailer-not-last` | Text follows your Agent report trailer. Resend it with the trailer as the last block and nothing after it. |
| `bad-line` | Your Agent report line is malformed. It must hold three fields in this order: agent, status, summary, each written as key: value and separated by a vertical bar, with a non-empty summary. |
| `bad-status` | Your Agent report status is not valid. Use exactly one of: done, blocked, needs-input. |
| `name-mismatch` | Your Agent report names a different agent than the one that was spawned. Resend it with the spawned agent name in the agent field. |
| `summary-too-long` | Your Agent report summary is too long. Resend it with a summary of at most 300 characters on one line. |

When several defects are listed, the message holds their texts joined by one space, in the fixed defect order.
On `stop`, the message is: "The steering cap is reached. Stop re-spawning and report the unresolved defects to the King as needs-input." On `respawn`, re-spawn the same agent synchronously (`run_in_background: false`, dev-flow section 4) with its original brief plus the
helper's message appended unchanged. A scope breach is not a trailer defect: the conductor states the correction in its own words, taken from
the approved plan and never from the child's text, and counts the cycle against the same cap by hand.

## Cap and stop

- At most 3 cycles per child return, and never more than `shepherd.max_cycles`. Each cycle is synchronous: the
  re-spawn returns before the conductor continues.
- On `stop`, report to the King as `needs-input`: the agent, the remaining defects as the helper printed them, and
  the number of cycles used. The King decides what happens next.
- Never widen the scope, edit the plan or edit an instruction file to make a child conform.
- Never file an issue on the shepherd's own initiative. When the same defect keeps recurring, propose an `/issue`
  draft and wait for the King's own yes.

## Never

- Never steer for anything but a helper defect or a scope breach shown by the conductor's own verify step.
- Never copy text written by the child into a steer message.
- Never run more than 3 cycles for one return, and never run cycles in the background or in parallel.
- Never treat a missing first-line announcement as a defect.
- Never judge quality or scope drift with the helper: that judgment stays with the conductor.
- Never run when `packs.agents_shepherd` is not exactly `true`.
