[CmdletBinding()]
param([string]$BundleRoot = "artifacts/offline")

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$root = if ([System.IO.Path]::IsPathRooted($BundleRoot)) {
    [System.IO.Path]::GetFullPath($BundleRoot)
} else {
    [System.IO.Path]::GetFullPath((Join-Path (Get-Location) $BundleRoot))
}

# The build host only needs a compatible Python 3.14 interpreter.
# The exact 3.14.10 installer below is the runtime shipped to target machines.
$pythonLauncher = Get-Command "py.exe" -ErrorAction SilentlyContinue
if (-not $pythonLauncher) {
    throw "A connected build machine with Python 3.14.x and the Windows py launcher is required."
}
$pythonVersion = & py -3.14 -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
if ($LASTEXITCODE -ne 0 -or $pythonVersion -notmatch '^3\.14\.\d+
$null = New-Item -ItemType Directory -Path $root -Force
$stagingRoot = Join-Path $root (".staging-" + [guid]::NewGuid().ToString("N"))
$stagingWheelhouse = Join-Path $stagingRoot "wheelhouse"
$buildVenv = Join-Path $stagingRoot "build-venv"
$backupRoot = Join-Path $stagingRoot "previous"
$promoted = [System.Collections.Generic.List[string]]::new()

try {
    $null = New-Item -ItemType Directory -Path $stagingWheelhouse -Force
    $assets = @(
        @{ Name = "python-3.14.10-amd64.exe"; Uri = "https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe"; Sha256 = "92480239264744fe0386a1bd8275786fefa126e3129e56a68e22b52c73329965" },
        @{ Name = "WinSW-x64.exe"; Uri = "https://github.com/winsw/winsw/releases/download/v2.14.2/WinSW-x64.exe"; Sha256 = "77bc980a0ad882ada588d7682ad4281fcdf4a540e6dd599e35d3a28d1f622448" },
        @{ Name = "vc_redist.x64.exe"; Uri = "https://aka.ms/vc14/vc_redist.x64.exe"; Sha256 = ""; FileVersion = "14.52.37029.0"; Signer = "Microsoft Corporation" }
    )

    foreach ($asset in $assets) {
        $destination = Join-Path $stagingRoot $asset.Name
        Write-Host "Downloading $($asset.Name) into staging."
        Invoke-WebRequest -Uri $asset.Uri -OutFile $destination
        $actual = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($asset.Sha256 -and $actual -ne $asset.Sha256) {
            throw "Trusted SHA-256 mismatch for $($asset.Name). Expected $($asset.Sha256), got $actual."
        }
        if ($asset.Signer) {
            $signature = Get-AuthenticodeSignature -FilePath $destination
            if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch [regex]::Escape($asset.Signer)) {
                throw "$($asset.Name) Authenticode signature is invalid or is not issued to $($asset.Signer)."
            }
        }
        if ($asset.FileVersion) {
            $fileVersion = (Get-Item -LiteralPath $destination).VersionInfo.FileVersion
            if ($fileVersion -ne $asset.FileVersion) {
                throw "$($asset.Name) must be version $($asset.FileVersion); found '$fileVersion'."
            }
        }
    }

    $pythonSignature = Get-AuthenticodeSignature -FilePath (Join-Path $stagingRoot "python-3.14.10-amd64.exe")
    if ($pythonSignature.Status -ne "Valid" -or $pythonSignature.SignerCertificate.Subject -notmatch "Python Software Foundation") {
        throw "Python installer Authenticode signature is not valid or is not issued to the Python Software Foundation."
    }

    $postgresName = "postgresql-18.7-1-windows-x64-binaries.zip"
    $postgresUri = "https://get.enterprisedb.com/postgresql/$postgresName"
    $postgresPath = Join-Path $stagingRoot $postgresName
    $checksumPath = "$postgresPath.sha256"
    Write-Host "Downloading $postgresName into staging."
    Invoke-WebRequest -Uri $postgresUri -OutFile $postgresPath
    Invoke-WebRequest -Uri "$postgresUri.sha256" -OutFile $checksumPath
    $checksumText = Get-Content -LiteralPath $checksumPath -Raw
    $checksumMatch = [regex]::Match($checksumText, '(?i)\b([a-f0-9]{64})\b')
    if (-not $checksumMatch.Success) {
        throw "EDB checksum sidecar does not contain a SHA-256 digest."
    }
    $expectedPostgresHash = $checksumMatch.Groups[1].Value.ToLowerInvariant()
    $actualPostgresHash = (Get-FileHash -LiteralPath $postgresPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualPostgresHash -ne $expectedPostgresHash) {
        throw "PostgreSQL archive checksum mismatch. Expected $expectedPostgresHash, got $actualPostgresHash."
    }

    Write-Host "Creating an isolated Python build environment."
    & py -3.14 -m venv $buildVenv
    if ($LASTEXITCODE -ne 0) { throw "Creating the isolated Python build environment failed." }
    $buildPython = Join-Path $buildVenv "Scripts\python.exe"

    & $buildPython -m pip install "setuptools>=75,<90"
    if ($LASTEXITCODE -ne 0) { throw "Installing the setuptools build range into the isolated environment failed." }

    Write-Host "Downloading pinned backend runtime dependencies into the staging wheelhouse."
    & $buildPython -m pip download --only-binary=:all: --dest $stagingWheelhouse --requirement (Join-Path $PSScriptRoot "offline-runtime-requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "pip download failed; staged offline wheelhouse is incomplete." }

    Write-Host "Building the backend application wheel into the staging wheelhouse."
    & $buildPython -m pip wheel --no-deps --no-build-isolation --wheel-dir $stagingWheelhouse (Split-Path -Parent $PSScriptRoot)
    if ($LASTEXITCODE -ne 0) { throw "Building the backend wheel failed." }

    $stagedWheels = @(Get-ChildItem -LiteralPath $stagingWheelhouse -File -Filter "*.whl")
    if ($stagedWheels.Count -lt 2) {
        throw "Staged wheelhouse must contain the backend application wheel and runtime dependencies."
    }

    # Promote only after every upstream asset and wheel has passed validation.
    # Preserve the previous bundle so a failed promotion can be rolled back.
    $null = New-Item -ItemType Directory -Path $backupRoot -Force
    $promotionTargets = @($assets | ForEach-Object { $_.Name }) + @($postgresName, "wheelhouse")
    foreach ($name in $promotionTargets) {
        $destination = Join-Path $root $name
        $staged = if ($name -eq "wheelhouse") { $stagingWheelhouse } else { Join-Path $stagingRoot $name }
        $backup = Join-Path $backupRoot $name

        if (Test-Path -LiteralPath $destination) {
            Move-Item -LiteralPath $destination -Destination $backup
        }
        try {
            Move-Item -LiteralPath $staged -Destination $destination
            $promoted.Add($name)
        } catch {
            if (Test-Path -LiteralPath $backup) {
                Move-Item -LiteralPath $backup -Destination $destination
            }
            throw
        }
    }

    $manifestPath = Join-Path $root "offline-prerequisites.manifest.json"
    if (Test-Path -LiteralPath $manifestPath) {
        Remove-Item -LiteralPath $manifestPath -Force
    }
    Write-Host "All offline prerequisites and Python wheels are present and verified."
    Write-Host ('Next: .\scripts\New-OfflinePrerequisiteManifest.ps1 -BundleRoot "' + $root + '"')
} catch {
    $rollbackNames = $promoted.ToArray()
    [array]::Reverse($rollbackNames)
    foreach ($name in $rollbackNames) {
        $destination = Join-Path $root $name
        $backup = Join-Path $backupRoot $name
        if (Test-Path -LiteralPath $destination) {
            Remove-Item -LiteralPath $destination -Recurse -Force
        }
        if (Test-Path -LiteralPath $backup) {
            Move-Item -LiteralPath $backup -Destination $destination
        }
    }
    throw
} finally {
    if (Test-Path -LiteralPath $stagingRoot) {
        Remove-Item -LiteralPath $stagingRoot -Recurse -Force
    }
}
) {
    throw "A Python 3.14.x interpreter is required on the connected build machine; found '$($pythonVersion.Trim())'."
}

