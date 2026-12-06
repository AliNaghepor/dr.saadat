[CmdletBinding()]
param(
    [Parameter(Mandatory = $false)]
    [string]$BundleRoot = "artifacts/offline"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$root = if ([System.IO.Path]::IsPathRooted($BundleRoot)) { [System.IO.Path]::GetFullPath($BundleRoot) } else { [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $BundleRoot)) }
$manifestPath = Join-Path $root "offline-prerequisites.manifest.json"
if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
    throw "Offline prerequisite manifest is missing: $manifestPath"
}

$manifest = Get-Content -LiteralPath $manifestPath -Raw | ConvertFrom-Json
if ($manifest.schemaVersion -ne 1 -or $manifest.target -ne "windows-11-x64") {
    throw "Unsupported offline prerequisite manifest schema or target."
}

$expected = @{
    python = @{ version = "3.14.10"; file = "python-3.14.10-amd64.exe" }
    postgresql = @{ version = "18.7"; file = "postgresql-18.7-1-windows-x64.exe" }
    serviceWrapper = @{ version = "2.12.0"; file = "WinSW-x64.exe" }
}

foreach ($name in $expected.Keys) {
    $entry = $manifest.assets.$name
    if ($null -eq $entry) { throw "Manifest entry '$name' is missing." }
    if ($entry.version -ne $expected[$name].version -or $entry.file -ne $expected[$name].file) {
        throw "Manifest entry '$name' does not match the pinned Windows 11 prerequisite."
    }
    if ($entry.sha256 -notmatch '^[a-f0-9]{64}$') {
        throw "Manifest entry '$name' has an invalid SHA-256 value."
    }

    $path = Join-Path $root $entry.file
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Bundled prerequisite is missing: $($entry.file)"
    }
    $file = Get-Item -LiteralPath $path
    if ($file.Length -ne [long]$entry.sizeBytes) {
        throw "Bundled prerequisite size does not match the manifest: $($entry.file)"
    }
    $actualHash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualHash -ne $entry.sha256) {
        throw "Bundled prerequisite SHA-256 mismatch: $($entry.file)"
    }
}

if ($null -eq $manifest.wheelhouse -or @($manifest.wheelhouse).Count -eq 0) {
    throw "Manifest does not contain a Python wheelhouse."
}
foreach ($wheel in $manifest.wheelhouse) {
    if ($wheel.file -notmatch '^wheelhouse/[A-Za-z0-9_.+-]+\.whl$' -or $wheel.sha256 -notmatch '^[a-f0-9]{64}$') {
        throw "Invalid wheelhouse manifest entry."
    }
    $path = Join-Path $root ($wheel.file -replace '/', [System.IO.Path]::DirectorySeparatorChar)
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Bundled Python wheel is missing: $($wheel.file)"
    }
    $file = Get-Item -LiteralPath $path
    if ($file.Length -ne [long]$wheel.sizeBytes) {
        throw "Python wheel size does not match the manifest: $($wheel.file)"
    }
    $actualHash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualHash -ne $wheel.sha256) {
        throw "Python wheel SHA-256 mismatch: $($wheel.file)"
    }
}

Write-Host "Offline prerequisite bundle verified for Windows 11 x64."
Write-Host "Verified prerequisites: $($expected.Count); Python wheels: $(@($manifest.wheelhouse).Count)"
