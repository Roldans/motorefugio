---
name: retrospective
description: >-
  Operating contract for the retrospective on one issue: detect leftovers, resume pending work, sweep
  evidence, write a structured comment, triage follow-ups, and (only on the King's approval) post it and
  close the issue. Use when running /retrospective, or when an issue's PR has merged and the loop needs closing.
---

# retrospective

The Chronicler's contract. It turns what happened on one issue into a durable, re-runnable record: a single
comment on the issue with a machine-readable Pending block. It proposes; the King decides. Repo-specific
rules in the target repo's own `CLAUDE.md` override anything here. Values come from `kingdom.config.json` via
`python .claude/scripts/config_resolver.py --get <key>`.

Detail lives in `.claude/context/retrospective/`:
`comment-format.md` (template, grammar, kinds), `sweep-sources.md` (evidence commands),
`conclave-rollup.md` (parent issues with children), `autonomy-contract.md` (RETRO-CALL and RETRO-RESULT).
The deterministic helper is `python .claude/scripts/retro_tools.py` with subcommands `pending`, `lint`,
`transcripts` and `order`.

## Roles and conventions

- The main-thread session is the conductor; it holds every `[CHECKPOINT]` (R1, R2, R3) in plain chat.
- The conductor composes text and judges. It does not run git or `gh`: `git-manager` runs them, reads through
  **inspect** and **resolve**, writes only the exact approved text. The `retro_tools.py` helper also runs
  through **inspect**.
- `issue-writer` drafts follow-up issues; `comment-writer` is not used (the retro comment is a record-only
  comment, below).
- Every repo fact comes from a command result in this session, never from memory or an earlier session.
- If this skill runs inside a spawned agent, it follows the returned-checkpoint contract of `dev-flow`: on a
  checkpoint it returns the complete payload with `status: needs-input` and STOPS. See
  `.claude/context/retrospective/autonomy-contract.md`. In orchestrated mode there is no R1 and consent is
  never inferred; the caller (the main thread, or an orchestrator that itself returns `needs-input`) spawns
  the retro and relays the checkpoints.

## Phase 1 Cleanup (detect only)

Through **resolve** and **inspect**, list: worktrees (`git worktree list`; keep every worktree path, the
transcript sweep needs them), local branches merged into the base but not pruned (`git branch --merged`),
the dirty/clean state of the tree, and remote-tracking branches whose PR is merged. Execute nothing. Keep the
list as numbered cleanup proposals `c1`, `c2`, ... for Phase 7.

## Phase 2 Resume-pending check

1. Fetch the issue comments (`gh issue view <n> --json comments`) through **inspect** and feed them to
   `retro_tools.py pending --comments -`. When `github.account` is non-empty, add `--author <github.account>` so
   a retro marker pasted or forged by another account is never taken as the prior run. If the King switches GitHub
   accounts between runs, the prior run is not found and the next retro becomes run 1.
2. `found: true`: load `run`, `status` and `items`; set `window_start` to the marker `at`. This run is
   `run + 1`.
3. Exit 3 (marker present, Pending block malformed): STOP. Show the helper's stderr (comment URL and
   problems) and offer: the King repairs the comment; the King supplies the items; or treat this as run 1
   with a note in Session notes. Never guess the items. Spawned: return `needs-input` with that payload.
   Other exit codes: 1 is a lint violation, 2 is bad input, 4 is a dependency cycle in `order`.
4. `found: false`: this is run 1 and the window is the whole history.

A retro comment is recognised only when the body STARTS with the marker; a human comment that quotes the
marker is ignored (the helper enforces this).

## Phase 3 Intake

Read the issue (state, labels, body, acceptance criteria) and its linked PRs through **inspect**. A PR is
this issue's PR only if it closes the issue (`closingIssuesReferences`) or its body or branch ties it to the
issue (`Refs #<n>`, a branch named for the issue). A PR that merely mentions `#<n>` is listed at R1 as
"mention only"; it gets no HARD item unless the King confirms it as this issue's PR.
Decide the mode: **Conclave mode** when the issue carries the label from `labels.conclave` AND the roll-up was not
declined (see R1); otherwise a normal retro. Autonomy is `supervised` unless the caller passed a RETRO-CALL saying otherwise.

