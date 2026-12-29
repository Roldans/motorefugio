# Plan interface (frozen)

The reference for the Legion helper at `.claude/scripts/legion_plan.py` (stdlib only). It imports `atomic_write`,
`state_lock`, `inside`, `RUN_ID_RE`, `safe_text`, `is_int`, `gate_decision`, `scan_runs`, `read_state` and
`REFUSAL_FLAGS` from `queue_tools` unchanged; `queue_tools.py` itself is never edited. Any change to a key, a
name or an exit code here is a versioned break.

Global option before the subcommand: `--config-root DIR`. Every file argument accepts `-` for stdin.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | ok |
| 1 | lint violations |
| 2 | bad input (includes a flag that tries to raise a cap) |
| 3 | state file unreadable, invalid, or caps tampered |
| 4 | illegal state transition or lock conflict |
| 5 | gate stop |
| 6 | gate ask (spend unmeasurable) |
| 7 | refusal (loop-ish invocation, unsupported mechanism, no budget cap, or an active run exists) |
| 8 | conflict, or a confinement violation |

The same table appears in the helper's docstring and in its tests.

## Subcommands

| Subcommand | Args | Output | Exits |
|---|---|---|---|
| `parse-args` | `--text` with positional ids (`#12` or `12`), `--max-issues`, `--wave-size`, `--cap-usd`, `--child-cap-usd`, `--wave-cap-usd`, `--chain`, `--dry-run`, `--resume` | `{mode: named\|enumerate, ids, caps, chain, dry_run, resume, mechanism, mechanism_supported}` | 7: loop-ish flags, the harness loop token, `--semi-unattended`, `no-budget-cap` when enumerating; 2: a non-issue id, a duplicate, more ids than `max_issues` |
| `plan` | `--input` (a queue `select` output) `[--wave-size N] [--max-issues N] [--chain] [--mode]` | `legion-plan/v1` | 0, 2 |
| `render-table` | `--plan` | deterministic markdown table | 0, 2 |
| `conflict` | `--plans` `[--prior]` | `legion-conflict/v1` | 0; 8 on `block` or `unknown` |
| `confine-check` | `--input` | `{ok, violations:[{child, code}]}` | 0, 8 |
| `gate` | `--run-id R --scope total\|wave\|child [--wave N] [--child N] --spent-usd X\|unknown` | `{decision: go\|stop\|ask, scope, reason, remaining_usd}` | 0, 5, 6 |
| `state-init` | `--plan`, the caps flags, `--mechanism`, `--chain`, `--enumerate` | the run id and path | 0, 2, 3; 7 `no-budget-cap` with `--enumerate` and no USD ceiling |
| `state-show` | `--run-id [--plan-of N]` | the state document, or child N's stored approved plan | 0, 2, 3 |
| `state-advance` | `--run-id R --child N --to <status> [--wave N] [--plan-text F\|-]`; `--wave N --wave-status <s>`; without `--child`, `--to <run status>` | the updated child (or run) | 0, 2, 3, 4 |
| `state-reentry` | `--run-id R`, or none | `{decision}`; `--run-id` resumes a `paused`, `wave-stop` or orphaned run; refuses on any recent `active` Legion run OR an `active` Captain run (it also scans `.claude/state/captain/`) | 0, 7 |

Read/write: only `state-init` and `state-advance` write, and only under the gitignored
`.claude/state/legion/` (the state file `<run-id>.json` and, from `state-advance --plan-text`, the plan sidecar
`<run-id>/child-<N>.plan.txt`). Every other subcommand is read-only.

## `parse-args`

- Positional ids: `#12` or `12`. Any other positional token exits 2. A duplicate id exits 2. More ids than the
  effective `max_issues` exits 2.
- Every cap flag (`--max-issues`, `--wave-size`, `--cap-usd`, `--child-cap-usd`, `--wave-cap-usd`) can only
  LOWER the configured value; a higher value exits 2; a bool or a non-positive number exits 2.
- `mode` is `named` when ids are given, else `enumerate`. Enumerating with a null budget ceiling and no
  `--cap-usd` exits 7, reason `no-budget-cap`.
- Exit 7 for `--loop`, `--cron`, `--schedule`, `--background`, `--unattended`, `--every`, `--daemon`,
  `--semi-unattended`, or the harness loop token. Output `{decision:"refuse", reasons:[...]}`.
- `mechanism` is `legion.mechanism`; `mechanism_supported` is true only for `agent`. With `--resume R` they
  report the run's FROZEN mechanism read from R's state (the config may have changed since; exit 3 if the state is
  unreadable), not the current config.
