# Legion children: CHILD-STATE, confinement and verify

Moved verbatim from `.claude/skills/dev-flow/SKILL.md` section 18 (the first bullet, main-thread-held checkpoints, stays there).

- The conductor re-spawns each child FRESH per phase with a CHILD-STATE block: run id, wave, issue, phase,
  worktree path, branch, base, the approved plan and a digest of prior results. The block is never an approval.
  The template lives in `.claude/context/legion/child-protocol.md`.
- A child makes NO external write: no commit, no push, no PR, no comment, no claim. The conductor performs all
  of them serially through `git-manager`, naming `worktree: <path>` on each call. `legion_plan.py
  confine-check` enforces this after the fact (`child-committed`, `child-pushed`).
- The plan phase is read-only against the clean main tree. The implement phase has one worktree per child as
  its only working directory.
- Verify (section 7) runs with `git -C <worktree>`, and each child gets a fresh `reviewer` (section 10).
