[CmdletBinding()]
param([string]$BundleRoot = "artifacts/offline")
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$root = if ([System.IO.Path]::IsPathRooted($BundleRoot)) { [System.IO.Path]::GetFullPath($BundleRoot) } else { [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $BundleRoot)) }
$wheelhouse = Join-Path $root "wheelhouse"
$null = New-Item -ItemType Directory -Path $wheelhouse -Force
Get-ChildItem -LiteralPath $wheelhouse -File -Filter "*.whl" | Remove-Item -Force
$assets = @(
    @{ Name = "python-3.14.10-amd64.exe"; Uri = "https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe"; Sha256 = "92480239264744fe0386a1bd8275786fefa126e3129e56a68e22b52c73329965" },
    @{ Name = "WinSW-x64.exe"; Uri = "https://github.com/winsw/winsw/releases/download/v2.14.2/WinSW-x64.exe"; Sha256 = "77bc980a0ad882ada588d7682ad4281fcdf4a540e6dd599e35d3a28d1f622448" }
)
foreach ($asset in $assets) {
    $destination = Join-Path $root $asset.Name
    if (-not (Test-Path -LiteralPath $destination -PathType Leaf)) {
        Write-Host "Downloading $($asset.Name)"
        Invoke-WebRequest -Uri $asset.Uri -OutFile $destination
    }
    $actual = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $asset.Sha256) { throw "Trusted SHA-256 mismatch for $($asset.Name). Expected $($asset.Sha256), got $actual." }
}
$postgresName = "postgresql-18.7-1-windows-x64-binaries.zip"
$postgresUri = "https://get.enterprisedb.com/postgresql/$postgresName"
$postgresPath = Join-Path $root $postgresName
$checksumPath = "$postgresPath.sha256"
if (-not (Test-Path -LiteralPath $postgresPath -PathType Leaf)) {
    Write-Host "Downloading $postgresName"
    Invoke-WebRequest -Uri $postgresUri -OutFile $postgresPath
}
if (-not (Test-Path -LiteralPath $checksumPath -PathType Leaf)) {
    Write-Host "Downloading official EDB checksum sidecar"
    Invoke-WebRequest -Uri "$postgresUri.sha256" -OutFile $checksumPath
}
$checksumText = Get-Content -LiteralPath $checksumPath -Raw
$checksumMatch = [regex]::Match($checksumText, '(?i)\b([a-f0-9]{64})\b')
if (-not $checksumMatch.Success) { throw "EDB checksum sidecar does not contain a SHA-256 digest." }
$expectedPostgresHash = $checksumMatch.Groups[1].Value.ToLowerInvariant()
$actualPostgresHash = (Get-FileHash -LiteralPath $postgresPath -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualPostgresHash -ne $expectedPostgresHash) { throw "PostgreSQL archive checksum mismatch. Expected $expectedPostgresHash, got $actualPostgresHash." }
if (-not (Get-Command "py.exe" -ErrorAction SilentlyContinue)) { throw "A connected build machine with Python 3.14.10 and the Windows py launcher is required to prepare the wheelhouse." }
$pythonVersion = & py -3.14 -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
if ($LASTEXITCODE -ne 0 -or $pythonVersion.Trim() -ne "3.14.10") { throw "Python 3.14.10 is required on the connected build machine; found '$($pythonVersion.Trim())'." }
Write-Host "Downloading pinned backend runtime dependencies into the offline wheelhouse."
& py -3.14 -m pip download --only-binary=:all: --dest $wheelhouse --requirement (Join-Path $PSScriptRoot "offline-runtime-requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip download failed; offline wheelhouse is incomplete." }
Write-Host "Preparing backend application wheel."
& py -3.14 -m pip install "setuptools>=75,<90"
if ($LASTEXITCODE -ne 0) { throw "Installing the setuptools build range failed." }
& py -3.14 -m pip wheel --no-deps --no-build-isolation --wheel-dir $wheelhouse (Split-Path -Parent $PSScriptRoot)
if ($LASTEXITCODE -ne 0) { throw "Building the backend wheel failed." }
$pythonSignature = Get-AuthenticodeSignature -FilePath (Join-Path $root "python-3.14.10-amd64.exe")
if ($pythonSignature.Status -ne "Valid" -or $pythonSignature.SignerCertificate.Subject -notmatch "Python Software Foundation") { throw "Python installer Authenticode signature is not valid or is not issued to the Python Software Foundation." }
Write-Host "All offline prerequisites and Python wheels are present and verified."
Write-Host ('Next: .\scripts\New-OfflinePrerequisiteManifest.ps1 -BundleRoot "' + $root + '"')
