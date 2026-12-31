<#
Repository secret and personal-data scan (Principle X). Usage: repo-scan.ps1 [root-dir]
Exit codes: 0 clean, 1 findings, 2 usage or internal error.
Output names the file, line and rule only; matched values are never printed.
Keep scripts/repo-scan.sh in step with this file.
#>
param([string]$Root)

$ErrorActionPreference = 'Stop'

# Paths skipped by the content rules, anchored to the repo root: a trailing / is a directory prefix, otherwise an exact path.
$ContentExcludes = @('.git/', '.claude/scripts/', 'bin/', 'obj/', 'scripts/repo-scan.sh', 'scripts/repo-scan.ps1')
# Extra paths skipped by the email rule only.
$EmailExcludes = @('.specify/', 'kingdom.config.json', 'src/MotoRefugio.Web/wwwroot/vendor/CHECKSUMS.sha256')
# The email rule matches ASCII addresses only; non-ASCII local parts are a known false negative.
$EmailRe =[regex]'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}'

if (-not $Root) { $Root = Join-Path $PSScriptRoot '..' }
if (-not (Test-Path -LiteralPath $Root -PathType Container)) {
    [Console]::Error.WriteLine("repo-scan: not a directory: $Root")
    exit 2
}
$Root = (Resolve-Path -LiteralPath $Root).ProviderPath

$script:findings = 0
function Report([string]$file, [int]$line, [string]$rule) {
    $script:findings++
    Write-Output "FINDING: ${file}:${line}: $rule"
}

function Test-Excluded([string]$path, [string[]]$list) {
    foreach ($x in $list) {
        if ($x.EndsWith('/')) {
            if ($path.StartsWith($x)) { return $true }
        } elseif ($path -eq $x) { return $true }
    }
    return $false
}

$inGit = $false
if (Get-Command git -ErrorAction SilentlyContinue) {
    $ErrorActionPreference = 'Continue'
    & git -C $Root rev-parse --is-inside-work-tree 2>&1 | Out-Null
    $inGit = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = 'Stop'
}
if ($inGit) {
    [Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $rawZ = (& git -C $Root -c core.quotepath=off ls-files -z -co --exclude-standard) -join "`n"
    if ($LASTEXITCODE -ne 0) { [Console]::Error.WriteLine('repo-scan: git ls-files failed'); exit 2 }
    $delZ = (& git -C $Root -c core.quotepath=off ls-files -z -d) -join "`n"
    if ($LASTEXITCODE -ne 0) { [Console]::Error.WriteLine('repo-scan: git ls-files failed'); exit 2 }
    $raw = $rawZ -split "`0"
    $deleted = @($delZ -split "`0")
} else {
    $deleted = @()
    $prefix = $Root.TrimEnd('\', '/').Length + 1
    $raw = Get-ChildItem -LiteralPath $Root -Recurse -File -Force | ForEach-Object { $_.FullName.Substring($prefix).Replace('\', '/') }
}
$files = @()
foreach ($p in $raw) {
    if (-not $p) { continue }
    $full = Join-Path $Root $p
    if (Test-Path -LiteralPath $full -PathType Leaf) { $files += $p }
    elseif ($deleted -contains $p) { continue }
    elseif (Test-Path -LiteralPath $full) { continue }
    else {
        [Console]::Error.WriteLine("repo-scan: listed path is not readable as a file: $p")
        exit 2
    }
}

# (a) gitleaks, when present.
$gl = Get-Command gitleaks -ErrorAction SilentlyContinue
if ($gl) {
    $ErrorActionPreference = 'Continue'
    $glOut = & gitleaks dir $Root --redact --no-banner --no-color 2>&1
    $rc = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($rc -eq 1) {
        $script:findings++
        Write-Output 'FINDING: gitleaks reported leaks (values redacted):'
        $glOut | ForEach-Object { "$_" } | Where-Object { $_ -match '^(RuleID|File|Line):' } | ForEach-Object { Write-Output "    $_" }
        Write-Output "    (re-run 'gitleaks dir . --redact --no-banner' for the full report)"
    } elseif ($rc -ne 0) {
        [Console]::Error.WriteLine("repo-scan: gitleaks failed with exit code $rc")
        exit 2
    }
} elseif ($env:CI -eq 'true' -or $env:REPO_SCAN_REQUIRE_GITLEAKS -eq '1') {
    [Console]::Error.WriteLine('repo-scan: gitleaks not found but required (CI or REPO_SCAN_REQUIRE_GITLEAKS=1)')
    exit 2
} else {
    [Console]::Error.WriteLine('WARNING: gitleaks not found: secret-pattern check skipped, project rules still run')
}

$contentRules = @(
    @{ Name = 'private-key-header'; Re = [regex]'-----BEGIN [A-Z ]*PRIVATE KEY-----' },
    @{ Name = 'aws-access-key-id'; Re = [regex]'AKIA[0-9A-Z]{16}' },
    @{ Name = 'github-token'; Re = [regex]'gh[pousr]_[A-Za-z0-9]{36}' },
    @{ Name = 'password-assignment'; Re = [regex]::new('(password|pwd)\s*=\s*[^\s;"<>{}$%*]{4,}', 'IgnoreCase') }
)
$enc = New-Object System.Text.UTF8Encoding($false)

foreach ($f in $files) {
    $base = ($f -split '/')[-1]
    if ($base -in @('.env.example', '.env.sample', '.env.template', '.env.dist')) { }
    elseif ($base -eq '.env' -or $base.StartsWith('.env.')) { Report $f 0 'forbidden-file-env' }
    if ($base -like '*.dump') { Report $f 0 'forbidden-file-dump' }
    elseif ($base -like '*.sql.gz') { Report $f 0 'forbidden-file-sql-gz' }
    elseif ($base -like '*.eml') { Report $f 0 'forbidden-file-eml' }
    elseif ($base -like 'key-*.xml') { Report $f 0 'data-protection-key-file' }
    if (Test-Excluded $f $ContentExcludes) { continue }

    $path = Join-Path $Root $f
    $bytes = [System.IO.File]::ReadAllBytes($path)
    if ([Array]::IndexOf($bytes, [byte]0) -ge 0) { continue }
    $text = $enc.GetString($bytes)
    $lines = $text -split "`r?`n"
    $checkEmail = -not (Test-Excluded $f $EmailExcludes)

    if ($text.Contains('<key id=') -and $text.Contains('<descriptor')) { Report $f 0 'data-protection-key-content' }
    for ($i = 0; $i -lt $lines.Count; $i++) {
        $l = $lines[$i]
        foreach ($r in $contentRules) {
            if ($r.Re.IsMatch($l)) { Report $f ($i + 1) $r.Name }
        }
        if ($checkEmail -and $l.Contains('@')) {
            foreach ($m in $EmailRe.Matches($l)) {
                $dom = $m.Value.Substring($m.Value.IndexOf('@') + 1).ToLowerInvariant()
                if ($dom -eq 'example.invalid' -or $dom -eq 'example.com' -or $dom.EndsWith('.example.invalid') -or $dom.EndsWith('.example.com')) { continue }
                Report $f ($i + 1) 'email-outside-allow-list'
                break
            }
        }
    }
}

if ($script:findings -gt 0) {
    [Console]::Error.WriteLine("repo-scan: $($script:findings) finding(s)")
    exit 1
}
Write-Output 'repo-scan: clean'
exit 0
