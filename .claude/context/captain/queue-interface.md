# Queue interface (frozen)

The reference for the queue helper at `.claude/scripts/queue_tools.py` (stdlib only; it imports from
`retro_tools` and `conclave_tools`). Legion reuses `select`, `claim-check`, `infer-kind`, `drive-gate` (with
`--phase wave`) and `render --class claim --field by=legion` UNCHANGED. Any change to a key, name or exit code
here is a versioned break. Legion's own helper and its added exit code 8 are specified in
`.claude/context/legion/plan-interface.md`; it adds to this interface and never edits it.

Global option before the subcommand: `--config-root DIR`. Every file argument accepts `-` for stdin. Every
time-dependent subcommand accepts `--now ISO`. Subcommand names are flat; there is no nested `state init`.

## Subcommands

| Subcommand | Purpose | Read/write |
|---|---|---|
| `parse-args --text <str\|->` | Split `$ARGUMENTS` into a JSON object; refuse loop-ish forms | read |
| `select --input F\|- [--me L] [--approver L ...] [--now ISO] [--max-issues N]` | Enumerate, filter, prioritize into `queue/v1` | read |
| `claim-check --comments F\|- --run-id R --by captain\|legion [--approver L ...] [--now ISO]` | Claim status of one issue | read |
| `infer-kind --title T [--labels a,b] [--body-file F\|-]` | Agent-type inference | read |
| `drive-gate [--run-id R] --phase pre\|issue\|repoll\|wave [--ceiling-usd X\|none] [--max-issues N] --spent-usd X\|unknown --started N [--issue-costs a,b] [--state-dir D]` | Pure stop/ask/continue decision | read |
| `chain --plan F\|- [--issue-states F\|-]` | Execution order and branch bases for a Conclave plan | read |
| `render --class C --field k=v ... [--body-file F\|-]` | Deterministic text for a standing-consent class | read |
| `render-check --class C --text F\|- [--allow-mention LOGIN]` | Grammar check before a standing-consent post | read |
| `parse-reply --comments F\|- --run-id R --cp <issue>:<k> --approver L ...` | Read the King's async answer | read |
| `state-init ...` | Create the run state file (caps never above the config-derived ceiling; omitted or `none` ceiling adopts the config ceiling when one exists) | write, confined |
| `state-show --run-id R [--summary]` | Read and verify state | read |
| `state-advance --run-id R ...` | Validated transition or field update | write, confined |
| `state-reentry [--resume R] [--now ISO]` | Refuse concurrent or re-fired runs, and refuse while a Legion run is `active` | read |
| `wait --seconds N` | Bounded sleep (cap 600) | no write |

## Exit codes

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | render-check violations |
| 2 | bad input (includes a flag that tries to raise a cap) |
| 3 | state file unreadable, invalid, or caps tampered |
| 4 | illegal state transition or lock conflict |
| 5 | gate stop, or the repoll bound reached |
| 6 | gate ask (spend unmeasurable) |
| 7 | refusal (loop-ish invocation, or an active Captain or Legion run exists) |

## `parse-args`

Flags: `--plan <n|#n>`, `--semi-unattended`, `--max-issues N`, `--cap-usd X`, `--dry-run`,
`--resume <run-id>`. Output:
`{plan:int|null, semi_unattended:bool, max_issues:int, cap_usd:float|null, dry_run:bool, resume:str|null}`.

