# Retrospective autonomy contract

Interface only. The Captain calls the retrospective as part of a queue; this file fixes how, so the skill
does not change. Default autonomy is `supervised`: the King answers every checkpoint in chat.

For `caller: captain` the Captain runs the retro inline in the main thread, serially, and relays R2 and R3 at
its wrap-up (Q3). The Captain never runs a retro in semi-unattended mode; it lists the hand-off command instead
(see `.claude/context/captain/queue-loop.md`).

## Invariants

- Autonomy changes only WHO relays a checkpoint, never WHETHER it exists.
- A RETRO-RESULT is never an approval.
- The orchestrated first call posts, files, closes and cleans nothing.
- Consent is never inferred from silence, from an earlier session, or from a caller's own judgment.
- `--autonomy orchestrated` typed on the command line is NOT a RETRO-CALL: with no RETRO-CALL block the retro
  runs `supervised` and says so. Orchestrated mode exists only when a caller passes a RETRO-CALL.
- Orchestrated mode has no R1; the RETRO-CALL fields below carry those answers and absent means the default.

## RETRO-CALL

```
RETRO-CALL
issue: <n>
autonomy: supervised | orchestrated        (default supervised)
caller: human | captain | legion | conclave
pr: <n>                                    (hint, re-verified)
merged: yes | no                           (hint, re-verified)
mode: auto | conclave
transcripts: yes | no                      (default no when absent)
conclave-rollup: yes | no                  (default yes if the issue carries the conclave label, else n/a)
decisions:                                 (empty on the first call)
  - <id> file | keep | drop                (follow-ups and lessons)
  - post: yes | no
  - comment-text: <the exact text the King approved>
  - close: yes | no
  - closure-note: <the exact closure note the King approved>
  - c<n>: yes | no                         (one entry per cleanup proposal)
  - approval: "<the King's own words, non-empty>"
  - text-unchanged: yes
```

`pr` and `merged` are hints; the retro re-verifies both through **inspect** before relying on them.
A `post: yes` decision MUST carry `comment-text`; a `close: yes` decision MUST carry `closure-note`.

## RETRO-RESULT

Returned under the `## Agent report` trailer with the trailer `status: needs-input` (or `done` when a resume
completed). The field `retro-status` is the retro's own state and is distinct from the trailer `status`:

```
RETRO-RESULT
issue: <n>
run: <k>
retro-status: open | clean
close-eligible: yes | no (<reason>)
hard-pending: <ids>
soft-pending: <ids>
comment-text: <the exact comment, fenced>
closure-note: <the exact closure note composed by the conductor>
followup-drafts: <issue-writer payloads, DRAFT>
lessons: <proposals, nothing written>
cleanup-proposals: <c1, c2, ... branches and worktrees>
needs-from-king: <the R2 and R3 questions, each with a recommended default>
```

## Orchestrated flow

Who spawns it: the caller. That is the main thread, or an orchestrator that is itself spawned and therefore
returns `needs-input` upward until the main thread can relay. `issue-writer` payloads in the first
RETRO-RESULT are produced by the main-thread caller, or listed as `needs-input` writer requests.

1. First call: phases 1 to 5 run. R2 and R3 are RETURNED in the RETRO-RESULT, not asked. Stop.
2. The caller shows R2 and R3 to the King and collects the answers.
3. Resume call: a fresh spawn with the same RETRO-CALL plus `decisions`. The retro re-verifies state, then:
   - If R2 decisions (file or drop) would alter Pending (for example a filed follow-up must become
     `[x] ... filed as #<n>`), the retro files nothing and posts nothing. It returns a SECOND RETRO-RESULT
     whose `comment-text` already contains the final text; filed numbers appear only after filing was
     separately approved and done. It then waits for a fresh yes.
   - Order of operations: R2 approvals, file the approved follow-ups, compose the final text with the filed
     numbers, R3 yes on that exact text, post. In orchestrated mode this means two returns before any post.
   - Otherwise it executes exactly what `decisions` approves (only if `approval` quotes the King and
     `text-unchanged` is yes), re-lints `comment-text`, and posts it VERBATIM. It never recomposes the text.
4. A `decisions` entry that is missing or ambiguous is treated as `keep` / `no`.
5. If the re-verified state changed between the result and the resume (PR state, new HARD flips), return a NEW
   RETRO-RESULT and execute nothing.
6. A resume that completed its approved work returns trailer `status: done`.

A spawned retro cannot ask the King. It follows the returned-checkpoint contract of `dev-flow`: compose the
complete payload, return `needs-input`, STOP.