**[CHECKPOINT R1]** (supervised only). Explain that confirming the scope starts the review of the run's
evidence; declining the transcript sweep skips only that source. This checkpoint does not post or close
anything. Show the issue and PR facts found, the retro run number and window, and ask:
1. Scope: confirm the issue (and its PR) to retro.
2. Transcript sweep yes/no. Recommended yes, but it needs an explicit yes; silence is a no. Limited to
   sessions from this repo and its worktrees. A no skips the `[session]` source entirely.
3. Conclave roll-up yes/no (only offered in Conclave mode). A no runs a normal retro (see
   `.claude/context/retrospective/conclave-rollup.md`, "When declined").

In orchestrated mode R1 does not exist: the RETRO-CALL fields `transcripts` and `conclave-rollup` carry
the answers (see the autonomy contract); absent means no and the default for the roll-up.

## Phase 4 Sweep

Run the read-only sources in `.claude/context/retrospective/sweep-sources.md` through **inspect**, for the
window set in Phase 2. Build an evidence ledger. Every fact carries one tag: `[git]`, `[issue]`, `[pr#<n>]`,
`[run]`, `[session]`. A source that returned nothing yields "not observed via <source>", never a guess.
Summarize; never paste logs, diffs or transcript text. In Conclave mode also build the roll-up per
`.claude/context/retrospective/conclave-rollup.md`. If the sweep was declined at R1, add the Session notes
bullet `- [session] not swept (declined at R1)`.

On a re-run, after Phase 4: if the prior status was `clean`, the issue is closed, every HARD re-check still
holds, and there is no new commit, comment, PR or run since `at`, return "nothing to do" and STOP. There is
no R2 or R3. No-op detection happens only after Phase 4; if it triggers, skip R2 and R3 and ask nothing
further. Cleanup proposals alone do not count as a change.

## Phase 5 Synthesis

1. Compose the comment exactly per `.claude/context/retrospective/comment-format.md`: marker line first,
   the sections, the Pending block, the footer. Obtain `at` from `date -u +%Y-%m-%dT%H:%M:%SZ` run through
   `git-manager` **inspect**; never invent it.
2. Classify every pending item:
   - **HARD**: blocks closure and has a deterministic re-check by kind (`pr-merged`, `threads-resolved`,
     `checks-green`, `criteria-done`, `child-merged`, `manual`). Examples: an open PR, an unchecked
     acceptance criterion, an unresolved review thread, a failing check.
   - **SOFT**: never blocks. Follow-ups (`f`), lessons (`l`), cleanup proposals (`c`).
   An item already satisfied appears as `[x]` on any run, including run 1.
3. `status=clean` only if no HARD item is unchecked.
4. Lint the draft: hand the verbatim text to `git-manager` **inspect**, which writes it to a temp file
   (quoted heredoc) and runs `python .claude/scripts/retro_tools.py lint --body-file <file>` (or
   `--body-file -` with the text on stdin), adding `--conclave` only in Conclave mode (label present and roll-up accepted; a declined roll-up lints without it) and `--footer-tag "<git.attribution.ai_tag>"` (it enforces the footer
   as the last line), then deletes the file.
   Fix every violation it lists and re-run until exit 0. Never relax the text to dodge a lint rule.
5. Privacy check: no tokens, emails, home paths; transcript content only paraphrased (at most 15 words quoted).

## Phase 6 Follow-up triage

**[CHECKPOINT R2]** Show one table of every follow-up and lesson, each with a recommended default:

| Id | Item | Recommended |
|---|---|---|
| f1 | <follow-up> | file / keep Pending / drop |
| l1 | <lesson> | keep Pending (proposal) / drop |

Explain that each choice only decides what to include in the final draft; filing any follow-up issue needs
its own separate yes.
- Choosing **file** for a follow-up: hand the item to `issue-writer`, show its payload, and relay it through
  **confirmation-relay**; `git-manager` **issue** files it only after a clear yes for that exact payload.
  Each filing has its own yes. Show the payload's `COPILOT-OK:` line; approve `copilot-ok` per draft; a batch yes covers it only for drafts whose `COPILOT-OK:` line was shown. A follow-up stays DRAFT (unchecked, not filed) until that yes. After filing,
  mark it `[x]` with "filed as #<n>".
- Lessons are proposals only. The retro writes no memory file; it hands the lesson to the King as text to
  save.
- A follow-up that would change an instruction file (`.claude/`, `CLAUDE.md`, config) becomes a DRAFT issue
  (type from `labels.types`); the retro never edits those files.
- A decision per item is required; silence means keep Pending.

