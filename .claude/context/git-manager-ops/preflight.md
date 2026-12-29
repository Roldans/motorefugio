# preflight

Run before the first `gh` WRITE of a run (issue/PR create or edit, comment, label, assign, workflow
dispatch, GraphQL mutation, review request, tag push). Reads are exempt. The account check is once per run
unless the active account changes; a `mode: auth-check` run does not count.
`/pr-feedback`, `/review`, `/plan`, `/task` and `/legion` also run it first (Step 0, see
`.claude/context/dev-flow/auth-preflight.md`), because their reads need credentials, with the brief marker
`mode: auth-check`; in that mode it is an auth check only: report the account, ask no confirmation, and
STOP only on `auth-failed` or the account `mismatch` (`git-identity-differs` and `git-identity-unset` are
reported there, never a STOP). The `mode: auth-check` run does NOT count as the run's write
preflight: the first write of the run (push, reply, comment) still runs a full preflight, including the
unpinned-account confirmation.

## Steps
1. `python .claude/scripts/config_resolver.py --get github.account` (exit 1 or empty = not pinned).
2. `gh auth status` and read the account marked "Active account: true" for github.com. If it fails or you are not logged in: report `auth-failed` and STOP.
3. Compare, case-insensitive:
   - match: report `preflight ok: <account>`.
   - `github.account` empty: report `no account pinned (active: <account>)` and ask the conductor to
     confirm that account is the intended one. Do no write until the conductor says yes. Suggest the
     King run `/onboard` to pin it. (In `mode: auth-check`: report only, no confirmation.)
   - mismatch: STOP. Report `expected <config>, active <active>`. The user switches in their own terminal.
   On `auth-failed` or the account `mismatch` the run STOPs and step 4 does not run.
4. Git identity. Runs after step 3 passes, also when the unpinned confirmation is pending (it reports and
   does not replace that confirmation).
   - Read `git.identity.name` and `git.identity.email` (`config_resolver.py --get git.identity.name` and
     `--get git.identity.email`). Skip an empty expected part; skip the whole step when both are empty
     (not configured: no check, no token).
   - Read the effective values with `git config user.name` and `git config user.email` in the repo, or
     in the `worktree: <path>` named on the call (`git -C <path> config user.name`, `git -C <path> config
     user.email`); the Gatekeeper uses the command's cwd. Only `git config` is read.
   - Compare each expected part with its effective value, trimmed and case-insensitive, like the
     Gatekeeper's `eq()`.
   - A differing value: report `git-identity-differs: expected <config>, effective <git>`.
   - An empty effective value for an expected part: report `git-identity-unset` (the Gatekeeper's
     `eq("", expected)` blocks the commit too).
   - A "commit run" is a call whose brief names operation `commit` and is not `mode: auth-check`; the
     **commit** op runs this step 4 itself. On a commit run both tokens are a STOP. On every other write
     (push, and gh-only: issue, comment, reply, dev-log, release-cut, bot-review, conclave plan issue and
     the like) or in `mode: auth-check`, both are reported only: no STOP, no confirmation.
   - Guidance for both: the King runs `git config user.name '<name>'` and `git config user.email '<email>'`
     in their own terminal, in the repo or worktree concerned. Preflight never sets it.
   - Once per run covers the account only. Step 4 is repeated for each distinct `worktree: <path>` a
     commit call names (Legion). The Gatekeeper stays authoritative on every commit.

## Output
One line: `<account status>`, optionally followed by `; <identity status>`, plus the accounts seen.
- Account status is exactly one of `ok | unpinned-confirm-needed | mismatch | auth-failed`.
- Identity status is absent (identity fine or not configured) or one of `git-identity-differs |
  git-identity-unset`. It never replaces the account token; it may accompany `ok` or
  `unpinned-confirm-needed`, never `mismatch` or `auth-failed`.
- STOP on `auth-failed`, `mismatch`, and an identity token on a commit run; on a commit
  identity STOP the line ends with `STOP`.
- In `mode: auth-check`, `unpinned-confirm-needed` is informational only, and so are `git-identity-differs`
  and `git-identity-unset`.

## Failure handling
- `gh auth status` fails or not logged in: report `auth-failed` with the output verbatim and STOP.
- Several accounts listed: only the active one counts; name the others.

## Never
- Never run `gh auth switch`, `gh auth login`, `gh auth logout`, `gh auth refresh` or `gh auth token`; the
  Gatekeeper blocks gh auth switch/login/logout/refresh/token.
- Never read or print a token (`--show-token`).
- Never write after the account `mismatch`, or after a STOP `git-identity-differs` or `git-identity-unset`
  on a commit run, even if the text was already approved.
- Never set the git identity (`git config user.*`); only report it and tell the King how to set it.
