# Migration fixtures

Synthetic plan issues in the shape of `gh issue view <n> --json body,author,state`. Every repo is `demo-org/...`, the
author is `demo-king`. The oracle below was worked out by hand, independently of the helper.

`plan_diamond.json` holds five steps:

```
S1 Publish shared library v2   demo-org/lib      track:pr#41     deps -
S2 Migrate service A           demo-org/svc-a    track -         deps S1
S3 Migrate service B           demo-org/svc-b    track:issue#7   deps S1
S4 Remove legacy shim          demo-org/lib      track -         deps S2,S3   gate: staging verified by the King
S5 Update docs site            demo-org/docs     track -         deps S4
```

Parsed repos (sorted, unique): `demo-org/docs`, `demo-org/lib`, `demo-org/svc-a`, `demo-org/svc-b`.

## Status oracle

| Facts file | What it says | S1 | S2 | S3 | S4 | S5 | Exit |
|---|---|---|---|---|---|---|---|
| `facts_diamond.json` | S1 PR merged, S3 issue open | done | ready | in-progress | blocked (waiting S2, S3) | blocked (waiting S4) | 0 |
| `facts_gate.json` with S2 tracked as `issue#9` | S1 merged, S2 closed, S3 closed | done | done | done | gated | blocked (waiting S4) | 0 |
| `facts_gate.json` with S2 tracked and `--confirmed S4` | same | done | done | done | ready | blocked (waiting S4) | 0 |
| `facts_missing.json` | only S1 has a fact | done | ready | unknown (no fact) | blocked (waiting S2, S3) | blocked (waiting S4) | 6 |

Totals for `facts_diamond.json`: done 1, ready 1, in-progress 1, blocked 2, gated 0, unknown 0. The ready list is S2 only
and the plan is not complete. In the gate runs S5 stays blocked because S4 is not done.

## Other cases

- `plan_cycle.json` differs from the diamond only in S2 depending on S4. S2 -> S4 -> S2 is a cycle: parse exits 2
  with `cycle: S2 -> S4 -> S2`.
- Refusals (exit 7), built by the tests from the diamond: an author outside the trusted list, a CLOSED issue, a body whose
  first line is not the plan marker.