- `caps` -> `state-init` flags (the conductor passes the caps it was handed, one flag each; `state-init`
  freezes them and every flag can only lower): `caps.ceiling_usd` -> `--ceiling-usd` (`none` when null),
  `caps.child_cap_usd` -> `--child-cap-usd`, `caps.wave_cap_usd` -> `--wave-cap-usd`, `caps.max_issues` ->
  `--max-issues`, `caps.wave_size` -> `--wave-size`. A null `child_cap_usd` or `wave_cap_usd` omits its flag.
  `mode: enumerate` adds `--enumerate`, which makes `state-init` exit 7 `no-budget-cap` unless a USD ceiling
  results.

## `plan` and `legion-plan/v1`

`{waves:[{n, children:[{number, rank, kind, base}]}], deferred:[{number, reason}], not_driven:[...]}`.

- Children are layered by in-selection blockers, then chunked by wave size in `select` order. `select` skips a
  dependent of a selected blocker with the reason `blocked-by:#m`; `plan` re-derives dependents from those skip
  reasons (m in the selection).
- Default: a dependent is deferred as `needs-merge:#m`. With `--chain` (and the King's yes per pair) it goes in
  a later wave with `base:{type:"stack", issue:m}`; otherwise `base` is the default base.
- `investigate` kind goes to `deferred` with a pointer to `/captain` or `/investigate`.
- Issues past `max_issues` go to `not_driven`.

## `conflict` and `legion-conflict/v1`

Input `{children:[{number, rank, wave, plan:"<plan text>"}]}`. Output
`{status: clear|block|unknown, pairs:[{a,b,paths}], keep:[], defer:[], unknown:[], warn:[]}`.

The plan text carries a block of lines between `PLANNED-FILES` and `END-PLANNED-FILES`, each
`- create|modify|delete: <repo-relative path>`, or the one-line rename form `- rename: <old> -> <new>` (a
space on each side of the arrow; both paths count as planned). Normalization: forward
slashes, case-insensitive compare, a trailing `/` means a subtree, no globs, no `..`, no absolute path, at
most 200 entries.

- A missing or malformed block makes that child `unknown`; unknown children are deferred unless the King
  overrides.
- An overlap by exact path or subtree prefix blocks. Same-directory adjacency is informational only.
- `--prior` (earlier-wave children still unmerged) yields warnings only.
- Greedy resolution, sorted by (rank, number): the lower-priority child (higher rank value, then higher
  number) is deferred. No stacking is used to resolve a conflict.

## `confine-check`

Input (exact JSON schema; `-` reads stdin). A missing key, a wrong type or a bad path is exit 2.

```json
{
  "main": {"path": "/abs/repo",
           "before": {"head": "abc1234", "changed": []},
           "after":  {"head": "abc1234", "changed": []}},
  "children": [
    {"number": 10, "branch": "feat/10-a", "worktree": "/abs/wt/10-a",
     "plan": "PLANNED-FILES\n- modify: src/a.py\nEND-PLANNED-FILES\n",
     "before": {"changed": []},
     "after": {"branch": "feat/10-a", "commits_ahead": 0, "remote_branch_exists": false,
               "changed": ["src/a.py"]}}
  ]
}
```

- `main.before` and `main.after` are `{head, changed}`: any difference in either is `main-tree-touched`.
- Per child: `number`, `branch`, `worktree`, `plan` (the child's APPROVED plan text, required; a missing,
  malformed or unusable `PLANNED-FILES` block is treated as an EMPTY planned set, so every changed path is
  `out-of-plan`: fail-closed), `before:{changed}`, and `after:{branch, commits_ahead, remote_branch_exists,
  changed}`. Only paths in `after.changed` and not in `before.changed` are judged against the plan.
- The producer procedure (which `inspect` commands fill each field) is in
  `.claude/context/legion/wave-loop.md`, section "Snapshots and `confine-check` input".

Violation codes:

| Code | Meaning |
|---|---|
| `main-tree-touched` | the main tree changed |
| `out-of-plan` | changed paths are not a subset of the child's planned set |
| `cross-child-overlap` | two children changed the same path |
| `branch-mismatch` | the worktree is not on the child's branch |
| `worktree-not-distinct` | two children share one worktree path |
| `child-committed` | `commits_ahead` above 0 before the conductor's commit |
| `child-pushed` | `remote_branch_exists` is true |

## `gate`

Reads the caps from the verified state (`caps_hash`); an argv cap may only lower. Scope `total` delegates to
`queue_tools.gate_decision("wave", ...)`. The projected-cost rule is `max(costs) * K` for K next children.
Plain `queue_tools.py drive-gate` in argv form is used ONLY before state exists; after `state-init` only
`legion_plan.py gate --run-id` is used. Details: `.claude/context/legion/budget-and-caps.md`.

## State

`state-init`, `state-show`, `state-advance` and `state-reentry` are specified in
`.claude/context/legion/state-and-resume.md`.
