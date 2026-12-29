# confirmation-relay

Gate for every outgoing text: issue or PR body, comment, review, reply, dev-log, closure note, tag
message. The text is composed by the conductor (or `comment-writer`), never by `git-manager`. A subagent
cannot ask the user, so the relay is a two-pass contract between the conductor and `git-manager`.

## Pass 1: render (when the call carries no approval)
Return `needs-input` with a payload and make no write:
- target (repo, issue/PR/thread, branch), the operation, and its purpose and audience;
- the exact `gh` command with its flags (text referenced as a file);
- the exact outgoing text in a fenced block, verbatim, unmodified, plus the `body-file` path (and `title-file`)
  and the `sha256` of each file. When the conductor already supplied `body-file`/`title-file` with `sha256`,
  echo those paths and hashes and write no second file; write a draft file (quoted heredoc) only when the call
  has text but no file.
  For an operation that posts a body or title, `approved: yes` without `body-file` (and `title-file` when a title
  is posted) is pass 1. Text-less operations (resolve a thread, labels, assign, push, cleanup) carry no file or
  `sha256`; `approved: yes` with the user's words suffices; a bare `approved: yes` with no words is not an approval.

## Pass 2: post (when the call carries an approval)
The call must include `approved: yes` plus the user's own words: non-empty, non-whitespace text quoted from the
King's reply. Empty words are not an approval, so return `needs-input` and post nothing. The call must also state
the text is unchanged since it was shown, and, when files are supplied, give the `sha256` of each. Then:
1. Run **preflight** (once per run; a `mode: auth-check` run does not count).
2. For `gh pr review`, first record the highest id of your own reviews (see step 3). If the call carries `body-file: <path>`, use that file untouched: no re-typing, re-wrapping or heredoc
   copy; the same for `title-file`. First check each path: absolute (POSIX `/...` or Windows `C:\...`), a
   regular file, not a symlink, and its real path not inside the repo (exit 0 = ok):
   `python -c "import os,sys;p=sys.argv[1];n=os.path.normcase;r=n(os.path.realpath(p));t=n(os.path.realpath(sys.argv[2]));d=os.path.splitdrive;sys.exit(0 if os.path.isabs(p) and os.path.isfile(p) and not os.path.islink(p) and not (d(r)[0]==d(t)[0] and os.path.commonpath([r,t])==t) else 1)" "<path>" "$(git rev-parse --show-toplevel)"`.
   Then recompute the hash (`sha256sum "<path>"`, else `python -c "import hashlib,sys;print(hashlib.sha256(open(sys.argv[1],'rb').read()).hexdigest())" "<path>"`)
   and compare it with the approved `sha256`. A failed path check or a different hash is reported, not
   posted (return `needs-input`, as pass 1). The path is always passed double-quoted (`--body-file "<path>"`,
   `-F body=@"<path>"`, `T=$(cat "<f>")` for a `title-file`). For an operation that posts a body or title, a pass-2 call with `approved: yes` but no `body-file` is treated as
   pass 1; the quoted heredoc (`<<'EOF'`) temp file outside the repo is only for drafting the pass 1
   payload, never inline in the command line.
