# CLAUDE.md

Kingdom Code is a repo-agnostic orchestration framework for Claude Code, built for **one engineer** working
with **GitHub only** (repos, Issues, PRs, Actions). Copy `.claude/`, `kingdom.config.json` and this file
into any repository. Everything personal or organization-specific lives in configuration, never in prose.

Repo-specific build/test/style rules live in that repo's own `CLAUDE.md`; read it first and let it override
anything here.

## The realm

You are the **King**: you decide, approve every checkpoint and make every merge. Nobody else can.

| Rank | Role | Name | Status |
|---|---|---|---|
| Council | Deliberation that agrees on a plan | **Conclave** (`/conclave`, alias `/deliberate`) | built (P4) |
| Marshal | Parallel fan-out, one worktree + session per issue | **Legion** (`/legion`) | built (P6) |
| Captain | Drives the issue queue serially to PRs | **Fierceful Captain** (`/captain`, alias `/queue`) | built (P5) |
| Lieutenant | Leads the squad for one issue | **Dev Lieutenant** (`dev-guru`, skill `dev-flow`) | built (P1) |
| Soldiers | Plan, build, test, document | `planner`, `implementer`, `codebase-sme`, `backend-engineer`, `frontend-engineer`, `test-engineer`, `manual-test-engineer`, `docs-engineer`, `investigator` | built (P1; `investigator` P3) |
| Inquisitor | Judges work before it reaches the King | `reviewer` | built |
| Quartermaster | Branches, commits, PRs, issues, reviews, releases (an index; each operation is a file in `.claude/context/git-manager-ops/`) | `git-manager` | built |
| Herald | Drafts the issue and comment text the King approves | `issue-writer`, `comment-writer` | built |
| Chronicler | Writes down what happened and what was learned | `/retrospective` (skill `retrospective`) | built (P3) |
| Gatekeeper | Blocks dangerous git/gh and `iex` before it runs | `.claude/scripts/git_guard.py` | built (P0) |

The Gatekeeper blocks `git stash` except the listing forms `git stash list` and `git stash show` (stashing hides
work; the listing forms still accept `--output=<file>`, as `git log` and `git diff` do). It does not block a plain
`git commit` or `git push`: that is a prose rule (confirm before external writes). It checks the commit identity
only when `git.identity` is set; setting it enables the check.
The destructive-command rules match command text, not the target repo, so they also block scratch repos outside the
project (e.g. under /tmp). The allowed forms below do not undo working-tree edits. To reset a scratch repo, build a
fresh one per case instead of discarding changes in one; otherwise the King runs the blocked command in their own
terminal. Allowed: `git restore --staged` (not with `--worktree`/`-W`), `git reset --soft` or `--mixed`, `git switch`;
inspection only: `git clean -n`, `git stash list`. `git switch -f` and `git switch --discard-changes` are NOT blocked
today (known gap: no switch rule); do not use them to discard work. There is no bypass switch.
Separately, `.claude/scripts/readonly_guard.py` is an allowlist filter for the Bash tool, wired by an agent-scoped
`hooks:` entry in the frontmatter of the read-only agents `reviewer` and `investigator` (not in `settings.json`). It is defence
in depth, not a sandbox: the checks it allows may write, and the agent-scoped hook was observed working once (2026-12-28); plugin support is UNVERIFIED. The hook has a 10 s `timeout` and the harness does not block on a timeout (fail open); `cat`, `grep`, `rg`, `head` and `tail` still read `.env` files through Bash.
A second hook, `.claude/scripts/env_guard.py` (`Read` and `Grep`), blocks every `.env` and `.env.*` file in any
directory except the templates `.env.example`, `.env.sample`, `.env.template` and `.env.dist`; deny rules alone
cannot carve out that exception. It checks Read paths, Grep `path` and Grep `glob` (a glob string is split on every separator
character and on commas outside braces, broader than the Grep tool's described split, which is unverified; a negated chunk `!...` only excludes
files and is not blocked only when the glob has no `[`/`]`, no separator other than space, tab or comma, and the chunk has no backslash); a Grep over a directory with no
glob relies on ripgrep skipping hidden files, and Bash is not covered. A leading-wildcard glob is checked against a
list of common names, so an unusual suffix (e.g. `*.foo` matching `.env.foo`) is a documented residual risk.

Technical agents keep technical names. When present, the full feature list is `docs/FEATURES.md` and the build order is
`docs/PLAN.md`. Names in `kingdom.config.json` â†’ `planned` are not built yet (currently empty); the validator
enforces that nothing implemented is still listed there.

## Workflow today

`issue â†’ plan â†’ [checkpoint] â†’ implement â†’ review â†’ [checkpoint] â†’ PR`

