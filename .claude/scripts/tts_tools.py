#!/usr/bin/env python3
"""Local text-to-speech helper for the tts skill (stdlib only). Off by default: packs.tts must be true.

Subcommands:
  hook [--dry-run]     the Stop-hook entry point. Reads the hook JSON on stdin, speaks the sanitized
                       `last_assistant_message` (UNVERIFIED field name) with ONE local engine process, and ALWAYS exits 0
                       (an exit code of 2 would continue the conversation). Stdout stays empty unless --dry-run.
  test [--dry-run]     speak a fixed phrase; the King runs it from their own terminal.

--dry-run prints {engine, argv, chars, text} and executes nothing.
Global option (before the subcommand): --config-root DIR  the config root (default: auto-detect).
Exit codes: hook always 0; test 0 ok, 2 bad input, 7 pack disabled. A missing engine program is a skipped speech
(one line on stderr, exit 0), never an error.
Text reaches the engine only on its stdin, never in argv or a shell string; the program is an absolute path chosen from
ENGINES (no PATH lookup, no configurable command); the process is waited for with a timeout.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

_IMPORT_ERROR = None
try:
    from retro_tools import redact
except ImportError as _e:  # pragma: no cover - exercised by a test that blocks the import
    _IMPORT_ERROR = _e

import config_resolver  # noqa: E402

EXIT_OK, EXIT_BAD, EXIT_REFUSED = 0, 2, 7
PACK_KEY = "tts"
ENGINE_NAMES = ("auto", "say", "espeak-ng", "sapi")
MAX_INPUT_CHARS = 20000
MAX_STDIN_BYTES = 4_000_000
TIMEOUT_SECONDS = 120
TEST_PHRASE = "Kingdom Code speech test."
CODE_OMITTED = " code omitted. "
CONTROL_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
FENCE_RE = re.compile(r"```.*?(?:```|\Z)", re.S)
LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")
URL_RE = re.compile(r"https?://\S+")
STRIP_CHARS = "`*#<>[]{}|\\"
ENV_ALLOW = ("PATH", "SystemRoot", "windir", "HOME", "USERPROFILE", "TEMP", "TMP", "LANG")
CUT_FRACTION = 0.6

SAPI_SCRIPT = (
    "Add-Type -AssemblyName System.Speech; "
    "$r = New-Object System.IO.StreamReader([Console]::OpenStandardInput(), [System.Text.Encoding]::UTF8); "
    "$t = $r.ReadToEnd(); "
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$s.Speak($t)"
)
SAPI_PROGRAM = "%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe"

# engine -> (auto platform prefix, candidate programs in order, fixed arguments). Absolute paths only.
ENGINES = {
    "say": ("darwin", ("/usr/bin/say",), ("-f", "-")),
    "espeak-ng": ("linux", ("/usr/bin/espeak-ng", "/usr/local/bin/espeak-ng", "/usr/bin/espeak",
                            "/usr/local/bin/espeak"), ("--stdin",)),
    "sapi": ("win32", (SAPI_PROGRAM,), ("-NoProfile", "-NonInteractive", "-Command", SAPI_SCRIPT)),
}


class InputError(ValueError):
    pass


class Refused(ValueError):
    pass


# --- sanitizing ------------------------------------------------------------------------------------------

def sanitize(text: str, max_chars: int) -> str:
    """The eight fixed steps, in this order. The result is plain words only."""
    text = text[:MAX_INPUT_CHARS]                                   # 1 cut the input
    text = FENCE_RE.sub(CODE_OMITTED, text)                         # 2 fenced code blocks
    text = LINK_RE.sub(r"\1", text)                                 # 3 markdown links keep their text
    text = URL_RE.sub("link", text)                                 # 4 bare URLs
    text = redact(text)                                             # 5 secret-shaped strings and home paths
    for ch in STRIP_CHARS:                                          # 6 markup characters
        text = text.replace(ch, " ")
    text = " ".join(CONTROL_RE.sub(" ", text).split())              # 7 control characters, whitespace
    if len(text) > max_chars:                                       # 8 truncate at a word when one is near
        cut = text[:max_chars]
        if not text[max_chars].isspace():
            space = cut.rfind(" ")
            if space >= CUT_FRACTION * max_chars:
                cut = cut[:space]
        text = cut
    return text.strip()


# --- engines ---------------------------------------------------------------------------------------------

def select_engine(configured: str, platform: str):
    """The engine name for the configured value, or None when `auto` finds no engine for this platform."""
    if configured != "auto":
        return configured if configured in ENGINES else None
    for name, (prefix, _programs, _args) in ENGINES.items():
        if platform.startswith(prefix):
            return name
    return None


def file_exists(path: str) -> bool:
    return os.path.isfile(path)


def current_platform() -> str:
    return sys.platform


def resolve_argv(engine: str, isfile=None):
    """[absolute program, *fixed args] for the first existing candidate, or None when no candidate exists."""
    isfile = isfile or file_exists
    _prefix, programs, args = ENGINES[engine]
    for program in programs:
        if engine == "sapi":
            program = program.replace("%SystemRoot%", os.environ.get("SystemRoot") or "C:\\Windows")
        if isfile(program):
            return [program, *args]
    return None


def safe_env() -> dict:
    return {k: os.environ[k] for k in ENV_ALLOW if k in os.environ}


def run_engine(argv: list, text: str) -> None:
    subprocess.run(argv, input=text.encode("utf-8"), shell=False, timeout=TIMEOUT_SECONDS,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=tempfile.gettempdir(), env=safe_env())


def say_line(message: str) -> None:
    print(f"tts: {message}", file=sys.stderr)


def speak(text: str, cfg: dict, dry_run: bool, platform=None, isfile=None) -> None:
    """Sanitize and speak (or print the plan). Never raises on a missing engine or a failed engine run."""
    tts_cfg = cfg.get("tts") if isinstance(cfg.get("tts"), dict) else {}
    configured, max_chars = tts_cfg.get("engine", "auto"), tts_cfg.get("max_chars", 600)
    if configured not in ENGINE_NAMES or isinstance(max_chars, bool) or not isinstance(max_chars, int) \
            or not 100 <= max_chars <= 1500:
        raise InputError("config tts.engine or tts.max_chars is out of range")
    clean = sanitize(text, max_chars)
    if not clean:
        return
    engine = select_engine(configured, platform if platform is not None else current_platform())
    if engine is None:
        say_line("no speech engine for this platform; skipped")
        return
    argv = resolve_argv(engine, (lambda _p: True) if dry_run else isfile)
    if dry_run:
        sys.stdout.write(json.dumps({"engine": engine, "argv": argv, "chars": len(clean), "text": clean},
                                    indent=2, ensure_ascii=False) + "\n")
        return
    if argv is None:
        say_line(f"the {engine} program was not found; skipped")
        return
    try:
        run_engine(argv, clean)
    except Exception as e:  # a failed or timed-out speech never matters to the session
        say_line(f"the {engine} run failed ({e.__class__.__name__}); skipped")


# --- subcommands -----------------------------------------------------------------------------------------

def config_root_of(args) -> Path:
    return Path(args.config_root) if args.config_root else config_resolver.find_root()


def load_enabled(args):
    """The merged config when packs.tts is a literal true, else None (also for an unreadable config)."""
    try:
        cfg = config_resolver.load(config_root_of(args))
    except (OSError, ValueError):
        return None
    return cfg if config_resolver.pack_enabled(cfg, PACK_KEY) else None


def cmd_hook(args) -> int:
    try:
        cfg = load_enabled(args)
        if cfg is None:
            return EXIT_OK
        raw = sys.stdin.buffer.read(MAX_STDIN_BYTES).decode("utf-8", errors="replace")
        data = json.loads(raw)
        message = data.get("last_assistant_message") if isinstance(data, dict) else None
        if isinstance(message, str) and message.strip():
            speak(message, cfg, args.dry_run)
    except Exception as e:  # fail open: a hook error must never stop or continue the session
        say_line(f"hook skipped ({e.__class__.__name__})")
    return EXIT_OK


def cmd_test(args) -> int:
    cfg = load_enabled(args)
    if cfg is None:
        print("refused: pack disabled", file=sys.stderr)
        return EXIT_REFUSED
    try:
        speak(TEST_PHRASE, cfg, args.dry_run)
    except InputError as e:
        print(str(e), file=sys.stderr)
        return EXIT_BAD
    return EXIT_OK


# --- cli -------------------------------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config-root", help="the config root holding kingdom.config.json (default: auto-detect)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("hook")
    p.add_argument("--dry-run", action="store_true", help="print {engine, argv, chars, text}; execute nothing")
    p.set_defaults(fn=cmd_hook)
    p = sub.add_parser("test")
    p.add_argument("--dry-run", action="store_true", help="print {engine, argv, chars, text}; execute nothing")
    p.set_defaults(fn=cmd_test)
    return ap


def subcommand_of(argv: list):
    """The first positional token, skipping the value of --config-root."""
    skip = False
    for tok in argv:
        if skip:
            skip = False
        elif tok == "--config-root":
            skip = True
        elif not tok.startswith("-"):
            return tok
    return None


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    is_hook = subcommand_of(argv) == "hook"
    try:
        for stream in (sys.stdout, sys.stderr):
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(encoding="utf-8", newline="\n")
        if _IMPORT_ERROR is not None:
            say_line(f"cannot import retro_tools: {_IMPORT_ERROR}")
            return EXIT_OK if is_hook else EXIT_BAD
        args = build_parser().parse_args(argv)
        return args.fn(args)
    except SystemExit as e:
        if is_hook:
            return EXIT_OK
        return e.code if isinstance(e.code, int) else EXIT_BAD
    except Exception as e:
        say_line(f"failed ({e.__class__.__name__})")
        return EXIT_OK if is_hook else EXIT_BAD


if __name__ == "__main__":
    sys.exit(main())
