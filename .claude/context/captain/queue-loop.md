# Queue loop

The per-issue mechanics of Phase 3 and the wrap-up in Phase 5. The conductor follows the `dev-flow` skill
directly for each issue, the way `.claude/commands/task.md` does; it never "calls" another command. All
git and `gh` work runs through `git-manager`.

## Per issue, in order

In a semi-unattended run every `git-manager` call carries `mode: semi-unattended`; see
`.claude/context/captain/semi-unattended.md` ("Mode flag on every `git-manager` call").

0. Precondition: `state-init` ran right after the Q1 go (the Phase 2 pre-drive gate used the argv form of
   `drive-gate`, because no state existed yet). `state-init` cannot record the Q1 go; record it on the first `state-advance`
   after init (scope `q1`). Every `drive-gate` call below passes `--run-id R`.
1. Gate: `queue_tools.py drive-gate --run-id R --phase issue ...`. Exit 5: ceiling-stop path (`budget-gate.md`). Exit 6: ask.
2. Claim: **assign-grab** with the text rendered by `queue_tools.py render --class claim`, written to a file outside the repo and passed as `body-file`;
   `git-manager` reads it back (`match`/`differs`/`unverified`) and `differs`/`unverified` stops the issue. Then re-read the
   issue comments through **inspect** and run `queue_tools.py claim-check`. If the result is not `mine`, stop
   on that issue, do not drive it, and report it (`held`, `stale` or `lost`).
3. `queue_tools.py state-advance` the item to `claimed`.
4. Route by kind (below).
5. After each `dev-flow` checkpoint or phase: `state-advance` (status, branch, pr, checkpoint). Every wait
   and checkpoint also sends `state-advance --heartbeat`, so a live run is never read as orphaned. At EVERY King
   approval (Q1, `dev-flow` CHECKPOINTs 1 to 3, Q2 continue or stop, a spend-ask) the `state-advance` that follows
   the yes carries `--approval-id <id> --approval-scope <scope> --approval-words "<verbatim reply>"`;
   empty words are refused (exit 2), so re-ask the King.
6. At the end of an issue: record the spend delta. `conclave_tools.py spend --since <started_at>` reports a
   cumulative total T since `--since`. Three cases:
   - `usd` is a number T and the baseline is KNOWN (this is the first driven item, or `spend.last_usd` is not
     null): delta = T - (`last_usd` or 0); record `state-advance --item K --spend-usd <delta> --last-usd T`.
   - T with the baseline UNKNOWN (an earlier driven item exists and `last_usd` is null): record ONLY
     `--last-usd T`, no `--spend-usd`; report "spend unattributable (earlier issue unmeasured)". Never attribute
     the cumulative total to this issue.
   - `usd: null`: say "spend unmeasured", record nothing and leave `last_usd`; never a made-up figure.
7. Set `retro: due`, drop raw detail from context (keep only a one-paragraph digest), and in supervised mode show Q2.

## Routing by kind

The kind comes from `queue_tools.py infer-kind`, shown at Q1. All kinds are proposals; the King can override
per issue, and a low-confidence kind is always confirmed at Q1.

- `implement` and `docs`: follow `.claude/commands/task.md`, steps 1 to 8, with the `dev-flow`
  checkpoints, each explained in everyday language (`dev-flow` section 2). A `docs` issue expects
  `COMPLEXITY: low`; doc edits go to `docs-engineer` per `dev-flow` section 5. Branch type defaults by label:
  `bug` to `fix`, `enhancement` to `feat`, `docs` to `docs`, otherwise `chore`. CHECKPOINT 3 shows it and the
  King can change it. A stacked base (plan runs) is passed explicitly to **branch**. Work on instruction files
  is never `docs` (they are code).
- `investigate`: follow `.claude/commands/investigate.md` (read-only). The report is the issue's first
  checkpoint (`awaiting-plan`). On acceptance the item goes to `done` (no PR). The King chooses follow-ups: a
  comment through `comment-writer`, or a fix issue through `issue-writer`; each its own yes. Show its `COPILOT-OK:` line; approve `copilot-ok` per draft; a batch yes covers it only for drafts whose `COPILOT-OK:` line was shown.

## Q2 (supervised only)

After each PR is opened: a one-row result, the next issue, and spend so far. Say that the Captain cannot
compact itself, and that compacting and then running `/captain --resume <run-id>` in this session or a fresh
one is available. Explain that continue starts the next issue, stop ends the queue run without starting more
issues, and amend changes the remaining choices; none of these merges a PR. Ask continue, stop or amend. Record the answer with the approval flags (scope `q2`) on the
`state-advance` that starts the next issue, or on `--run-status stopped`. In
semi-unattended mode there is no Q2: the run continues to the caps.

## Mid-flow rules

- A dirty tree before **branch** (its step 1): STOP and ask the King. In semi-unattended mode, end the run as
  `paused`.
- A post-branch checkpoint that is unanswered: wait (supervised: in chat; semi-unattended: bounded poll). If the
  bound is exhausted the run goes to `paused`. It never parks, because a branch exists.
- A failed verify or a review blocker follows `dev-flow`. If the King abandons an issue: mark it `failed`,
  offer to release the claim (class `release`, or a live yes), then continue or stop.
- A cap, a ceiling or an approval is never raised, widened or inferred to keep the run going.

## Retros

Retros happen at wrap-up (Q3), per driven issue, each with a default:

- PR already merged, or issue closed: default `run`.
- PR open: default `defer` (the hard `pr-merged` item would only be pending).

Retro policy is a defaultable decision answered at Q1. Run retros serially, inline in the main thread, with the
RETRO-CALL fields `caller: captain`, `autonomy: orchestrated`, `pr`, `merged`, `mode: auto`, `transcripts`
(the Q1 answer, default no) and `conclave-rollup` only for a plan parent. R2 and R3 are relayed in Q3 per
issue; nothing is posted without them. In semi-unattended mode the Captain never runs retros: it lists the
hand-off commands. A plan parent's retro is never run by the Captain; it is a hand-off
(`/retrospective #<plan>` after the children merge).

## Roll-up at Q3

A table: issue, kind, branch (full ref), PR, status, spend. Merge guidance names every branch by full ref and
orders the PRs with `retro_tools.py order`; its input fields are documented in
`.claude/context/retrospective/conclave-rollup.md`, and stacked PRs are ordered by base and head. Q3 also
lists parked items (offer to release their claims with their own yes), retro hand-offs, and any release or
cleanup the King might want. It asks before anything and never merges.
