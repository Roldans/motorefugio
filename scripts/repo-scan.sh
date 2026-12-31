#!/bin/sh
# Repository secret and personal-data scan (Principle X). Usage: repo-scan.sh [root-dir]
# Exit codes: 0 clean, 1 findings, 2 usage or internal error.
# Output names the file, line and rule only; matched values are never printed.
# Keep scripts/repo-scan.ps1 in step with this file.

# Paths skipped by the content rules, anchored to the repo root: a trailing / is a directory prefix, otherwise an exact path.
CONTENT_EXCLUDES=".git/ .claude/scripts/ bin/ obj/ scripts/repo-scan.sh scripts/repo-scan.ps1"
# Extra paths skipped by the email rule only.
EMAIL_EXCLUDES=".specify/ kingdom.config.json src/MotoRefugio.Web/wwwroot/vendor/CHECKSUMS.sha256"
# The email rule matches ASCII addresses only; non-ASCII local parts are a known false negative.
EMAIL_RE='[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'

if [ "$#" -gt 1 ]; then
    echo "usage: repo-scan.sh [root-dir]" >&2
    exit 2
fi
if [ "$#" -eq 1 ]; then
    root=$1
else
    root=$(cd "$(dirname "$0")/.." 2>/dev/null && pwd) || exit 2
fi
if [ ! -d "$root" ]; then
    echo "repo-scan: not a directory: $root" >&2
    exit 2
fi
root=$(cd "$root" && pwd) || exit 2

if [ "$(printf 'a\nb\n' | xargs -d '\n' printf '%s,' 2>/dev/null)" != "a,b," ]; then
    echo "repo-scan: GNU xargs required (use pwsh scripts/repo-scan.ps1 on macOS)" >&2
    exit 2
fi

tmp=$(mktemp -d 2>/dev/null) || exit 2
trap 'rm -rf "$tmp"' EXIT INT TERM
findings=0
sep=$(printf '\001')
files="$tmp/files"

# Byte-wise matching: GNU grep in a UTF-8 locale would treat invalid UTF-8 files as binary and skip them.
LC_ALL=C
export LC_ALL

# Paths are listed NUL-separated with quoting off (non-ASCII names stay literal), then split on newlines.
# A file name containing a newline is unsupported: its pieces fail the existence check below (exit 2).
: > "$tmp/del"
if git -C "$root" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    git -C "$root" -c core.quotepath=off ls-files -z -co --exclude-standard > "$tmp/raw0" || { echo "repo-scan: git ls-files failed" >&2; exit 2; }
    git -C "$root" -c core.quotepath=off ls-files -z -d > "$tmp/del0" || { echo "repo-scan: git ls-files failed" >&2; exit 2; }
    tr '\0' '\n' < "$tmp/raw0" > "$tmp/raw"
    tr '\0' '\n' < "$tmp/del0" > "$tmp/del"
else
    (cd "$root" && find . -type f | sed 's|^\./||') > "$tmp/raw" || exit 2
fi
while IFS= read -r f; do
    [ -n "$f" ] || continue
    if [ -f "$root/$f" ]; then
        printf '%s\n' "$f"
    elif grep -Fxq -e "$f" "$tmp/del"; then
        :
    elif [ -d "$root/$f" ] || [ -L "$root/$f" ]; then
        :
    else
        echo "repo-scan: listed path is not readable as a file: $f" >&2
        exit 2
    fi
done < "$tmp/raw" > "$files"

excluded() { # $1 path, $2.. prefixes
    p=$1; shift
    for x in "$@"; do
        case "$x" in
            */) case "$p" in "$x"*) return 0 ;; esac ;;
            *) [ "$p" = "$x" ] && return 0 ;;
        esac
    done
    return 1
}

report() { # file line rule
    findings=$((findings + 1))
    echo "FINDING: $1:$2: $3"
}

# (a) gitleaks, when present.
if command -v gitleaks >/dev/null 2>&1; then
    gitleaks dir "$root" --redact --no-banner --no-color >"$tmp/gl.out" 2>&1
    rc=$?
    if [ "$rc" -eq 1 ]; then
        findings=$((findings + 1))
        echo "FINDING: gitleaks reported leaks (values redacted):"
        grep -E '^(RuleID|File|Line):' "$tmp/gl.out" | sed 's/^/    /'
        echo "    (re-run 'gitleaks dir . --redact --no-banner' for the full report)"
    elif [ "$rc" -ne 0 ]; then
        echo "repo-scan: gitleaks failed with exit code $rc" >&2
        exit 2
    fi