The main-thread session is the **conductor**. It holds every `[CHECKPOINT]` (subagents cannot ask the user)
and delegates the work, adopting `dev-guru` as its role. Built so far: agents `dev-guru`, `planner`,
`codebase-sme`, `implementer`, `backend-engineer`, `frontend-engineer`, `test-engineer`,
`manual-test-engineer`, `docs-engineer`, `reviewer`, `git-manager`, `issue-writer`, `comment-writer`, `investigator`, `scribe`, `budget-advisor`, `readiness-advisor`; skills `dev-flow` (the
operating contract), `retrospective`, `conclave`, `captain`, `legion`, `economy`, `onboard`, `packs`, `repo-recon`,
`multi-repo-migration`, `daily-digest`, `tts` and `agents-shepherd`; commands `/issue`, `/plan`, `/task`, `/review`, `/pr-feedback`,
`/investigate`, `/retrospective`, `/conclave` (alias `/deliberate`), `/captain` (alias `/queue`), `/legion`,
`/economy-report`, `/auto-cleanup`, `/onboard`, `/recon`, `/migrate` and `/standup`.

## Optional packs

Five optional packs (P8), all OFF by default and switched on only by the King, by hand, with a `packs.*` key set to
`true` in `kingdom.config.local.json`. A pack that is off refuses (command), exits 7 (helper), stays silent (hook) or
is skipped (flow). The `packs` skill (`.claude/skills/packs/SKILL.md`) holds the registry, the gate and the refusal
text; this table lists the same keys and commands. A dash means none.

| key | skill | command | helper |
|---|---|---|---|
| `repo_recon` | `repo-recon` | `recon` | - |
| `multi_repo_migration` | `multi-repo-migration` | `migrate` | `migration_tools.py` |
| `daily_digest` | `daily-digest` | `standup` | `digest_tools.py` |
| `tts` | `tts` | - | `tts_tools.py` |
| `agents_shepherd` | `agents-shepherd` | - | `shepherd_tools.py` |

No pack adds an agent, a git-manager operation or a state file, and none loops or runs in the background. Pack
commands are read-only and refuse in a run that carries `mode: semi-unattended`.

## Rules (non-negotiable)

- **Never auto-merge or auto-deploy.** A human merges. `gh pr merge` is blocked by the Gatekeeper.
- **All writes happen as the configured identity.** `git.identity` in the config names the author; the
  Gatekeeper blocks commits whose effective identity differs. Before any `gh` write, confirm the active
  `gh` account is the intended one (`gh auth status`).
- **No secrets or personal/production data in context.** Skip `.env`, keys, credentials; use placeholders.
- **Verify AI output** â€” names, versions, package names, numbers â€” before relying on it.
- **Checkpoints are plain chat in the main thread**, never delegated to a subagent.
- **No unattended or overnight loops** without explicit per-run consent.
- **No force-push** except `--force-with-lease` on a feature branch right after a clean rebase.
- **Confirm before external writes** (issues, comments, PRs, pushes): show the exact text, get a clear yes.
- **Instruction files are code.** Everything under `.claude/`, this file and the config can break the
  workflow through weak references. Change them deliberately and run the validator.
- Don't silently skip scope that matters: close the gap or ask.

## Configuration

`kingdom.config.json` (tracked defaults) is merged with `kingdom.config.local.json` (gitignored overrides).
Read values with `python .claude/scripts/config_resolver.py --get <dotted.key>`. Never hardcode these in
agents or commands:

