# Verify checks

Rules for running checks during verification (`dev-flow` section 7). Read before running them.

1. Run one check per inspect Bash call. The command is bare: no pipe, no `;` or `&&` chaining, no redirect to
   `tail` or `head`. Set an explicit Bash timeout of 600000 ms (`test_validate.py` took 325 s on Windows once and
   can take several minutes). Take the exit code from the Bash result.
2. Default: run ALL of the repo's checks (the list in the repo's own `CLAUDE.md` or `CONTRIBUTING.md`). Run a
   subset only when the King opts in for this run or the target repo's `CLAUDE.md` says so. Name every suite skipped.
3. A check that did not finish (timed out, backgrounded, no output collected) is `not finished`, never a pass.
   Relay it to the King.
4. Baseline (`dev-flow` section 8, taken before implementing) and the post-implementation run use the same set.
   If a subset is opted in, fix it at baseline time (from the plan's file list through the table below), write it
   down and re-run exactly that set. A suite added later is run and reported as "added after baseline", with no
   N -> M claim. Claim N -> M only for suites run at both points.

## Subset mapping (this framework repo's own files only)

| Changed path | Suites to run |
|---|---|
| `env_guard.py` | `test_env_guard.py` |
| an edited `test_<x>.py` | itself plus `validate.py` |

Only `env_guard.py` and an edited test file have a provably small set: every other script is named, directly or
through a script that imports it, by most suites, and the instruction files are read by contract tests in several
suites. The row for `env_guard.py` is checked against the source by `test_verify_checks_contract`.

Anything not in the table runs ALL checks: for example `config_resolver.py` (no test of its own), any other script or
shared helper, any instruction file (agents, commands, skills, context, `CLAUDE.md`), `CONTRIBUTING.md`,
`kingdom.config.json`, `.github/`, `docs/`, `.claude/settings.json`, and any mixed or unknown change.
