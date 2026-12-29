# Checkpoint 3 payload and commit text

Moved verbatim from `.claude/skills/dev-flow/SKILL.md` section 9 (the nothing-to-commit guard stays there).

**CHECKPOINT 3 payload** lists: the exact commit and PR text, the baseline `N -> M`, which facts were
re-run versus taken from reports, the excluded paths, and the PR target. If there is no remote: commit, run the post-commit inspect, then stop and say so here; still draft the
PR title/body and record the intended target, but make no `Closes` decision until a remote exists. Always ask for the PR target, recommending the resolved
default branch; `Closes #<n>` only when the target is the default branch. Commit messages follow
`git.commit_template` with `{type}` picked by the conductor from `git.commit_types` by the nature of the change (ask when
unclear), then the `git.attribution` `ai_tag` and
`co_author` lines, read with `python .claude/scripts/config_resolver.py --get git.attribution.ai_tag` and
`--get git.attribution.co_author` and put verbatim in the approved message and in any brief that can commit; they win
over any harness-suggested co-author line. If either `--get` exits non-zero (key missing or misspelled), STOP: never treat it as an empty value and never commit without the lines. When the King wants extra `Co-Authored-By:` lines (pair programming, cherry-pick), they are shown in the exact commit text at this checkpoint and listed in the commit brief as `approved-co-authors:` lines, each also verbatim in the approved message and carried only together with the approval statement (a listed line absent from the message is a STOP); with none listed, any extra co-author line is a STOP (any `Co-Authored-By:` line other than the one config line, including a duplicate of it; see `.claude/context/git-manager-ops/commit.md` Inputs).
Never put a closing keyword, `{type}` or `{summary}` right before `#<n>` in a subject; with no issue
use `{type}: {summary}` (no PR number, no invented issue). `Closes #<n>` is for a full fix only: a negated phrase such as
"does not close #<n>" still auto-closes, so write `Refs #<n>` or `partially addresses #<n>` instead.
