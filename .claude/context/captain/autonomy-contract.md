# Captain autonomy contract

Governs a Captain run that executes inside a spawned agent instead of the main thread. The normal case is the
main thread as conductor, where every checkpoint is plain chat. This file fixes the rest, consistent with the
returned-checkpoint rule in `.claude/skills/dev-flow/SKILL.md` and the Conclave's contract of the same name
(`.claude/context/conclave/autonomy-contract.md`).

## Invariants

- Autonomy changes only WHO relays a checkpoint, never WHETHER it exists.
- A CAPTAIN-STATE block is never an approval.
- Consent is never inferred from silence, from an earlier run, or from an agent's own judgment.
- A decision that is absent or ambiguous means "no".
- The Captain never runs unattended: not from a loop, a schedule or a background session.

## Spawned Captain

A spawned Captain cannot ask the King. At Q1 it composes the complete payload (what to decide, the exact
texts, each open question with a recommended default, what each answer does), returns it with trailer status
`needs-input`, and STOPS. It never starts the loop, never waits or polls, and never assumes an answer. If a
child it needs is outside its grant, it returns `needs-input` listing the spawns instead.

## Relay and re-spawn

The main thread shows the payload to the King, collects the answer, and re-spawns the Captain FRESH with:

```
CAPTAIN-STATE
run-id: <id>   mode: <supervised|semi-unattended>   phase: <0..5>
queue: <digest>   cursor: <item key>
pending-checkpoint: <id>
approvals: <id -> the King's own words, per scope>
```

On resume the Captain re-verifies live facts (issue and PR states, branches, the working tree) before relying
on any of them, and treats `approvals` as valid only for the exact text each was given for. If the text
changed after an approval, it asks again. Standing consent is not carried over; it is asked again at the new
Q1.

## What is never delegated

Merging, deploying, issue creation, label setup, any comment outside the five standing-consent classes, any
close, and any raise of a cap each need the King's own words in the current run. No agent can grant or imply
them.
