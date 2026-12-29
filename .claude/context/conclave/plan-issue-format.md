# Plan issue format

The plan issue is a record of what the Conclave agreed, filed once at resolution. The helper
`.claude/scripts/conclave_tools.py` (subcommands `finalize`, `lint-plan`, `tasks`) renders, checks and
parses it, and its constant `SECTIONS` mirrors the nine headings below (the marker line precedes them), in this order. Scribe writes the
payload; the conductor never hand-edits scribe's content.

**Payload** (scribe returns it as the PLAN-DRAFT block; the conductor hands it to `git-manager` **issue**
only after C3):

```
ACTION: create
TITLE: Conclave: <scope> plan - <short purpose>      (70 characters at most)
LABELS: <priority>, <label from labels.conclave>
PRIORITY-REASON: <one line, relative to the open-issue snapshot>
BODY:
<body>
```

Labels are exactly one priority label (a key of `labels.priority`) plus the Conclave label, and no type
label: the plan issue is a record, not a unit of work. `issue-writer` is not used for it.

**Marker.** Line 1 of the body, nothing before it:

`<!-- kingdom-conclave v1 scope=<N><d|w|m> window=<YYYY-MM-DD>..<YYYY-MM-DD> ceiling=<usd|none> status=<complete|ceiling-stop|rounds-stop> at=<ISO-8601 Z> -->`

**Checkbox rule.** The only section that may contain `- [ ]` or `- [x]` lines is `## Children`. The
retrospective roll-up reads those lines as the child list and excludes them from `criteria-done`, so any
other checkbox would corrupt it.

## Summary

At most 6 lines: what the plan achieves and why now.

## Declared interests

One line per interest, no checkboxes: `- I<k>: <the King's verbatim text>`. Numbers match C1.

## Plan

At most 3 lines of prose, then the tasks block:

```
<!-- kingdom-conclave:tasks -->
T1 | <title> | issue:<#n|new> | prio:<P0..P3> | deps:<-|T1,T2> | kind:<implement|investigate|docs> | size:<S|M|L> | serves:<-|I1,I2>
<!-- /kingdom-conclave:tasks -->
```

Eight fields in this fixed order, separated by ` | `. The title has no pipe character. Ids are `T1..Tn`,
sequential. `prio` is a key of `labels.priority`. `issue:#<n>` adopts an existing open issue; `issue:new`
means `/captain --plan` will create it later. Dependencies reference earlier or later tasks but never form a
cycle and never point at the task itself.

## Plan view

Generated, never hand-written. It sits between `<!-- kingdom-conclave:view -->` and
`<!-- /kingdom-conclave:view -->` and holds the table
`| Task | Title | Issue | Prio | Deps | Kind | Size | Serves |`, rendered by `conclave_tools.py finalize`
from the tasks block. Scribe leaves the markers with an empty body; the conductor substitutes the helper's
output verbatim. A view that differs from the render fails lint.

## Children

The forward contract with the retrospective roll-up (`.claude/context/retrospective/conclave-rollup.md`):
one `- [ ] #<n>` line per task that carries `issue:#<n>`, sorted ascending, or the single line `_none yet_`.
Tasks created later are linked as sub-issues, which the roll-up's child discovery already unions.

## Interest check

Table `| Interest | Status | Tasks | Evidence |`, one row per declared interest. Status is `satisfied`,
`partial`, `deferred` or `unsatisfied`. `satisfied` and `partial` list tasks whose `serves` field names the
interest, and the correspondence is two-way. `deferred` carries `reason: <text>` in Evidence.
`unsatisfied` is a lint error: it must be resolved or deferred by the King before filing.

## Verdicts

Table `| Advisor | Verdict | Evidence |`, one row each for `budget-advisor`, `readiness-advisor` and
`scribe`. Verdict is `agree` or `dissent`. An `agree` needs at least one citation from the grammar in
`.claude/context/conclave/advisor-contract.md`; a `dissent` needs a matching line in the next section.

## Dissent and open points

One line per dissent or open point, each with the source note id (`note:<round>.<n>`), or the word `none`.

## Run record

One line: `rounds: <n> | objection-cycles: <n> | spend-usd: <x|unmeasured> | ceiling-usd: <x|none> | status: <as marker>`.
Spend is what the helper measured, never an estimate. After this line comes a `---` rule and the AI note:
the `git.attribution.ai_tag` text plus "authored with Claude; reviewed by the King before filing".

**Limits.** The body is at most 60000 characters and no line exceeds 2000 characters. It must contain no secrets, email addresses or home-directory
paths; lint rejects any text the helper's redaction would change.

**Consumption.** `/captain --plan` reads a plan with `conclave_tools.py tasks --body-file -` and receives stable
JSON; it must not parse the Markdown itself and must not assume it can edit the body.