| Key | Purpose |
|---|---|
| `repo.slug`, `repo.base_branch`, `repo.integration_branch` | Empty = auto-detect with `gh`/`git` |
| `git.identity.{name,email}` | Required author identity; empty = no check |
| `git.protected_branches` | Branches the Gatekeeper protects from forced push/deletion |
| `git.worktree_root` | Where per-issue worktrees go; empty = `<repo>-worktrees` beside the repo |
| `github.account` | `gh` account that must be active before any write (preflight); empty = ask the conductor |
| `release.label`, `deploy.*`, `execution_log.label` | Release-candidate label; deploy workflow and default environment (`staging`); execution-log label |
| `git.branch_template`, `git.commit_template`, `git.commit_types`, `git.attribution` | Naming, allowed commit types, AI attribution; `git.attribution` wins over any harness-level attribution suggestion |
| `labels.*` | Priority `P0`â€“`P3`, type labels, the `conclave` label, and `labels.colours` (hex for the types, conclave, release and execution-log labels) |
| `models`, `agent_tiers` | Tier â†’ model alias, and each agent's tier |
| `retro.transcripts_root` | Where the retrospective's optional transcript sweep looks for session files; empty = the harness default under `~/.claude/projects` |
| `legion.mechanism`, `legion.wave_size`, `legion.max_issues`, `legion.child_cap_usd`, `legion.wave_cap_usd` | Legion fan-out: mechanism (`agent`; `headless` is refused), wave size, issue cap, per-child and per-wave USD caps (null or above 0); every flag can only lower them |
| `budget.*`, `limits.*` | Spend ceiling, skill size limit |
| `conclave.*`, `budget.rates_usd_per_mtok` | Conclave scope and round caps; price table for spend measurement; overrides the shipped pricing.json (ships empty) |
| `economy.default_days`, `economy.pricing_stale_days` | Default economy-report window in days (1-90); age in days after which the pricing file is stale (1-730) |
| `hygiene.window_tokens`, `hygiene.propose_pct`, `hygiene.urgent_pct` | Context-window size assumed by `/auto-cleanup` (UNVERIFIED); the propose and urgent thresholds in percent (propose < urgent <= 100) |
| `queue.*`, `captain.*` | Queue skip labels, enumeration limit and claim time-to-live; Captain issue cap, wait cadence and bound, approver logins and notify handle |
| `packs.repo_recon`, `packs.multi_repo_migration`, `packs.daily_digest`, `packs.tts`, `packs.agents_shepherd` | Optional-pack switches; each is a JSON boolean, `false` by default; only the exact value `true` enables a pack (the old list form is rejected) |
| `migration.max_steps` | Most steps a migration plan issue may hold (1-30) |
| `digest.default_hours`, `digest.stale_days` | Default `/standup` window in hours (1-168); age in days at which an open item counts as stale (1-365); the fetch limit reuses `queue.max_enumerate` |
| `shepherd.max_cycles` | Most steer cycles the agents shepherd runs for one agent return (1-3) |
| `tts.engine`, `tts.max_chars` | Speech engine (`auto`, `say`, `espeak-ng` or `sapi`); most characters spoken (100-1500) |
| `language` | Output language |

## Model registry

Source of truth: `models` and `agent_tiers` in the config. Agents declare a model alias in their frontmatter;
the validator fails if it differs from the model its tier maps to. Deliberative or verdict-bearing roles use
the `orchestrator` tier; mechanical roles use `standard` or `lightweight`. By decision, `reviewer` is on the
`standard` tier (not orchestrator), despite being verdict-bearing; revisit it if review quality disappoints. Likewise `investigator` is on the `orchestrator` tier by decision:
its verdict (root cause and confidence) is judgment the King relies on. The Conclave's `scribe`, `budget-advisor` and
`readiness-advisor` are on the `orchestrator` tier by decision too: their verdicts are what the King relies on.

## Conventions

- Default branch: from `repo.base_branch`, else detect it (`gh repo view --json defaultBranchRef`).
- Branch: `git.branch_template`; commit: `git.commit_template`, ending with the AI tag and co-author line.
  The subject never puts a closing keyword (close/closes/closed/fix/fixes/fixed/resolve/resolves/resolved) or
  `{type}` or `{summary}` right before `#N`; the default is `{type}: {summary} (refs #{issue})`. With no issue,
  use `{type}: {summary}`; never substitute a PR number or invent an issue number.
- PR body: Summary, Test plan, and `Closes #<issue>` **only for a full fix and only if the PR targets the default
  branch** (GitHub does not auto-close from other branches; close the issue manually after merge). A negated
  phrase such as "does not close #N" still auto-closes: for a partial fix write `Refs #N` or `partially addresses #N`.
- Priority labels `P0`â€“`P3` are relative to the current set of open issues.

## External comment contract

Every comment posted to GitHub (issue, PR, review thread) has exactly **one purpose**:

- **Actionable** - names one specific owner (`@handle`) and the specific ask.
- **Informative** - names the audience it informs.

Audience and content are approved together, as one unit. Recipients are tagged natively (`@handle`
in the body; requested reviewers on a PR). A purposeless, unaddressed or untagged comment is not posted.
Comments are terse by default (3-4 lines unless more is asked; a single-body review summary is one line per finding). `comment-writer` authors the payload,
the conductor relays the exact text for a clear yes, then `git-manager` posts it.

### Record-only system comments (carve-out)

`dev-log`, `execution-log`, `attachments-index`, `post-merge-closure`, `assign-grab`, the
`relationships` "Blocked by" fallback, the `/pr-feedback` summary answering a bot reviewer ("bot-review summary") and the retrospective comment (posted via `git-manager` **issue**)
record state on an issue or PR. Their audience is that thread, so no
`@handle` is required; they are still approved through confirmation-relay (exact text, clear yes). The
**conductor** (or `comment-writer`) composes the text and hands it to `git-manager` verbatim;
`git-manager` never composes text. Anything addressed to a person is an ordinary comment under the
contract above.