- `max_issues`: the effective value is `captain.max_issues`. A `--max-issues` above it exits 2 ("can only
  lower"); 0 or less exits 2.
- `cap_usd`: a number greater than 0 and not a bool. The "can only lower the ceiling" check belongs to
  `conclave_tools.compute_ceiling` at the gate.
- Exit 2: an unknown flag; positional text (`/captain` takes no issue ids); `--resume` with `--plan`; `--plan`
  with a non-positive-integer.
- Exit 7 (refusal): any of `--loop`, `--cron`, `--schedule`, `--background`, `--unattended`, `--every`,
  `--daemon`, or the token /loop. Output `{decision:"refuse", reasons:[...]}`.

## `state-reentry` and Legion

`state-reentry` also reads `.claude/state/legion/*.json` (read-only; it only looks at `status` and
`updated_at`). A Legion run whose `status` is `active` with `updated_at` inside the fixed 120-minute window
exits 7 with the reason `a Legion run is active: <run-id>`, on both the fresh-start and the `--resume` path.
The honest limit: Legion's durable marker is its state file, so a crashed Legion run stays `active` until the
window passes, and a Legion run that never wrote a state file cannot be seen.

## `queue/v1`

Input is a bare list, or an object:

```
{"issues":[{number:int, title:str, state:"open"|"closed" (any case, default open),
            labels:[{name}|str], assignees:[{login}|str], createdAt:ISO, body?:str,
            comments?:[{body, createdAt, author?:{login}|str, url?}], blocked_by?:[int]}],
 "blocker_states":{"<n>":"open|closed"},
 "open_prs":[{number:int, headRefName:str}]}
```

Output:

```
{"schema":"queue/v1","me":login|null,
 "queue":[{number,title,priority:"P0".."P3"|null,rank:int,created_at,kind,kind_reason,
           claim:{status:"free"|"mine"},blocked_by:[int]}],
 "skipped":[{number,title,reasons:[str]}],
 "stale_claims":[{number,holder:{run,by,at}}],
 "unresolved_blockers":[int],
 "truncated_possible":bool,"warnings":[str],
 "counts":{"input":n,"queue":n,"skipped":n}}
```

### Workability filter

An issue is skipped, with all reasons listed, if any applies:

- `state:closed`.
- `label:<name>` for any name in `queue.skip_labels`.
- `special-label:<name>` for the labels named by `labels.conclave`, `execution_log.label` or `release.label`.
  These come from config but are always skipped; they are not editable through `skip_labels`.
- `open-pr:#<pr>`: an open PR whose `headRefName` matches `^[^/]+/(\d+)-` and names the issue.
- `blocked-by:#<m>`: a blocker that is open, or whose state is unknown. An unknown state goes to
  `unresolved_blockers` and is treated as blocked, conservatively.
- `assigned:<login>`: an assignee not in the approver set or `--me`.
- `claimed:<by>:<run>`: held by another run per `claim-check`.
- `stale-claim:<run>`: the claim is older than `queue.claim_ttl_hours`. The issue is skipped and also listed
  in `stale_claims`.

Blockers come from two sources: the per-issue `blocked_by` list (the dependencies GET), and comment or body
lines matching `^Blocked by #(\d+)\s*$` (case-insensitive, line-anchored). Marker-looking lines inside quoted
text are ignored.

Priority: the key order is the sorted keys of `labels.priority`. No priority label gives
`rank = len(keys)` and `priority: null`. Several priority labels take the highest and add a warning. Sort key:
`(rank, createdAt ascending, number)`. A missing or invalid `createdAt` sorts last, with a warning.

`truncated_possible` is true when the input length is at least `queue.max_enumerate`, with a warning.

Resolving unknown blockers: after pass 1 the conductor fetches states for `unresolved_blockers` with
`gh issue view <m> --json state` through **inspect** and re-runs `select` once with `blocker_states`.

## `claim-check`

Marker grammar. A marker counts only when it is the first characters of a comment body (after `lstrip`) and
its author is in the approver set or `--me`. Other markers are ignored and counted in `ignored_markers`.

```
<!-- kingdom-claim v1 run=<id> by=<captain|legion> at=<ISO Z> -->
<!-- kingdom-claim-release v1 run=<id> at=<ISO Z> -->
```

Rules: a release removes that run's claim. Among the remaining claims the winner is the earliest by comment
`createdAt`, ties broken by the smallest run id. This makes the post-write re-read race-deterministic.

Output:

```
{"status":"free"|"mine"|"held"|"stale"|"lost",
 "holder":{"run","by","at"}|null,"ignored_markers":int}
```

`mine`: the winner has this run's id. `lost`: a claim by this run exists but another claim wins. `stale`: the
winner is older than the TTL.

## `infer-kind`

Output: `{kind:"implement"|"investigate"|"docs", reason:str, confidence:"high"|"low"}`. Rules, in order:

1. A body line `Kind: investigate|implement|docs` wins: the author's explicit directive (high).
2. A title matching `^(investigate|diagnose|why\b|root cause|spike)` (case-insensitive) gives `investigate`
   (high).
3. A `docs` label, and a body that does not mention `.claude/`, `CLAUDE.md` or `kingdom.config`, gives `docs`
   (high).
4. A `docs` label plus an instruction-file mention gives `implement` with reason `instruction-files-are-code`
   (high): instruction-file work is never docs.
5. Otherwise `implement`: high with a `bug` or `enhancement` label, low with none.

Low-confidence kinds are shown at Q1 for the King to confirm. All kinds are proposals.

## `drive-gate`

`--ceiling-usd` comes from `conclave_tools.py ceiling` unchanged. `--run-id` is optional. Without it
(the Phase 2 pre-drive gate, before any state exists) `--ceiling-usd` and `--max-issues` are required and
come from config. With it, the caps (`max_issues`, ceiling) come from the verified state file, checking
`caps_hash` (exit 3 on tamper or an unreadable file; `--state-dir D` selects the directory, default the
confined state directory); `--ceiling-usd` and `--max-issues` on the command line can only LOWER them, never
raise them. `--spent-usd` and `--started` are always required. The gate calls
`conclave_tools.decide(ceiling, spent, started+1, max_issues, issue_costs)` with the effective caps.

Ordering: the Phase 2 pre-drive gate uses the argv form; `state-init` runs immediately after the Q1 go; every
later `drive-gate` call uses `--run-id R`.

`state-init` never accepts a ceiling above the config-derived ceiling (`conclave_tools.compute_ceiling`); a
higher value exits 2. An omitted or `none` `--ceiling-usd` adopts the config ceiling when one exists (null
only when the config has none). Output:
`{decision, reason, remaining_usd, issues_left, phase}`. The `rounds` reason is renamed `queue-cap`. Exit
codes: continue 0, stop 5, ask 6. The `phase` is echoed and selects only wording; `wave` is reserved for
Legion.

The run status `refused` is reserved: it is a valid terminal status in the schema, but no helper path
currently reaches it (refusals exit 7 before any state exists).

## State file

Location, schema `captain-state/v1`, invariants and both transition tables:
`.claude/context/captain/state-and-resume.md`. Run id is `YYYYMMDDTHHMMZ-<4hex>` or `--run-id`, matching
`[A-Za-z0-9._-]+`.

## `chain/v1`

Input: the JSON from `conclave_tools.py tasks`, plus an optional `--issue-states` mapping
`"<n>" -> {state:"open"|"closed", has_open_pr:bool}`. Output:

```
{"schema":"chain/v1",
 "steps":[{task, issue:int|null, title, kind, prio, size, deps:[T..],
           base:{"type":"default"}|{"type":"stack","task":"Tk"}|{"type":"wait","tasks":["Tk",...]},
           action:"adopt"|"create"|"skip-closed"|"skip-has-pr", order:int}],
 "warnings":[str]}
```

- Order: topological, ties broken by priority rank then `T` number. A cycle exits 2.
- Action: `adopt` for `issue:#n` on an open issue, `create` for `issue:new`, `skip-closed` or `skip-has-pr`
  from the states.
- Base rule: (1) the deps considered are those whose kind is implement or docs and whose action is neither
  `skip-closed` nor `skip-has-pr`; a closed-issue dep is presumed merged. (2) None gives `default`.
  (3) Exactly one gives `stack` on it. (4) Several give `stack` on the one that transitively depends on all the
  others; if none qualifies, `wait` on all of them. (5) Investigate deps never stack: the base is `default`.
- A `wait` step is parked (`needs merge of <tasks>`) in a serial run.
- A marker status of `ceiling-stop` or `rounds-stop` produces the warning `flagged-plan`.

## Standing-consent classes (`render`, `render-check`)

The class list and what each covers is the table in `.claude/context/captain/semi-unattended.md`; the helper
constant `CONSENT_CLASSES` is `("claim","release","park","milestone","checkpoint")`. TEXT below is the
character class `[A-Za-z0-9 .,:;#()/_-]`, which excludes `@`, backtick, `<`, `>`, `|` and quotes. No class
allows an `@` mention, except `checkpoint` through `--allow-mention`.

| Class | Marker (line 1) | Allowed body lines (regex) | Max body lines |
|---|---|---|---|
| `claim` | `<!-- kingdom-claim v1 run=R by=B at=T -->` | `^Grabbing this\.$` or `^Grabbing this; branch [A-Za-z0-9._/-]{1,100}\.$` | 1 |
| `release` | `<!-- kingdom-claim-release v1 run=R at=T -->` | `^Released: TEXT{1,120}$` | 1 |
| `park` | `<!-- kingdom-captain v1 kind=park run=R at=T -->` | `^Parked: TEXT{1,120}$`, then optional `^Resume with /captain --resume [A-Za-z0-9._-]+$` | 2 |
| `milestone` | `<!-- kingdom-captain v1 kind=milestone run=R at=T -->` | `^Dev log: TEXT{1,80}$` first, then up to 4 of `^(Branch\|Base\|Sha\|PR\|Status): TEXT{1,160}$` | 5 |
| `checkpoint` | `<!-- kingdom-captain v1 kind=checkpoint run=R cp=<issue>:<k> hash=<12hex> at=T -->` | free payload, at most 30000 chars, no line over 2000, unchanged by `redact`; last line exactly `Reply on a new comment: approve \| amend <text> \| reject <reason>.` | n/a |

- The marker `hash` is the first 12 hex of the sha256 over everything after the marker line; `render-check`
  recomputes it.
- Run id R matches `[A-Za-z0-9._-]+`. Timestamp T is a valid ISO Z.
- An unknown class exits 2. Any violation exits 1 and lists every problem.

## `parse-reply`

- A reply is a comment after the newest `kind=checkpoint` comment in the thread for this run and `cp`, authored
  by one of the `--approver` logins, that does not begin with any `<!-- kingdom-` marker. The newest
  checkpoint comment in the thread must be for the requested `cp`; otherwise the decision is `none`.
- Grammar, on the first non-blank line, case-insensitive:

| Line starts with | Decision |
|---|---|
| `approve`, `approved`, `yes` | `approve` |
| `reject`, `no`, `stop` | `reject` |
| `amend`, `change` | `amend` |
| anything else | `unclear` (never an approval) |

- The latest decisive reply wins, so an approve followed by a later reject is a reject. An `unclear` reply
  after the last decisive reply downgrades the decision to `unclear`.
- The checkpoint hash is recomputed over the posted body; when it differs from the marker's `hash`, every
  approval is ignored (the text changed after it was rendered) and the result is not an approval.
- Staleness: a checkpoint comment marked edited (`includesCreatedEdit` true, or `updatedAt` differing from
  `createdAt`, whichever the input carries) gives `stale: true`; the decision counts as unanswered and the
  conductor re-asks with a new comment.
- Output: `{"decision":"approve"|"reject"|"amend"|"unclear"|"none", "words":str, "text":str(redacted, <=500),
  "reply_url":str|null, "checkpoint_url":str|null, "stale":bool}`. `words` is the King's verbatim reply line,
  recorded in `approvals` and passed to **confirmation-relay** as the King's own words.
- Verify the real `gh issue view --json comments` field names (`author`, `url`, `includesCreatedEdit`) on the
  first sandbox run; fixtures are synthetic until then.

## `wait`

`--seconds N` is clamped to 0..600, sleeps, then prints `{"slept":N}`.

## `--heartbeat`

`state-advance --heartbeat` is accepted but advisory: any `state-advance` write refreshes `updated_at`.
