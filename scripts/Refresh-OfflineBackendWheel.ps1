[CmdletBinding()]
param([string]$BundleRoot = "artifacts/offline")

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$repoRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
$bundleFull = if ([IO.Path]::IsPathRooted($BundleRoot)) {
    [IO.Path]::GetFullPath($BundleRoot)
} else {
    [IO.Path]::GetFullPath((Join-Path $repoRoot $BundleRoot))
}
$wheelhouse = Join-Path $bundleFull "wheelhouse"
$manifestPath = Join-Path $bundleFull "offline-prerequisites.manifest.json"

if (-not (Test-Path -LiteralPath $wheelhouse -PathType Container)) {
    throw "Existing offline wheelhouse is missing: $wheelhouse"
}
if (-not (Test-Path -LiteralPath $manifestPath -PathType Leaf)) {
    throw "Existing offline prerequisite manifest is missing: $manifestPath"
}

$pythonLauncher = Get-Command "py.exe" -ErrorAction SilentlyContinue
if (-not $pythonLauncher) {
    throw "The Python 3.14 Windows launcher is required to refresh the backend wheel."
}
$pythonVersion = & py -3.14 -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
if ($LASTEXITCODE -ne 0 -or $pythonVersion -notmatch '^3\.14\.\d+$') {
    throw "Python 3.14.x is required to refresh the backend wheel; found '$($pythonVersion.Trim())'."
}

$tempRoot = Join-Path ([IO.Path]::GetTempPath()) ("saadat-backend-wheel-" + [Guid]::NewGuid().ToString("N"))
$buildVenv = Join-Path $tempRoot "build-venv"
$stagedWheelhouse = Join-Path $tempRoot "wheelhouse"
$backupWheelhouse = Join-Path $tempRoot "previous-wheelhouse"
$manifestBackup = Join-Path $tempRoot "offline-prerequisites.manifest.json"
$manifestBackedUp = $false

try {
    $null = New-Item -ItemType Directory -Path $stagedWheelhouse -Force
    $null = New-Item -ItemType Directory -Path $backupWheelhouse -Force

    & py -3.14 -m venv $buildVenv
    if ($LASTEXITCODE -ne 0) { throw "Creating the isolated backend wheel build environment failed." }
    $buildPython = Join-Path $buildVenv "Scripts\python.exe"

    & $buildPython -m pip install "setuptools>=75,<90"
    if ($LASTEXITCODE -ne 0) { throw "Installing the backend wheel build tooling failed." }

    Push-Location $repoRoot
    try {
        & $buildPython -m pip wheel --no-deps --no-build-isolation --wheel-dir $stagedWheelhouse $repoRoot
        if ($LASTEXITCODE -ne 0) { throw "Building the current backend application wheel failed." }
    } finally {
        Pop-Location
    }

    $newWheels = @(Get-ChildItem -LiteralPath $stagedWheelhouse -File -Filter "dr_saadat_backend-0.1.1-*.whl")
    if ($newWheels.Count -ne 1) {
        throw "The current source must produce exactly one dr-saadat-backend 0.1.1 wheel."
    }

    Copy-Item -LiteralPath $manifestPath -Destination $manifestBackup
    $manifestBackedUp = $true

    $oldWheels = @(Get-ChildItem -LiteralPath $wheelhouse -File -Filter "dr_saadat_backend-*.whl")
    foreach ($oldWheel in $oldWheels) {
        Move-Item -LiteralPath $oldWheel.FullName -Destination $backupWheelhouse
    }

    try {
        Copy-Item -LiteralPath $newWheels[0].FullName -Destination $wheelhouse
        & (Join-Path $PSScriptRoot "New-OfflinePrerequisiteManifest.ps1") -BundleRoot $bundleFull
        & (Join-Path $PSScriptRoot "Test-OfflinePrerequisiteBundle.ps1") -BundleRoot $bundleFull
    } catch {
        Get-ChildItem -LiteralPath $wheelhouse -File -Filter "dr_saadat_backend-*.whl" |
            Remove-Item -Force
        Get-ChildItem -LiteralPath $backupWheelhouse -File -Filter "*.whl" |
            Move-Item -Destination $wheelhouse
        if ($manifestBackedUp) {
            Copy-Item -LiteralPath $manifestBackup -Destination $manifestPath -Force
        }
        throw
    }

    Write-Host "PASS: offline backend wheel refreshed from the current source; prerequisite assets and dependency wheels were preserved."
} finally {
    if (Test-Path -LiteralPath $tempRoot) {
        Remove-Item -LiteralPath $tempRoot -Recurse -Force
    }
}
