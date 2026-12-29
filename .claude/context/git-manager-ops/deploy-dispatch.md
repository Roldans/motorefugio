# deploy-dispatch

Trigger a deployment workflow with `workflow_dispatch`, only on explicit confirmation.

## Inputs
Git ref and optionally an environment. Config: `deploy.workflow` and `deploy.default_environment`
(`python .claude/scripts/config_resolver.py --get <key>`).

## Steps
1. `deploy.workflow` empty: STOP and ask which workflow. `gh workflow list` must contain it.
2. Environment = the one the conductor named, else `deploy.default_environment` (default `staging`).
   It must match `[A-Za-z0-9._-]+`; the ref must exist (`git ls-remote origin <ref>` non-empty).
3. Verify the workflow declares a `workflow_dispatch` trigger and an `environment` input by reading its
   file under `.github/workflows/`; if not, STOP and report what it accepts.
4. **preflight**, then show the exact command and require a clear yes that names the environment and
   the ref (**confirmation-relay**). Warn in the same message: a `--ref` branch runs its own copy of the
   workflow file, with that environment's secrets, so the branch content is what executes.
5. `gh workflow run <workflow> --ref <ref> -f environment=<env>`.
6. `gh run list --workflow <workflow> --limit 1 --json databaseId,url,status,headBranch` and report it.

## Output
Workflow, ref, environment, run URL and status.

## Failure handling
Dispatch error: report verbatim; do not retry or try another environment.

## Never
- Never choose the environment or ref yourself beyond the configured default, or infer production from a
  branch name.
- Never dispatch without a yes that names the environment and ref; never reuse an earlier yes.
- Never cancel or re-run runs, and never pass secrets in `-f` inputs.
