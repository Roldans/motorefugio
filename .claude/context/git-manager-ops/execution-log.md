# execution-log

One anchor issue per run recording what the swarm did. Entries are comments on that issue. A record-only
system comment (CLAUDE.md): the conductor composes every text and hands it over verbatim.

## Approval
Each text (anchor body, entry, final note) goes through **confirmation-relay**, or the conductor shows a
batch of exact texts once and the user's yes covers exactly those texts. Any other text needs a new relay.
**preflight** before the first write of the run.

## Anchor
1. Label: `python .claude/scripts/config_resolver.py --get execution_log.label` (default `execution-log`);
   ensure it exists (**issue**).
2. Run id from the conductor (date or session id); it must match `[A-Za-z0-9._-]+`, else STOP. Find an
   existing anchor:
   `gh issue list --label <label> --state all --search "execution-log: <run-id> in:title" --json number,title,state`.
   Found: reuse it and report it. Never create a second anchor for the same run id.
3. Otherwise **preflight** + approved text, use the supplied `title-file`/`body-file` (title `execution-log: <run-id>`; a quoted heredoc is only for drafting the pass 1 payload), verify per **confirmation-relay**, then `T=$(cat "<title-file>"); gh issue create --title "$T" --label <label> --body-file "<body-file>"`
   (body: scope of the run, repo, branch, issue numbers; no priority label).

## Entries
`gh issue comment <n> --body-file <f>` (or the supplied `body-file`; verify per **confirmation-relay**): what ran, by which operation, result, link (up to 4 lines, exact
text from the conductor).

## Close
Only when told, with an approved final note: `gh issue comment <n> --body-file <f>` (or the supplied `body-file`; verify per **confirmation-relay**), then
`gh issue close <n>` (no `--comment`).

## Output
Anchor issue number and URL; entry comment URLs.

## Failure handling
Label missing or issue creation fails: report; do not post the log elsewhere.

## Never
- Never put secrets, tokens, customer data or raw logs in an entry.
- Never edit or delete earlier entries, or log actions that did not happen.
- Never mix several runs into one anchor; never compose entry text yourself.
