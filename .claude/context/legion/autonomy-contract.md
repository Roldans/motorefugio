# Legion autonomy contract

Governs a Legion run that executes inside a spawned agent instead of the main thread. The normal case is the
main thread as conductor, where every checkpoint is plain chat. This file fixes the rest, consistent with the
returned-checkpoint rule in `.claude/skills/dev-flow/SKILL.md` and the Captain's contract of the same name
(`.claude/context/captain/autonomy-contract.md`).

## Invariants

- Autonomy changes only WHO relays a checkpoint, never WHETHER it exists.
- A LEGION-STATE block is never an approval.
- Consent is never inferred from silence, from an earlier run, or from an agent's own judgment.
- A decision that is absent or ambiguous means "no".
- The Legion never runs unattended: not from a loop, a schedule or a background session, and never with
  `--semi-unattended`. There is no semi-unattended mode for the Legion.
- Children are spawned in returned-checkpoint mode: each returns `needs-input` and stops, and the conductor
  holds every checkpoint.

## Spawned Legion

A spawned Legion cannot ask the King. At the selection checkpoint it composes the complete payload (the wave
table, the exact claim texts, the caps in plain words, each open question with a recommended default, what
each answer does), returns it with trailer status `needs-input`, and STOPS. It never starts a wave, never
waits or polls, and never assumes an answer. If a child it needs is outside its grant, it returns
`needs-input` listing the spawns instead.

## Relay and re-spawn

The main thread shows the payload to the King, collects the answer, and re-spawns the Legion FRESH with:

```
LEGION-STATE
run-id: <id>   phase: <0..3>   wave: <n>
children: <digest: issue -> status, branch, worktree>
pending-checkpoint: <id>
approvals: <id -> the King's own words, per scope>
```

On resume the Legion re-verifies live facts (issue and PR states, claim markers, `git worktree list`, each
worktree's branch and cleanliness, the main tree) before relying on any of them, and treats `approvals` as
valid only for the exact text each was given for. If the text changed after an approval, it asks again.

## What is never delegated

Merging, deploying, any raise of a cap, a worktree removal, a claim release, a close, and any external write
need the King's own words in the current run. No agent can grant or imply them, and a child never performs
one.