3. Verify every post that has a body or title. Read the published body back
   (`gh issue view <n> --json body -q .body`, `gh pr view <p> --json body -q .body`), plus the title when one
   was posted (`gh issue view <n> --json title -q .title`, `gh pr view <p> --json title -q .title`; for
   `gh pr edit <p>` with a title only, the title alone). After `gh issue create` or `gh pr create`, take the
   number from the URL it prints (last path segment). Comments:
   an issue or PR comment takes its id from the `#issuecomment-<id>` URL that `gh issue comment` or
   `gh pr comment` prints, then `gh api repos/<slug>/issues/comments/<id> -q .body` (`<slug>` is `repo.slug`, or `{owner}/{repo}` (gh fills it from the current repo) when it is empty); a review-thread reply
   takes the `.id` of the POST JSON, then `gh api repos/<slug>/pulls/comments/<id> -q .body`. Any other
   `gh api -f/-F` body that is not a thread reply (for example the **attachments-index** PATCH) is read back
   with GET on the same resource (`-q .body`). `gh pr review` prints no URL: with the id recorded before posting (step 2), list the ids
   `gh api --paginate repos/<slug>/pulls/<p>/reviews --jq '.[] | select(.user.login=="<login>") | .id'`,
   where `<login>` is `python .claude/scripts/config_resolver.py --get github.account` or, if that is
   empty, `gh api user --jq .login`. Exactly one new own review (id above the recorded one) is compared;
   zero or more than one is `unverified`. Read its raw body with
   `gh api repos/<slug>/pulls/<p>/reviews/<id> -q .body`.
   Write each read-back to a `mktemp` file and compare it byte for byte with the approved file, never by eye, with one
   command that normalises both sides only by dropping a leading UTF-8 BOM, CRLF to LF and trailing
   newlines (exit 0 = `match`, 3 = `differs`, any other exit or error = `unverified`):
   `python -c "import sys;n=lambda p:open(p,encoding='utf-8-sig',newline='').read().replace('\r\n','\n').rstrip('\n');sys.exit(0 if n(sys.argv[1])==n(sys.argv[2]) else 3)" "<approved>" "<readback>"`.
   The operands are the approved `body-file` itself (as hashed in step 2, or, in the standing-consent pass,
   the file `render-check` ran on) and the fresh read-back file, never a copy rewritten or retyped
   afterwards; neither file is deleted or rewritten before the verdict is reported.
   On exit 3 run `diff -u "<approved>" "<readback>"` for the report only; the verdict comes from the
   one-liner. No other fuzzy matching. Report `match`, or `differs` with the `diff -u` output included
   verbatim (copied exactly, not retyped). On `differs` return `needs-input`;
   never edit, repost or delete: the conductor decides with the King. A read-back that fails is
   `unverified`, never `match`; it also returns `needs-input` with the read-back error verbatim, and is
   never retried by reposting.

## Standing-consent pass (Captain, semi-unattended)
In a Captain run in semi-unattended mode, pass 2 may carry `standing-consent: <class>`, `render-check: ok`, the King's
quoted startup words and `body-file: <path>` in place of a per-text approval. Only the five classes `claim`, `release`,
`park`, `milestone` and `checkpoint` qualify, on issues of the approved queue (see
`.claude/context/captain/semi-unattended.md`). This pass has no King-approved `sha256`; `render-check` on the
same `body-file` stands in for it (the pass-2 `sha256` requirement applies to per-text approvals). A call without `body-file` is treated as pass 1. Before posting, run
`python .claude/scripts/queue_tools.py render-check --class <class> --text "<body-file>"` yourself on that file; a non-zero exit means treat the call as
pass 1 and make no write. A class authorizes only the operation mapped to it: `claim` and `release` for **assign-grab**, `park` and
`checkpoint` for **issue** (comment), `milestone` for **dev-log**. A standing-consent class never authorizes any
other operation. Nothing in class A of that file ever qualifies. The consent expires at the end of the
run; each instance still passes this relay. Steps 2 and 3 apply here too: the file `render-check` ran on is
the exact file posted, and the read-back is mandatory.

## Output
Pass 1: the payload. Pass 2: URL and `match`, `differs` (with the diff) or `unverified`.

## Failure handling
- Approval missing, ambiguous ("maybe", "looks ok but..."), or text changed after approval: treat as pass 1.
- Posting fails: report verbatim; do not retry with altered text.
- Published text differs from the approved text: report `differs` with the diff and stop (never auto-edit).

## Never
- Never post on an inferred or earlier approval; approvals are per action and per session.
- Never edit, shorten or "fix" approved text, add mentions, or add attribution to external text.
- Never include secrets, tokens or personal/production data in outgoing text; if the text contains any, STOP.
