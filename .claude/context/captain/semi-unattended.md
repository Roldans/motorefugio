# Semi-unattended mode

Opt-in with `--semi-unattended`. The King is present at Q1 and the session stays open. Checkpoints are
delivered as issue comments and answered by an approving reply comment, so the King can answer from another
device. Nothing about the gates changes: this mode moves where a checkpoint is relayed, never whether it
exists. It never merges or deploys, and it never runs under a loop, cron or background session.

## Mode flag on every `git-manager` call

In a semi-unattended run EVERY `git-manager` call the conductor makes, for every operation including the
read-only ones, MUST carry `mode: semi-unattended`. This is the single authoritative statement; the skill,
`queue-loop.md` and the `git-manager` hard rule point here. Without the flag `git-manager` cannot refuse a
`prohibited` operation, so a call missing it is a conductor error: stop the run as `paused` and tell the King.
A supervised run never sets the flag.

## Gate taxonomy

Class A: never pre-authorizable, never defaultable. Each needs a live, specific yes at that moment (chat, or
an `approve` reply bound to that exact checkpoint):

- merge, auto-merge, deploy, release-cut, deploy-dispatch
- any `gh api` write outside the listed operations
- approval of any `dev-flow` CHECKPOINT: plan, findings, and the commit, push and PR text
- issue creation (follow-ups, `issue:new` tasks, execution-log anchors; refused outright while
  semi-unattended, see below)
- label setup (refused outright while semi-unattended, see below)
- issue close and post-merge-closure
- cleanup, worktree teardown, branch deletion, rebase
- retro comment, retro closure
- any comment addressed to a person
- raising any cap or ceiling
- resuming past a ceiling stop
- edits to instruction files or config

Issue creation and label setup are refused in semi-unattended mode, not merely gated. A batch yes at Q1 (for
example for the `issue:new` drafts of a plan run) never satisfies Class A creation here. If a run needs either
(a plan with an `issue:new` task, or a missing `labels.priority` label), the run stops, or parks that item,
with a message telling the King to create the issues or run label setup in a live, non-semi-unattended session
first and then start a fresh run. Both remain available in supervised mode.

Class B: standing consent, pre-authorizable at Q1. Only the five template-bound classes in the table below,
only on issues of the approved queue.

Class C: defaultable decisions, answered at Q1; the recommended default applies if no live answer comes:

- park versus wait before a branch exists (default: park)
- retro policy (default: defer)
- transcript sweep (default: no)
- kind overrides (default: accept the inferred kind)
- truncation (default: drive the first `captain.max_issues`)

## Standing-consent classes

| Class | What it covers | Target |
|---|---|---|
| `claim` | assign plus the claim comment | an issue in the approved queue |
| `release` | claim-release comment | an issue this run claimed |
| `park` | the park comment | an issue in the queue |
| `milestone` | a dev-log milestone comment | the plan issue or a queue issue this run drives |
| `checkpoint` | delivering a checkpoint payload as a comment | the issue being driven |

Class to operation mapping (a class authorizes only its own operation, never any other):

| Class | Operation that posts it |
|---|---|
| `claim` | **assign-grab** (assign plus the claim comment) |
| `release` | **assign-grab** (claim-release comment) |
| `park` | **issue** (comment) |
| `milestone` | **dev-log** |
| `checkpoint` | **issue** (comment) |

The marker and body grammar of each class is in `queue-interface.md`. The helper constant `CONSENT_CLASSES`
lists exactly these five names.

Standing consent, spelled out:

1. At Q1 the conductor shows each class with a worked example rendered by `queue_tools.py render`. The King's
   yes names the classes, quoted verbatim into the state file's `approvals`.
2. It covers only instances that pass `queue_tools.py render-check --class <c>` for an issue in the approved
   queue.
3. Each instance still passes **confirmation-relay**. The pass 2 call carries `standing-consent: <class>`,
   `render-check: ok`, the King's quoted startup words and `body-file: <path>` (plus `title-file` where a
   title is posted): the file rendered with `queue_tools.py render --class <c>` and accepted by `render-check`,
   written outside the repo before the call and never re-typed.
4. `git-manager` runs `render-check --class <c> --text <body-file>` itself on that same file, treats a
   non-zero exit as pass 1 (no write), and posts that file.
5. Consent expires at the end of the run. A resume asks again.
6. A standing yes never authorizes anything in class A, nor any operation other than the one mapped to its
   class in the table above.
   Carve-out: the `checkpoint` class may carry the single configured `captain.notify_handle` mention. That is
   the only exception to "no comment addressed to a person"; no other class and no other handle qualifies.
7. In supervised mode the `claim` class is shown as a batch of exact texts and the yes covers exactly those
   texts (the same batch-yes precedent as the execution log in `confirmation-relay.md`).

## Operation classification

