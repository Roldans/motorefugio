# release-cut

One integration -> default-branch PR carrying the release label. A human merges it.

## Steps
1. **resolve**: `repo.integration_branch` must be set (else STOP and ask) and differ from the default branch.
2. `git fetch origin`; `git log --oneline origin/<default>..origin/<integration>` must be non-empty (else
   report "nothing to release").
3. `gh pr list --base <default> --head <integration> --state open --json number,url`: if one exists, report
   it and STOP (never open a second release PR).
4. Label: `python .claude/scripts/config_resolver.py --get release.label`; ensure it exists (**issue**).
5. **preflight** + **confirmation-relay**. Title and body come from the conductor (suggested title:
   `release: <version> <name>`); post from the supplied `body-file`/`title-file` (verify per **confirmation-relay**;
   a quoted heredoc is only for drafting the pass 1 payload):
   `T=$(cat "<title-file>"); gh pr create --base <default> --head <integration> --title "$T" --body-file "<body-file>" --label <release.label>`
6. Report the URL and remind the conductor that a human merges.

## Tag (separate invocation, only after merge and only when told)
1. `gh pr view <p> --json state,mergeCommit` must show `MERGED`; tag name from the user, checked with
   `git check-ref-format "refs/tags/<tag>"`; the tag must not already exist (`git tag -l <tag>`, and
   `git ls-remote --tags origin <tag>` empty).
2. The conductor hands the tag message; **confirmation-relay** shows the exact tag, the target commit and
   the message, and a clear yes is required before the push. Write the message to a temp file.
3. `git fetch origin`, `git tag -a <tag> <mergeCommit> -F <message-file>`, **preflight**,
   `git push origin <tag>`.

## Output
Release PR URL and commit list; later, tag name and sha.

## Failure handling
Not merged yet: report state, do not tag. Tag exists: report it; never move or delete it.

## Never
- Never merge, enable auto-merge, or open partial/incremental release PRs.
- Never tag before merge, tag unprompted, push a tag without the relayed yes, or force-push a tag.
