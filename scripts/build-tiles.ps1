<#
.SYNOPSIS
  Extracts a regional PMTiles archive for the launch regions from a full planet or regional build.

.DESCRIPTION
  Research R10 (specs/001-host-network-v1/research.md): the map is self-hosted. Tiles come from OpenStreetMap
  data in the Protomaps basemap schema and are served from our own origin as a single static .pmtiles file with
  HTTP Range requests, so no third-party tile or CDN host is ever contacted.

  The Protomaps `pmtiles` command-line tool must be installed and on PATH (https://github.com/protomaps/go-pmtiles).
  -Source is a local .pmtiles file or an https URL of a Protomaps basemap build. -Bbox is
  min_lon,min_lat,max_lon,max_lat. The output is gitignored (only tiles/placeholder.pmtiles is committed):
  do NOT commit it. This script is not run in CI.

  Attribution: the tiles contain OpenStreetMap data under the ODbL. The map shows "(c) OpenStreetMap contributors"
  and the site must keep that credit wherever the real tiles are served.

  Usage: pwsh scripts/build-tiles.ps1 -Source <file-or-url> -Bbox <min_lon,min_lat,max_lon,max_lat> [-MaxZoom 10] [-Output <path>]
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$Source,

    [Parameter(Mandatory = $true)]
    [string]$Bbox,

    [ValidateRange(0, 15)]
    [int]$MaxZoom = 10,

    [string]$Output = ''
)

$ErrorActionPreference = 'Stop'

if (-not $Output) {
    $Output = Join-Path (Join-Path $PSScriptRoot '..') 'src/MotoRefugio.Web/wwwroot/tiles/launch-regions.pmtiles'
}

if ($Bbox -notmatch '^-?\d+(\.\d+)?,-?\d+(\.\d+)?,-?\d+(\.\d+)?,-?\d+(\.\d+)?$') {
    throw 'Bbox must be four decimal numbers: min_lon,min_lat,max_lon,max_lat'
}

if (-not (Get-Command pmtiles -ErrorAction SilentlyContinue)) {
    throw 'The pmtiles command-line tool is not on PATH. Install it from https://github.com/protomaps/go-pmtiles/releases and retry.'
}

$target = [System.IO.Path]::GetFullPath($Output)
New-Item -ItemType Directory -Force -Path ([System.IO.Path]::GetDirectoryName($target)) | Out-Null

& pmtiles extract $Source $target "--bbox=$Bbox" "--maxzoom=$MaxZoom"
if ($LASTEXITCODE -ne 0) {
    throw "pmtiles extract failed with exit code $LASTEXITCODE"
}

$file = Get-Item -LiteralPath $target
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $target).Hash.ToLowerInvariant()
Write-Output "Wrote $target"
Write-Output "Size:    $($file.Length) bytes"
Write-Output "SHA-256: $hash"
Write-Warning 'Do not commit this file (it is gitignored). Keep the OpenStreetMap contributors (ODbL) attribution visible on the map.'
