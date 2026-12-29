# Retrospective comment format

The exact shape of the comment the `retrospective` skill composes. `retro_tools.py lint` enforces it and
`retro_tools.py pending` parses it, so the marker, headings, item grammar and kinds below are a contract:
change them in both places or not at all.

## Template

The marker is the FIRST line of the body. Nothing precedes it.

```
<!-- kingdom-retro v1 run=<k> issue=<n> status=open|clean at=<ISO-8601 UTC> -->
## Retrospective: #<n> <title>
### Executive Summary
### What went well
### What was painful
### What was surprising
### Session notes
### Conclave roll-up
### Follow-up actions
### Pending
<!-- kingdom-retro:pending -->
- [ ] HARD p1 pr-merged:42 | PR #42 is open
- [ ] SOFT f1 follow-up | <draft issue title>
- [x] SOFT f2 follow-up | filed as #57
<!-- /kingdom-retro:pending -->
---
<git.attribution ai_tag> authored with Claude; reviewed by the King before posting
```

- `### Conclave roll-up` appears ONLY in Conclave mode, between Session notes and Follow-up actions.
  Outside Conclave mode it must be absent.
- `run` counts retros on this issue (first = 1). `at` is the UTC time the comment is composed.
- `status=clean` if and only if no HARD item is unchecked; otherwise `status=open`.
- The footer is the `git.attribution.ai_tag` config value followed by the fixed sentence. It must be the last
  line; `retro_tools.py lint --footer-tag "<git.attribution.ai_tag>"` enforces it.

## Sections

| Heading | Content |
|---|---|
| Executive Summary | At most 4 non-empty lines: outcome, state, what remains |
| What went well | Up to 5 bullets |
| What was painful | Up to 5 bullets |
| What was surprising | Up to 5 bullets |
| Session notes | Up to 5 bullets distilled from the sweep |
| Conclave roll-up | Conclave mode only: child table and merge order (see conclave-rollup.md) |
| Follow-up actions | Up to 5 bullets: what should happen next and who decides |
| Pending | The machine-readable block below |

Every bullet that states a fact STARTS with an evidence tag (see sweep-sources.md): `[git]`, `[issue]`,
`[pr#<n>]`, `[run]`, `[session]`. An absence is written "not observed via <source>". If the transcript sweep
was declined at R1, Session notes holds `- [session] not swept (declined at R1)`.

## Pending block

Lines between the two markers, one item per line, grammar:

```
^- \[( |x)\] (HARD|SOFT) ([a-z]\d+) (<kind>) \| (.+)$
```

- `[ ]` open, `[x]` resolved. Ids are unique within the comment and stable across runs.
- HARD ids are `p<n>`. SOFT ids are `f<n>` (follow-up), `l<n>` (lesson), `c<n>` (cleanup).
- HARD = blocks closure and has a deterministic re-check. SOFT never blocks.
- An already-satisfied HARD item appears as `[x]` on any run. A resolved item whose re-check now fails on a
  re-run is UNCHECKED again.
- `c<n>` items are SOFT, proposed at R3 time only; a re-run re-detects leftovers and ticks those that are gone.

### Kinds

HARD-capable (SOFT items may not use them):

| Kind | Re-check |
|---|---|
| `pr-merged:<pr>` | PR state is MERGED |
| `threads-resolved:<pr>` | No unresolved review threads on the PR |
| `checks-green:<pr>` | Newest run per workflow on the PR branch is success (see sweep-sources.md) |
| `criteria-done` | Every acceptance-criteria checkbox in the issue body is ticked (Conclave child task-list lines excluded) |
| `child-merged:<issue>` | The child issue is CLOSED and its PR(s) are MERGED (Conclave mode) |
| `manual` | Not machine-checkable; the King confirms it |

SOFT-only (HARD items never use these):

| Kind | Meaning |
|---|---|
| `follow-up` | A draft issue title, or the number once filed |
| `lesson` | A proposed note, written nowhere until the King says yes |
| `cleanup` | A branch or worktree proposal |

## Limits and privacy

- Body at most 20000 characters; no pasted log blocks.
- Transcript material is paraphrased; quote at most 15 words at a time.
- No tokens, credentials, email addresses or home-directory paths. Lint rejects secret-shaped strings.
- A posted retro comment is never edited; a re-run posts a new comment.
