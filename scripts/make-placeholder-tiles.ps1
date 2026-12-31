<#
.SYNOPSIS
  Writes the committed placeholder tile archive (a valid PMTiles v3 file with a single zoom-0 vector tile).

.DESCRIPTION
  The archive has no map data: one `earth` polygon covering the whole tile, so the map script has a style
  source to load without any downloaded tiles (research R10, task T059). It uses only .NET and PowerShell
  built-ins, and the output is byte-for-byte deterministic. Spec: https://github.com/protomaps/PMTiles/blob/main/spec/v3/spec.md

  Usage: pwsh scripts/make-placeholder-tiles.ps1 [-Output <path>]
#>
[CmdletBinding()]
param(
    [string]$Output = ''
)

$ErrorActionPreference = 'Stop'

if (-not $Output) {
    $Output = Join-Path (Join-Path $PSScriptRoot '..') 'src/MotoRefugio.Web/wwwroot/tiles/placeholder.pmtiles'
}

function Add-Varint([System.Collections.Generic.List[byte]]$Buffer, [uint64]$Value) {
    while ($Value -ge 128) {
        $Buffer.Add([byte](($Value -band 127) -bor 128))
        $Value = $Value -shr 7
    }
    $Buffer.Add([byte]$Value)
}

function Get-ZigZag([int]$Value) {
    [uint64](($Value -shl 1) -bxor ($Value -shr 31)) -band 0xFFFFFFFFL
}

function Add-LengthDelimited([System.Collections.Generic.List[byte]]$Buffer, [int]$Field, [byte[]]$Bytes) {
    Add-Varint $Buffer (($Field -shl 3) -bor 2)
    Add-Varint $Buffer $Bytes.Length
    $Buffer.AddRange($Bytes)
}

function Add-UInt64([System.Collections.Generic.List[byte]]$Buffer, [uint64]$Value) {
    $Buffer.AddRange([BitConverter]::GetBytes($Value))
}

function Add-Int32([System.Collections.Generic.List[byte]]$Buffer, [int]$Value) {
    $Buffer.AddRange([BitConverter]::GetBytes($Value))
}

# Mapbox Vector Tile: one layer "earth" with one polygon feature covering the whole 4096-unit tile.
$geometry = [System.Collections.Generic.List[byte]]::new()
foreach ($value in @(9, (Get-ZigZag 0), (Get-ZigZag 0), 26, (Get-ZigZag 4096), (Get-ZigZag 0), (Get-ZigZag 0), (Get-ZigZag 4096), (Get-ZigZag -4096), (Get-ZigZag 0), 15)) {
    Add-Varint $geometry $value
}

$feature = [System.Collections.Generic.List[byte]]::new()
Add-Varint $feature (3 -shl 3)
Add-Varint $feature 3
Add-LengthDelimited $feature 4 $geometry.ToArray()

$layer = [System.Collections.Generic.List[byte]]::new()
Add-LengthDelimited $layer 1 ([System.Text.Encoding]::UTF8.GetBytes('earth'))
Add-LengthDelimited $layer 2 $feature.ToArray()
Add-Varint $layer (5 -shl 3)
Add-Varint $layer 4096
Add-Varint $layer (15 -shl 3)
Add-Varint $layer 2

$tile = [System.Collections.Generic.List[byte]]::new()
Add-LengthDelimited $tile 3 $layer.ToArray()
$tileBytes = $tile.ToArray()

# Root directory (no internal compression): one entry for tile id 0 (z0/0/0), run length 1.
$directory = [System.Collections.Generic.List[byte]]::new()
Add-Varint $directory 1
Add-Varint $directory 0
Add-Varint $directory 1
Add-Varint $directory $tileBytes.Length
Add-Varint $directory 1
$directoryBytes = $directory.ToArray()

$metadata = '{"name":"MotoRefugio placeholder","description":"Placeholder tiles with no map data","version":"1","type":"baselayer","vector_layers":[{"id":"earth","fields":{}}]}'
$metadataBytes = [System.Text.Encoding]::UTF8.GetBytes($metadata)

$rootOffset = 127
$metadataOffset = $rootOffset + $directoryBytes.Length
$leafOffset = $metadataOffset + $metadataBytes.Length
$tileOffset = $leafOffset

$header = [System.Collections.Generic.List[byte]]::new()
$header.AddRange([System.Text.Encoding]::ASCII.GetBytes('PMTiles'))
$header.Add(3)
Add-UInt64 $header $rootOffset
Add-UInt64 $header $directoryBytes.Length
Add-UInt64 $header $metadataOffset
Add-UInt64 $header $metadataBytes.Length
Add-UInt64 $header $leafOffset
Add-UInt64 $header 0
Add-UInt64 $header $tileOffset
Add-UInt64 $header $tileBytes.Length
Add-UInt64 $header 1
Add-UInt64 $header 1
Add-UInt64 $header 1
$header.Add(1)
$header.Add(1)
$header.Add(1)
$header.Add(1)
$header.Add(0)
$header.Add(0)
Add-Int32 $header (-1800000000)
Add-Int32 $header (-850511287)
Add-Int32 $header 1800000000
Add-Int32 $header 850511287
$header.Add(0)
Add-Int32 $header 0
Add-Int32 $header 0
if ($header.Count -ne 127) { throw "PMTiles header must be 127 bytes, got $($header.Count)" }

$archive = [System.Collections.Generic.List[byte]]::new()
$archive.AddRange($header)
$archive.AddRange($directoryBytes)
$archive.AddRange($metadataBytes)
$archive.AddRange($tileBytes)

$target = [System.IO.Path]::GetFullPath($Output)
New-Item -ItemType Directory -Force -Path ([System.IO.Path]::GetDirectoryName($target)) | Out-Null
[System.IO.File]::WriteAllBytes($target, $archive.ToArray())
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $target).Hash.ToLowerInvariant()
Write-Output "Wrote $target ($($archive.Count) bytes, SHA-256 $hash)"