Order of operations: R2 approvals, file the approved follow-ups, compose the final text with the filed
numbers, then R3 on that exact text. Update the Pending block and re-lint after the triage. If R3 is declined
after follow-ups were filed, tell the King the filed numbers and offer a minimal comment recording them.

## Phase 7 Final

**[CHECKPOINT R3]** Explain that yes posts the exact comment and separately authorizes closure only if the
user also says yes to that closure; declining closure leaves the issue open. Show the exact final comment
text; the closure decision with its reasons, the exact closure note text the conductor composed, and the
cleanup proposals from Phase 1. Ask for a clear yes on the
exact comment text, a separate yes/no on the closure note (its own yes, relayed through
**confirmation-relay**), and a yes/no per cleanup proposal (`c1`, `c2`, ...).

- Issue already closed: state "closure: skipped, issue already closed" and ask no closure question.
- Issue has no PR (non-Conclave): state "ready to close manually" in the payload and in the Executive
  Summary and ask no closure question.

After a clear yes, in this order:
1. **preflight**, then `git-manager` **issue** posts the comment verbatim via **confirmation-relay**
   (`approved: yes`, the King's words, text unchanged since shown; the text was written to a file outside the repo and shown via Read with its `sha256` at R3, and that file is passed as `body-file`/`title-file` with the `sha256` (dev-flow section 15)).
2. If closure is eligible and approved: re-verify the PR as MERGED through **inspect**, then
   `git-manager` **post-merge-closure** (the conductor composes the closure note and relays it; for an issue with several PRs it passes every merged
   PR of this issue (see Phase 3)).
3. For approved leftovers: **worktree** teardown and **cleanup**, each on its own approval.

Without a yes at R3 no retrospective comment is posted.

### Posting and closure rules

- The retro comment is a record-only system comment (see `CLAUDE.md` carve-out): audience is the issue
  thread, no `@handle` needed, still approved as exact text.
- Closure eligibility, all re-verified now via **inspect**: the issue is OPEN; every PR of this issue (see
  Phase 3; a mention-only PR does not count) that is not closed-unmerged is MERGED (one HARD `pr-merged:<n>` per such PR); and no HARD item is
  unchecked.
- Never reopen an issue. A retro on an already-closed issue is allowed: it skips closure and says so.
- An issue with no PR (non-Conclave) is never closed by the retro; report it as "ready to close manually".
  A Conclave parent has no PR by design: see Conclave mode.
- An open issue is allowed. It gets HARD items only for what is actually unfinished (open PR, unticked
  criteria, unresolved threads, failing checks); closure then follows the normal rule. "Never closed here"
  applies only when no PR exists (non-Conclave) or a HARD item is unchecked.
- `checks-green:<pr>` uses the newest run per workflow on the PR branch, not `statusCheckRollup` (see
  `sweep-sources.md`).

## Re-runs

Each run posts a NEW comment (`run=k+1`); a prior retro comment is never edited. On a re-run:
- Carry resolved items as `[x]` and keep every id unchanged.
- Sweep only since the last marker `at`, and re-check every HARD item by its kind. A resolved item whose
  re-check now fails is UNCHECKED again (regression rule).
- `c<n>` cleanup items are SOFT, proposed only at R3 time; on a re-run, re-run Phase 1 detection and tick
  those that are gone.
- Do not re-draft follow-ups already filed.
- "Nothing to do" is defined in Phase 4.

## Conclave mode

Applies only when the issue has the Conclave label AND the roll-up was accepted; a declined roll-up is a normal retro.
Per `.claude/context/retrospective/conclave-rollup.md`: discover children, roll up their state, order
their merges with `retro_tools.py order`, add a `### Conclave roll-up` section, and generate the parent's
Pending (a HARD `child-merged:<n>` per unmerged child; a SOFT "run retrospective on #<n>" follow-up per
child with no retro). The parent retro does not re-run child retros. The parent has no PR: it is eligible
for closure when every child issue is CLOSED, every child PR is MERGED (re-verified now via **inspect**) and
no HARD item is unchecked; closure goes through **post-merge-closure** on the parent issue (listing the
child PRs) with the King's separate yes.

## Never

- Write memory files or instruction files.
- File an issue, close an issue, or clean up anything without its own explicit yes.
- Post a retrospective comment before R3, or post text that differs from the approved text.
- Paste transcript or log text, or include a secret, an email or a home path.
- Edit a prior retro comment, or reopen an issue.
- Infer consent from silence or from an earlier approval.
