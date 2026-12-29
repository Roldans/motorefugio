# Review rounds

Rules for repeated review of one change (`dev-flow` section 10). Read when a review has findings.

1. A round is one review by a fresh `reviewer`; never resume a previous one. The first is round 1. The
   conductor states the round number in the reviewer brief and at CHECKPOINT 2.
2. Every round, including 1 and 2, presents its findings at CHECKPOINT 2; only findings the King accepts are
   fixed. Recommended defaults: fix blockers and majors, minors if cheap; the implementer self-checks style.
3. Round 3 is the cap: after round 3 no further round runs without the King.
4. An open blocker or major after round 3: the King chooses (a) one more fix plus review round (round 4, 5,
   ...); each extra round needs its own explicit yes and the cap never resets; (b) override: the PR is opened
   or updated with the finding recorded in the PR body under "Overrides" (severity, `file:line`, why
   accepted); (c) stop: no PR is opened or updated; the conductor reports and leaves the branch as is.
   Fixes the King accepts at round 3's CHECKPOINT 2 are implemented and verified (`dev-flow` sections 7 and
   8) without a further review, unless the King asks for round 4.
5. A rejected minor, nit or `uncertain` finding in any round, and every minor or nit left open or unfixed
   after the cap, goes to the PR body under "Residual risks" (severity, `file:line`, one line). A rejected
   (overridden) blocker or major in any round is an override and goes only under "Overrides".
6. An `uncertain` finding: the conductor reports its suggested check to the King (verify before acting). If it
   is not verified, list it under "Residual risks" marked `unverified`, never as a confirmed unfixed defect.
7. Never reclassify a finding to dodge the cap; only the King pulls a finding back into a round.
8. The incremental variant and `/pr-feedback` (an existing PR): fixes there are rounds too, counted per run
   from 1 (no state records earlier runs, so "never resets" in rule 4 applies within one run; the round
   number of earlier runs is stated in the PR comment when known). No `git-manager` operation edits an existing PR body, so changes to its "Residual risks" or
   "Overrides" lists are stated in the approved PR comment or reply, and the King edits the body if wanted.