## Agent report trailer

Every subagent ends its reply with:

```
## Agent report
agent: <name> | status: done|blocked|needs-input | summary: <one line>
```

The conductor re-spawns or asks the user on `blocked` / `needs-input`; it never invents a result.

Agents also open their reply with a first-line announcement, best-effort only; the trailer is primary and a
missing first line never triggers a re-spawn:

```
[[AGENT:<name> | MODEL:<model> | SCOPE:<one line>]]
```

Add no effort field unless the effort level is actually observable.

## Integrity checks

```bash
python .claude/scripts/validate.py          # config, frontmatter, references, hooks, op index table, op names, Agent grants, read-only agents (no write tools, contract section, readonly_guard hook entry), cited config keys (5k), agent report trailer (5l), depth-gate values (5m)
python .claude/scripts/test_git_guard.py    # Gatekeeper self-test
python .claude/scripts/test_env_guard.py    # Env guard self-test
python .claude/scripts/test_commit_exact.py  # exact approved-path commit tests
python .claude/scripts/test_validate.py     # validator negative tests
python .claude/scripts/test_reference_rot.py  # injected reference rot must fail the validator
python .claude/scripts/test_plugin.py       # plugin manifest and generator tests
python .claude/scripts/test_retro_tools.py  # retrospective helper and contract tests
python .claude/scripts/test_conclave_tools.py  # Conclave helper and contract tests
python .claude/scripts/test_queue_tools.py  # Captain queue helper and contract tests
python .claude/scripts/test_legion_plan.py  # Legion plan helper and contract tests
python .claude/scripts/test_economy_tools.py  # Economy report helper and contract tests
python .claude/scripts/test_onboard_tools.py  # Onboarding helper and contract tests
python .claude/scripts/test_pack_tools.py  # Optional-pack helpers, gate and contract tests
python .claude/scripts/test_readonly_guard.py  # Read-only guard self-test
```

CI runs these fifteen checks on every PR with read-only repo permissions. Check 5k fails when a skill, agent,
command or context file cites a config key (via `config_resolver.py --get`) that the tracked config does not hold.
Both workflow actions are pinned to commit SHAs
(checkout v4, setup-python v5); to bump one, re-resolve its tag with `gh api` and update the SHA and the comment.
A separate workflow, `.github/workflows/security.yml`, runs two CI-only jobs (Bandit: High fails, the rest warns;
gitleaks CLI secret scan of the working tree). They are not part of the local list above: agents do not install
them and read their result only when a job fails. The workflow reuses the same action SHAs and pins the tool versions itself.
The plugin manifest (`.claude-plugin/plugin.json`) and its maintainer generator are experimental and unverified;
copy-in is the supported install. See `CONTRIBUTING.md` for how to change instruction files safely.

## Project: MotoRefugio

These rules are specific to this repository and take precedence over the generic ones above where they conflict.

- **Language:** everything in the repository (code, comments, docs, issues, PRs, commits) is in English.
- **Source of truth:** the project constitution in `.specify/memory/constitution.md` and the Spec Kit feature docs in `specs/001-host-network-v1/` (spec, plan, data model, contracts, tasks). Every change must respect the constitution; reviews check PRs against its principles and cite the principle number on a violation.
- **Issues:** each GitHub issue lists the Spec Kit task IDs it covers (Txxx). Implement exactly those tasks and their acceptance criteria; mark them done in `tasks.md` in the same PR.
- **Stack:** C# on .NET 10 (ASP.NET Core Razor Pages, EF Core, PostgreSQL 18), xUnit tests. Keep third-party packages to the two approved ones (Npgsql, MailKit) unless the plan is amended.
- **Local environment:** Windows laptop, no Docker. PostgreSQL 18 lives in `C:\pgsql18` with data in `C:\pgdata18`; start it with `pg_ctl -D C:\pgdata18 -l C:\pgdata18\log.txt start` and stop it when done. Credentials come from the user's `pgpass.conf` and .NET user secrets; never write a password, key or connection string with a password into the repository or into a log.
- **Build and test:** `dotnet build`, `dotnet test` (integration tests need the local PostgreSQL running). The CI also runs on Linux with a `postgres:18` service.
- **Data:** only synthetic data, never real people's data. Emails in development are written as `.eml` files under `.mail/` (gitignored).
- **Spec Kit skills** live in `.claude/skills/speckit-*`; they are for planning and are not run during `/task`.