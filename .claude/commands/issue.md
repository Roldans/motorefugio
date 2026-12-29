---
description: Draft and file a GitHub issue
argument-hint: <description>
allowed-tools: Agent, AskUserQuestion
---

Create a GitHub issue from: $ARGUMENTS

You are the conductor (main thread). Do not run git/gh yourself; delegate.
Spawn every child with `run_in_background: false` (dev-flow section 4).

1. Spawn `git-manager` **resolve** and **inspect** to get the repo, plus the open issues (`gh issue list --state open --limit 50 --json number,title,labels`).
2. Spawn `issue-writer` with the description and the open-issue list; get the payload (title, body, labels,
   priority reason, dedup note). If it flags a duplicate, spawn `comment-writer` for a comment on the
   existing issue instead.
3. **[CHECKPOINT]** Explain that yes files the exact issue shown, edit returns it for revision, and cancel
   creates nothing. Confirmation-relay: write the title and body to files outside the repo first and show the exact payload via Read with each file's `sha256` (dev-flow section 15). Ask whether to file as-is, edit, or
   cancel. Never file without a clear yes; an edit goes back to the writer and is shown again. The payload
   may carry a suggested `copilot-ok` label; show its `COPILOT-OK:` line. If `LABELS:` and `COPILOT-OK:` disagree,
   return the draft to the writer. The King may drop it through edit, which
   returns to the writer and is shown again, so what is filed matches what was approved.
4. On yes, spawn `git-manager` **issue** with the approved `body-file`/`title-file` and their `sha256`, plus the three approval items it needs:
   `approved: yes`, the user's own words, and a statement that the text is unchanged since it was shown. Report the issue URL.
