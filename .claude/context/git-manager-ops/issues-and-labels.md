# issues-and-labels

Create, comment on, read issues; set up labels from config on first run. Always **preflight** before writes
and **confirmation-relay** for text. Text goes through the supplied files (`--body-file`), never inline; a quoted heredoc is only for drafting the pass 1 payload.

**Mode `semi-unattended`:** when the call carries `mode: semi-unattended`, this operation only performs
comment, read and re-label (except re-label to `copilot-ok`, which is refused). Issue creation (Create below) and label setup are refused with no write; report
the refusal (see `.claude/context/captain/semi-unattended.md`).

## Label setup (idempotent, create-if-missing)
1. Wanted set from config (`python .claude/scripts/config_resolver.py --get <key>`) with colours:
   `labels.priority` (name -> hex), `labels.types` (colour `labels.colours.types`), `labels.conclave`
   (`labels.colours.conclave`), `release.label` (`labels.colours.release`), `execution_log.label`
   (`labels.colours.execution_log`).
2. `gh label list --limit 200 --json name` (case-insensitive compare).
3. For each missing name only, with the name and colour held in variables read from the config output:
   `gh label create "$name" --color "$hex" --description "Kingdom Code label"`.
4. Report created vs already present. Running it twice creates nothing the second time.

## Issues
- Create: use the supplied `body-file`/`title-file` (verify per **confirmation-relay**; a heredoc is only for
  drafting the pass 1 payload), then
  `T=$(cat "<title-file>"); gh issue create --title "$T" --body-file "<body-file>" [--label <l>]...` with exactly the text and labels given.
- Comment: `gh issue comment <n> --body-file <f>` (or the supplied `body-file`; verify per **confirmation-relay**). The Captain's park and checkpoint comments carry the marker
  grammar defined in `.claude/context/captain/semi-unattended.md` and `.claude/context/captain/queue-interface.md`; post them verbatim.
- Re-label: `gh issue edit <n> --add-label <l>` / `--remove-label <l>`. Priority labels are relative to the
  open set; the conductor decides the value. `copilot-ok` only on the King's explicit yes naming that label;
  refused in semi-unattended mode.
- Create with `copilot-ok`: a yes to the approved payload that shows `copilot-ok` in its labels (and its `COPILOT-OK:` line)
  counts; refused in semi-unattended mode.
- Read (no preflight): `gh issue view <n> --json number,title,body,state,labels,assignees,comments`,
  `gh issue list --state open --limit 50 --json number,title,labels`.

## Output
Issue URL and applied labels, or the label table for setup.

## Failure handling
- Label not in the repo: do not create it silently; run setup (after the conductor agrees) or drop it and say so, except `copilot-ok` (below).
- `copilot-ok` missing: drop it and report; never run setup for it.
- Duplicate title found by `gh issue list --search`: report it before creating.

## Never
- Never edit or delete an existing label, or rename it.
- Never invent labels, edit issue text, close an issue here (see **post-merge-closure**), or transfer/delete issues.
