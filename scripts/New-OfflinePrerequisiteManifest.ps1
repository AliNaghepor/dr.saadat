[CmdletBinding()]
param([string]$BundleRoot = "artifacts/offline")
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$root = if ([System.IO.Path]::IsPathRooted($BundleRoot)) { [System.IO.Path]::GetFullPath($BundleRoot) } else { [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $BundleRoot)) }
if (-not (Test-Path -LiteralPath $root -PathType Container)) { throw "Offline bundle directory does not exist: $root" }
$required = @(
    @{ Name = "python"; Version = "3.14.10"; File = "python-3.14.10-amd64.exe"; Source = "https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe" },
    @{ Name = "postgresql"; Version = "18.7"; File = "postgresql-18.7-1-windows-x64-binaries.zip"; Source = "https://get.enterprisedb.com/postgresql/postgresql-18.7-1-windows-x64-binaries.zip" },
    @{ Name = "serviceWrapper"; Version = "2.14.2"; File = "WinSW-x64.exe"; Source = "https://github.com/winsw/winsw/releases/download/v2.14.2/WinSW-x64.exe" },
    @{ Name = "vcRuntime"; Version = "14.52.37029.0"; File = "vc_redist.x64.exe"; Source = "https://aka.ms/vc14/vc_redist.x64.exe" }
)
$assets = @{}
foreach ($item in $required) {
    $path = Join-Path $root $item.File
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { throw "Required offline prerequisite is missing: $($item.File)" }
    $file = Get-Item -LiteralPath $path
    if ($file.Length -le 0) { throw "Required offline prerequisite is empty: $($item.File)" }
    $hash = (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()
    $assets[$item.Name] = [ordered]@{ version = $item.Version; file = $item.File; source = $item.Source; sizeBytes = $file.Length; sha256 = $hash }
}
$wheelhouse = Join-Path $root "wheelhouse"
if (-not (Test-Path -LiteralPath $wheelhouse -PathType Container)) { throw "Offline Python wheelhouse is missing: $wheelhouse" }
$wheels = @(Get-ChildItem -LiteralPath $wheelhouse -File -Filter "*.whl" | Sort-Object Name)
if ($wheels.Count -lt 2) { throw "Offline Python wheelhouse must include backend runtime dependencies and the backend application wheel." }
$backendWheels = @($wheels | Where-Object { $_.Name -match '^dr_saadat_backend-0\.1\.1-[A-Za-z0-9_.-]+\.whl    foreach ($wheel in $wheels) {
        [ordered]@{ file = "wheelhouse/$($wheel.Name)"; sizeBytes = $wheel.Length; sha256 = (Get-FileHash -LiteralPath $wheel.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
    }
)
$manifest = [ordered]@{ schemaVersion = 1; target = "windows-11-x64"; generatedAtUtc = [DateTime]::UtcNow.ToString("o"); assets = $assets; wheelhouse = $wheelEntries }
$manifestPath = Join-Path $root "offline-prerequisites.manifest.json"
$manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $manifestPath -Encoding utf8
Write-Host "Offline prerequisite manifest created: $manifestPath"
Write-Host "Prerequisites: $($required.Count); Python wheels: $($wheels.Count)"
 })
if ($backendWheels.Count -ne 1) {
    throw "Offline wheelhouse must contain exactly one dr-saadat-backend 0.1.1 application wheel. Rebuild the backend wheel from this checkout."
}
$wheelEntries = @(
    foreach ($wheel in $wheels) {
        [ordered]@{ file = "wheelhouse/$($wheel.Name)"; sizeBytes = $wheel.Length; sha256 = (Get-FileHash -LiteralPath $wheel.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
    }
)
$manifest = [ordered]@{ schemaVersion = 1; target = "windows-11-x64"; generatedAtUtc = [DateTime]::UtcNow.ToString("o"); assets = $assets; wheelhouse = $wheelEntries }
$manifestPath = Join-Path $root "offline-prerequisites.manifest.json"
$manifest | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $manifestPath -Encoding utf8
Write-Host "Offline prerequisite manifest created: $manifestPath"
Write-Host "Prerequisites: $($required.Count); Python wheels: $($wheels.Count)"