Every operation in the `git-manager` index appears exactly once. While a call carries `mode: semi-unattended`,
`git-manager` refuses any operation marked `prohibited`. An `allowed` operation is still behind the gate stated
in its note (for `issue`, `allowed` means comment, read and re-label only, except re-label to `copilot-ok`, which is refused). A new operation added to the index must get a row here.

| Operation | Class | Note |
|---|---|---|
| `preflight` | allowed | read-only identity and repo checks |
| `resolve` | allowed | no GitHub writes; the opt-in freshness fetch updates only `refs/remotes/origin/<base>` |
| `inspect` | allowed | read-only; also the confined state writes of the queue helper, and the confined local-config write of the onboarding helper (`write-config --apply`), refused while semi-unattended |
| `branch` | allowed | after CHECKPOINT 1 approval; clean tree required |
| `commit` | allowed | only after the CHECKPOINT 3 `approve` reply |
| `push` | allowed | only after the CHECKPOINT 3 `approve` reply; never forced |
| `pr` | allowed | only after the CHECKPOINT 3 `approve` reply; never merges |
| `issue` | allowed | COMMENT-ONLY here: the park and checkpoint classes, plus read and re-label; issue creation and label setup are refused with no write; re-label to `copilot-ok` is refused too |
| `assign-grab` | allowed | the `claim` and `release` classes only |
| `dev-log` | allowed | the `milestone` class only |
| `relationships` | allowed | links between issues that already exist, approved at Q1 for a plan run |
| `confirmation-relay` | allowed | every write passes it, per instance |
| `worktree` | prohibited | hygiene belongs to a live session |
| `rebase` | prohibited | rewrites history; live yes only |
| `bot-review` | prohibited | review loops need the King |
| `peer-review` | prohibited | review loops need the King |
| `release-cut` | prohibited | class A |
| `deploy-dispatch` | prohibited | class A |
| `execution-log` | prohibited | creates issues; class A |
| `attachments-index` | prohibited | not part of a queue run |
| `post-merge-closure` | prohibited | closes issues; class A |
| `reply` | prohibited | comments addressed to people; class A |
| `cleanup` | prohibited | deletes branches and worktrees; class A |

The onboarding helper's `write-config --apply` is the only local-config write reachable through **inspect**; a call that carries `mode: semi-unattended` is refused and writes nothing.

Also prohibited while semi-unattended, whatever the operation: `reset --hard`, `clean`, `branch -D`, any
force-push and `gh pr merge`. The Gatekeeper hook blocks these independently.

## Async checkpoint delivery

1. Render a `checkpoint` comment: the full `dev-flow` payload and the recommended defaults, explained in
   everyday language per `dev-flow` section 2 (what a yes authorizes, what no or amend does). Add an `@` tag
   only if `captain.notify_handle` is set (it is the only allowed mention).
2. Post it through **issue** (comment) with the standing-consent pass.
3. `queue_tools.py state-advance` records `checkpoint:{id, url, at}`.
4. Poll through **inspect**: `gh issue view <n> --json comments`, piped into `queue_tools.py parse-reply`.
   `parse-reply` recomputes the checkpoint hash over the posted body and ignores every approval when it does not
   match the marker's `hash` (the posted text changed since it was rendered). An `unclear` reply after the last
   decisive reply downgrades the decision to `unclear`: a later ambiguous comment withdraws an earlier
   approval until the King states a clear one.
5. `approve` goes to the relay with the King's own words. `amend` loops the plan. `reject` fails the issue
   (releasing the claim needs its own yes). `unclear` or `stale` re-asks with a new checkpoint comment.
6. An approval is valid only for the exact text of that checkpoint. If the payload changes, re-post and re-ask.

Approvers: `captain.approvers` lists the logins whose replies and markers count. Empty means the active `gh`
account from **preflight**. GitHub does not notify an account of its own comments, so with a single account
nothing is pushed to the King; Q1 says so and the King polls the thread.

## Bounded re-poll and park-and-cycle

- One wait is `captain.repoll_minutes`, spent as chunks of at most 540 seconds through `queue_tools.py wait`.
  Each cycle calls `queue_tools.py state-advance --wait-seconds`, which counts against `captain.max_repolls`.
  The total wait bound per run is `repoll_minutes x max_repolls` (120 minutes at the defaults).
- Before a branch exists, an unanswered first checkpoint after one interval gets a `park` comment and the run
  moves to the next item. A parked item never has a branch.
- When the queue is exhausted, re-poll the parked items by cycle.
- When `waits.count` reaches `captain.max_repolls`, the run ends `paused` or `stopped`. Never continue past it.
- Wrap-up lists the parked items. Releasing their claims is offered with its own yes (class `release`).
- Re-probe whether the harness offers a native wake or scheduling facility before relying on `wait`; the
  helper is the portable fallback and a past observation is not current evidence.