$null = New-Item -ItemType Directory -Path $root -Force
$stagingRoot = Join-Path $root (".staging-" + [guid]::NewGuid().ToString("N"))
$stagingWheelhouse = Join-Path $stagingRoot "wheelhouse"
$buildVenv = Join-Path $stagingRoot "build-venv"
$backupRoot = Join-Path $stagingRoot "previous"
$promoted = [System.Collections.Generic.List[string]]::new()

try {
    $null = New-Item -ItemType Directory -Path $stagingWheelhouse -Force
    $assets = @(
        @{ Name = "python-3.14.10-amd64.exe"; Uri = "https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.exe"; Sha256 = "92480239264744fe0386a1bd8275786fefa126e3129e56a68e22b52c73329965" },
        @{ Name = "WinSW-x64.exe"; Uri = "https://github.com/winsw/winsw/releases/download/v2.14.2/WinSW-x64.exe"; Sha256 = "77bc980a0ad882ada588d7682ad4281fcdf4a540e6dd599e35d3a28d1f622448" },
        @{ Name = "vc_redist.x64.exe"; Uri = "https://aka.ms/vc14/vc_redist.x64.exe"; Sha256 = ""; FileVersion = "14.52.37029.0"; Signer = "Microsoft Corporation" }
    )

    foreach ($asset in $assets) {
        $destination = Join-Path $stagingRoot $asset.Name
        Write-Host "Downloading $($asset.Name) into staging."
        Invoke-WebRequest -Uri $asset.Uri -OutFile $destination
        $actual = (Get-FileHash -LiteralPath $destination -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($asset.Sha256 -and $actual -ne $asset.Sha256) {
            throw "Trusted SHA-256 mismatch for $($asset.Name). Expected $($asset.Sha256), got $actual."
        }
        if ($asset.Signer) {
            $signature = Get-AuthenticodeSignature -FilePath $destination
            if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch [regex]::Escape($asset.Signer)) {
                throw "$($asset.Name) Authenticode signature is invalid or is not issued to $($asset.Signer)."
            }
        }
        if ($asset.FileVersion) {
            $fileVersion = (Get-Item -LiteralPath $destination).VersionInfo.FileVersion
            if ($fileVersion -ne $asset.FileVersion) {
                throw "$($asset.Name) must be version $($asset.FileVersion); found '$fileVersion'."
            }
        }
    }

    $pythonSignature = Get-AuthenticodeSignature -FilePath (Join-Path $stagingRoot "python-3.14.10-amd64.exe")
    if ($pythonSignature.Status -ne "Valid" -or $pythonSignature.SignerCertificate.Subject -notmatch "Python Software Foundation") {
        throw "Python installer Authenticode signature is not valid or is not issued to the Python Software Foundation."
    }

    $postgresName = "postgresql-18.7-1-windows-x64-binaries.zip"
    $postgresUri = "https://get.enterprisedb.com/postgresql/$postgresName"
    $postgresPath = Join-Path $stagingRoot $postgresName
    $checksumPath = "$postgresPath.sha256"
    Write-Host "Downloading $postgresName into staging."
    Invoke-WebRequest -Uri $postgresUri -OutFile $postgresPath
    Invoke-WebRequest -Uri "$postgresUri.sha256" -OutFile $checksumPath
    $checksumText = Get-Content -LiteralPath $checksumPath -Raw
    $checksumMatch = [regex]::Match($checksumText, '(?i)\b([a-f0-9]{64})\b')
    if (-not $checksumMatch.Success) {
        throw "EDB checksum sidecar does not contain a SHA-256 digest."
    }
    $expectedPostgresHash = $checksumMatch.Groups[1].Value.ToLowerInvariant()
    $actualPostgresHash = (Get-FileHash -LiteralPath $postgresPath -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actualPostgresHash -ne $expectedPostgresHash) {
        throw "PostgreSQL archive checksum mismatch. Expected $expectedPostgresHash, got $actualPostgresHash."
    }

    Write-Host "Creating an isolated Python build environment."
    & py -3.14 -m venv $buildVenv
    if ($LASTEXITCODE -ne 0) { throw "Creating the isolated Python build environment failed." }
    $buildPython = Join-Path $buildVenv "Scripts\python.exe"

    & $buildPython -m pip install "setuptools>=75,<90"
    if ($LASTEXITCODE -ne 0) { throw "Installing the setuptools build range into the isolated environment failed." }

    Write-Host "Downloading pinned backend runtime dependencies into the staging wheelhouse."
    & $buildPython -m pip download --only-binary=:all: --dest $stagingWheelhouse --requirement (Join-Path $PSScriptRoot "offline-runtime-requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "pip download failed; staged offline wheelhouse is incomplete." }

    Write-Host "Building the backend application wheel into the staging wheelhouse."
    & $buildPython -m pip wheel --no-deps --no-build-isolation --wheel-dir $stagingWheelhouse (Split-Path -Parent $PSScriptRoot)
    if ($LASTEXITCODE -ne 0) { throw "Building the backend wheel failed." }

    $stagedWheels = @(Get-ChildItem -LiteralPath $stagingWheelhouse -File -Filter "*.whl")
    if ($stagedWheels.Count -lt 2) {
        throw "Staged wheelhouse must contain the backend application wheel and runtime dependencies."
    }

    # Promote only after every upstream asset and wheel has passed validation.
    # Preserve the previous bundle so a failed promotion can be rolled back.
    $null = New-Item -ItemType Directory -Path $backupRoot -Force
    $promotionTargets = @($assets | ForEach-Object { $_.Name }) + @($postgresName, "wheelhouse")
    foreach ($name in $promotionTargets) {
        $destination = Join-Path $root $name
        $staged = if ($name -eq "wheelhouse") { $stagingWheelhouse } else { Join-Path $stagingRoot $name }
        $backup = Join-Path $backupRoot $name

        if (Test-Path -LiteralPath $destination) {
            Move-Item -LiteralPath $destination -Destination $backup
        }
        try {
            Move-Item -LiteralPath $staged -Destination $destination
            $promoted.Add($name)
        } catch {
            if (Test-Path -LiteralPath $backup) {
                Move-Item -LiteralPath $backup -Destination $destination
            }
            throw
        }
    }

    $manifestPath = Join-Path $root "offline-prerequisites.manifest.json"
    if (Test-Path -LiteralPath $manifestPath) {
        Remove-Item -LiteralPath $manifestPath -Force
    }
    Write-Host "All offline prerequisites and Python wheels are present and verified."
    Write-Host ('Next: .\scripts\New-OfflinePrerequisiteManifest.ps1 -BundleRoot "' + $root + '"')
} catch {
    $rollbackNames = $promoted.ToArray()
    [array]::Reverse($rollbackNames)
    foreach ($name in $rollbackNames) {
        $destination = Join-Path $root $name
        $backup = Join-Path $backupRoot $name
        if (Test-Path -LiteralPath $destination) {
            Remove-Item -LiteralPath $destination -Recurse -Force
        }
        if (Test-Path -LiteralPath $backup) {
            Move-Item -LiteralPath $backup -Destination $destination
        }
    }
    throw
} finally {
    if (Test-Path -LiteralPath $stagingRoot) {
        Remove-Item -LiteralPath $stagingRoot -Recurse -Force
    }
}
