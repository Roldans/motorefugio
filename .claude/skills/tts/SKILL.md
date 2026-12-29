---
name: tts
description: >-
  Optional pack: read the end of each reply aloud with a local speech engine, through a Stop hook the King installs
  by hand in the gitignored local settings. No command. Use when the King asks how the speech hook works, what it
  may run, what it may say, or how to install it.
---

# Text to speech

This pack speaks a short, sanitised version of the assistant's last reply through an engine already on the King's
machine. It has no command. It runs only from a Stop hook that the King installs by hand in the gitignored
`.claude/settings.local.json`. The repo never applies the install, the tracked settings never contain it and the
`git-manager` **inspect** allow-list never names the helper. The repo's own `CLAUDE.md` overrides anything here.

The helper is `.claude/scripts/tts_tools.py`. The shared registry, gate and refusal text are in the `packs` skill
(`.claude/skills/packs/SKILL.md`). This pack is the one automatic piece among the packs: it is bounded, local and
fail-open.

## Pack gate

Key: `packs.tts`. The hook reads the merged config through the resolver and proceeds only when the key is exactly
`true`. When it is not, and also when the config cannot be read, the hook exits 0 and prints nothing. The `test`
subcommand exits 7 when the key is not `true`. Settings are read with
`python .claude/scripts/config_resolver.py --get <key>`; keys: `tts.engine`, `tts.max_chars`.

## What it may execute

Subcommands of the helper: `hook` (reads the Stop-hook JSON on stdin) and `test` (speaks a fixed phrase; the King
runs it from his own terminal). Both accept `--dry-run`, which prints `{engine, argv, chars, text}` and executes
nothing.

The hook always exits 0, on every path including an unexpected error. An exit 2 would continue the conversation,
which would be a loop. Stdout is empty in normal mode. `test` exits 0 ok, 2 bad input, 7 pack disabled.

It executes at most ONE process, chosen by `tts.engine`, by absolute path, with no PATH lookup and no configurable
command:

| Engine | `auto` picks it on | Program and arguments |
|---|---|---|
| `say` | macOS | `/usr/bin/say -f -` |
| `espeak-ng` | Linux | the first existing of `/usr/bin/espeak-ng`, `/usr/local/bin/espeak-ng`, `/usr/bin/espeak`, `/usr/local/bin/espeak`, with `--stdin` |
| `sapi` | Windows | `%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe -NoProfile -NonInteractive -Command <script>`; the script sets UTF-8 input encoding, loads System.Speech, reads all of stdin and speaks it |

The call is one `subprocess.run` with an argument list, `shell=False`, a 120-second timeout, output discarded, the
system temp directory as working directory and an allow-listed environment (PATH, SystemRoot, windir, HOME,
USERPROFILE, TEMP, TMP, LANG). The text goes in on stdin only, as UTF-8 bytes, never in an argument or a shell
string. There is no background or detached process and no cloud engine: every engine is local. A missing engine
program exits 0 with one line on stderr.

## What it may say

The only source is the `last_assistant_message` field of the Stop-hook input (UNVERIFIED: confirm with the probe in
`docs/P8-dry-run.md`). There is no transcript fallback; when the field is absent the hook exits 0 and says nothing.

Sanitising runs in exactly this order:

1. Cut the input to 20,000 characters.
2. Replace each fenced code block with ` code omitted. `; an unterminated fence swallows the rest.
3. Turn `[text](url)` into `text`.
4. Replace `https?://\S+` with `link`.
5. Redact secrets and personal data with the shared redaction helper (`retro_tools.redact`).
6. Replace each of the characters `` ` * # < > [ ] { } | \ `` with a space.
7. Replace control characters with a space and collapse whitespace.
8. Truncate to `tts.max_chars`: when the character after the cut is not whitespace and a space exists at or after 60
   percent of the maximum, cut at that space; otherwise hard cut. Strip the result.

An empty result executes nothing.

## Install the hook

Documented here, never applied by the repo. The King adds this to the gitignored `.claude/settings.local.json`, and
enables the pack by hand with `"packs": {"tts": true}` in `kingdom.config.local.json`:

```json
{"hooks":{"Stop":[{"hooks":[{"type":"command","command":"python \"$CLAUDE_PROJECT_DIR/.claude/scripts/tts_tools.py\" hook","timeout":130}]}]}}
```

Notes, all UNVERIFIED until the probes in `docs/P8-dry-run.md` run:

- The hook is synchronous: the prompt returns after the speech, up to the 120-second limit. That trade-off is accepted.
- The timeout is read as seconds.
- Whether a Stop hook in the local settings adds to the tracked guard hook rather than replacing it is a probe.
- The Gatekeeper is unchanged: it checks only `git` and `gh`.

Try it from the King's own terminal first: `python .claude/scripts/tts_tools.py test --dry-run` shows what would run,
and `python .claude/scripts/tts_tools.py test` speaks the fixed phrase.

## Never

- Never put the hook in a tracked file, and never name the helper in `git-manager` **inspect** or in any command.
- Never run the helper from the conductor or from an agent; the King runs `test` himself.
- Never pass text on a command line or in a shell string; stdin only.
- Never start more than one process, a detached or background process, or a shell.
- Never use a PATH lookup or a configurable command, and never add a cloud engine.
- Never exit non-zero from the hook, and never print to stdout in normal mode.
- Never speak code, links, secrets or the text of anything but the last reply, and never read a transcript.
