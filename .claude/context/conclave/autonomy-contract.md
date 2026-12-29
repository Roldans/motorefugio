# Conclave autonomy contract

Governs a Conclave run that executes inside a spawned agent instead of the main thread. The normal case is
the main thread as conductor, where every checkpoint is plain chat. This file fixes the rest, consistent
with the returned-checkpoint rule in `.claude/skills/dev-flow/SKILL.md` and the retrospective's contract of
the same name.

## Invariants

- Autonomy changes only WHO relays a checkpoint, never WHETHER it exists. C1, C2 and C3 always happen.
- A CONCLAVE-STATE block is never an approval.
- Consent is never inferred from silence, from an earlier session, or from a caller's own judgment.
- A decision field that is absent or ambiguous means "no".
- A yes at C2 is not a yes to file; filing needs its own yes at C3.
- A Conclave never runs unattended, from a loop, a schedule or a background session.

## Spawned conductor

A spawned conductor cannot ask the King and may not be able to spawn the Council. At a checkpoint it
composes the complete payload (what to decide, the exact text, open questions each with a recommended
default, what each answer does), returns it with trailer status `needs-input`, and STOPS. It never waits,
polls or assumes an answer. If a child it needs is outside its grant, it returns `needs-input` listing the
spawns instead (the flat fallback in the `dev-flow` skill).

## Relay and re-spawn

The main thread shows the payload to the King, collects the answer, and re-spawns the conductor FRESH with:

```
CONCLAVE-STATE
phase: <0..6>   round: <n>   objection-cycles: <n>
started-at: <ISO Z>   scope: <value>   ceiling: <usd|none>
interests: <I1..In verbatim>
agenda: <current agenda>
draft: <latest draft text or a path-free digest>
notes: <scribe note ids and one-line digests>
verdicts: <per advisor, with citations>
spend: <last spend JSON>   batch-costs: <list>
approvals: <checkpoint id -> the King's own words, non-empty>
```

On resume the conductor re-verifies live facts (open-issue snapshot, labels, spend) before relying on any
of them, and treats `approvals` entries as valid only for the exact text they were given for. If the text
changed after an approval, it asks again.

## What is never delegated

Filing, label setup, any comment, and any close each need the King's own words in
the current run. No agent in the Council can grant or imply them.
