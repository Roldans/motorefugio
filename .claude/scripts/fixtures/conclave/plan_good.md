<!-- kingdom-conclave v1 scope=1d window=2026-03-02..2026-03-03 ceiling=9 status=complete at=2026-03-02T10:00:00Z -->
## Summary
One-day plan: land the parser fix, then add a retry helper and document both.

## Declared interests
- I1: Make the parser reject malformed input
- I2: Keep the docs in step with behaviour

## Plan
Adopt the open parser issue first; the helper and docs follow it.

<!-- kingdom-conclave:tasks -->
T1 | Reject malformed input in the parser | issue:#12 | prio:P1 | deps:- | kind:implement | size:S | serves:I1
T2 | Add a bounded retry helper | issue:new | prio:P2 | deps:T1 | kind:implement | size:M | serves:-
T3 | Document parser and helper behaviour | issue:new | prio:P3 | deps:T1,T2 | kind:docs | size:S | serves:I2
<!-- /kingdom-conclave:tasks -->

## Plan view

<!-- kingdom-conclave:view -->
| Task | Title | Issue | Prio | Deps | Kind | Size | Serves |
|---|---|---|---|---|---|---|---|
| T1 | Reject malformed input in the parser | #12 | P1 | - | implement | S | I1 |
| T2 | Add a bounded retry helper | new | P2 | T1 | implement | M | - |
| T3 | Document parser and helper behaviour | new | P3 | T1,T2 | docs | S | I2 |
<!-- /kingdom-conclave:view -->

## Children
- [ ] #12

## Interest check
| Interest | Status | Tasks | Evidence |
|---|---|---|---|
| I1 | satisfied | T1 | issue:#12 |
| I2 | satisfied | T3 | note:2.1 |

## Verdicts
| Advisor | Verdict | Evidence |
|---|---|---|
| budget-advisor | agree | fact:F2; config:budget.ceiling_pct |
| readiness-advisor | agree | fact:F1; file:docs/PLAN.md:36 |
| scribe | agree | note:3.1 |

## Dissent and open points
none

## Run record
rounds: 2 | objection-cycles: 1 | spend-usd: 3.2 | ceiling-usd: 9 | status: complete

---
[AI-assisted] authored with Claude; reviewed by the King before filing
