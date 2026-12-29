# Advisor contract

Shapes exchanged between the conductor and the three Council agents (`scribe`, `budget-advisor`,
`readiness-advisor`). All three have only `Read`, `Grep` and `Glob`; they cannot run commands, spawn agents
or write. Runtime facts reach them through the brief.

## CONCLAVE-BRIEF (conductor to agent)

```
CONCLAVE-BRIEF
round: <n>   phase: <0..6>   final: <true|false>
interests: <I1..In verbatim>
agenda: <current agenda>
draft: <latest draft, or none>
facts:
- F1 | <command> | exit <code> | <one-line result>
spend: <last spend JSON or unmeasured>   ceiling: <usd|none>
open-points: <ids and text>
notes: <scribe note ids, with one-line digests>
```

`final: true` means this is the last spawn for that agent in this phase: it must return complete output and
no `inspect-requests:`.

## needs-input (agent to conductor)

An agent that needs a runtime fact returns the trailer status `needs-input` with:

```
progress:
<positions or notes so far>
inspect-requests:
- <exact read-only command> | why: <what it settles>
```

The conductor runs each request through `git-manager` **inspect**, numbers the results as new facts, and
re-spawns the agent FRESH with `progress:` passed back verbatim. Refused requests come back as refusals
inside the facts.

## ADVISOR-POSITION (`budget-advisor`, `readiness-advisor`)

```
ADVISOR-POSITION
advisor: <name>
round: <n>
verdict: agree | object | abstain
points:
- <id> | <claim> | cite: <citation>[; <citation>]
objections:
- <id> | <what must change> | severity: blocking | advisory | cite: <citation>
```

`abstain` is always allowed and means "could not verify". It never counts as agreement.

## Citation grammar

Evidence is mandatory for any `agree`, `ready` or `done` verdict. Kinds:

- `file:<repo-relative-path>:<line>`
- `fact:F<n>` (a numbered fact from the brief)
- `issue:#<n>` and `pr:#<n>`
- `config:<dotted.key>`
- `note:<round>.<n>` (a scribe note id)

An agent may cite only what it read itself or what the brief numbered. An `agree` with no valid citation is
invalid, and the conductor treats it as `object (uncited)`.

## SCRIBE-NOTES (`scribe`)

```
SCRIBE-NOTES
round: <n>
positions:
- <advisor> | <verdict> | <one-line summary> | note:<round>.<k>
decisions:
- <decision made by the conductor or the King> | note:<round>.<k>
dissent:
- <advisor> | <short form> | note:<round>.<k>
```

Every note has an id `<round>.<n>`, unique across the run. Scribe records; it never advocates and never
decides.

## PLAN-DRAFT (`scribe`)

The payload defined in `.claude/context/conclave/plan-issue-format.md`. Scribe leaves the Plan view markers
empty and copies run-record facts from the brief without computing them.

## Roles stay separate

- `budget-advisor` judges whether the agenda and the next round fit the spend picture; it never computes the
  ceiling (the helper does) and never spends.
- `readiness-advisor` judges the readiness facts and the feasibility of the task list.
- `scribe` is impartial.
- Anything the King must decide is surfaced to the conductor as an open point, never settled by an agent.