elif [ "$CI" = "true" ] || [ "$REPO_SCAN_REQUIRE_GITLEAKS" = "1" ]; then
    echo "repo-scan: gitleaks not found but required (CI or REPO_SCAN_REQUIRE_GITLEAKS=1)" >&2
    exit 2
else
    echo "WARNING: gitleaks not found: secret-pattern check skipped, project rules still run" >&2
fi

# Built-in secret patterns (fallback when gitleaks is absent, extra layer when present).
# Each grep reads the whole file list once; only file, line and rule are printed.
cd "$root" || exit 2
: > "$tmp/content"
: > "$tmp/email"
while IFS= read -r f; do
    base=${f##*/}
    base=$(printf '%s' "$base" | tr '[:upper:]' '[:lower:]')
    case "$base" in
        .env.example|.env.sample|.env.template|.env.dist) ;;
        .env|.env.*) report "$f" 0 "forbidden-file-env" ;;
    esac
    case "$base" in
        *.dump) report "$f" 0 "forbidden-file-dump" ;;
        *.sql.gz) report "$f" 0 "forbidden-file-sql-gz" ;;
        *.eml) report "$f" 0 "forbidden-file-eml" ;;
        key-*.xml) report "$f" 0 "data-protection-key-file" ;;
    esac
    excluded "$f" $CONTENT_EXCLUDES && continue
    printf '%s\n' "$f" >> "$tmp/content"
    excluded "$f" $EMAIL_EXCLUDES || printf '%s\n' "$f" >> "$tmp/email"
done < "$files"

run_rule() { # $1 rule name, $2 grep flags, $3 pattern, $4 file list
    [ -s "$4" ] || return 0
    xargs -d '\n' grep -HInZ$2 -e "$3" -- < "$4" 2>/dev/null | tr '\0' '\001' | awk -F '\001' '{ split($2, a, ":"); print $1 "\001" a[1] }' | sort -u > "$tmp/hits"
    while IFS=$sep read -r hf hl; do
        [ -n "$hf" ] && report "$hf" "$hl" "$1"
    done < "$tmp/hits"
}

run_rule private-key-header E '-----BEGIN [A-Z ]*PRIVATE KEY-----' "$tmp/content"
run_rule aws-access-key-id E 'AKIA[0-9A-Z]{16}' "$tmp/content"
run_rule github-token E 'gh[pousr]_[A-Za-z0-9]{36}' "$tmp/content"
run_rule password-assignment Ei '(password|pwd)[[:space:]]*=[[:space:]]*[^[:space:];"<>{}$%*]{4,}' "$tmp/content"

if [ -s "$tmp/content" ]; then
    xargs -d '\n' grep -Il -e '<key id=' -- < "$tmp/content" 2>/dev/null | xargs -d '\n' grep -Il -e '<descriptor' -- 2>/dev/null > "$tmp/dp" || true
    while IFS= read -r f; do
        [ -n "$f" ] && report "$f" 0 "data-protection-key-content"
    done < "$tmp/dp"
fi

if [ -s "$tmp/email" ]; then
    xargs -d '\n' grep -HInoZE -e "$EMAIL_RE" -- < "$tmp/email" 2>/dev/null | tr '\0' '\001' | awk -F '\001' '
        { dom = tolower($2); sub(/^.*@/, "", dom)
          if (dom == "example.invalid" || dom == "example.com" || dom ~ /\.example\.invalid$/ || dom ~ /\.example\.com$/) next
          split($2, a, ":"); print $1 "\001" a[1] }' | sort -u > "$tmp/hits"
    while IFS=$sep read -r hf hl; do
        [ -n "$hf" ] && report "$hf" "$hl" "email-outside-allow-list"
    done < "$tmp/hits"
fi

if [ "$findings" -gt 0 ]; then
    echo "repo-scan: $findings finding(s)" >&2
    exit 1
fi
echo "repo-scan: clean"
exit 0
