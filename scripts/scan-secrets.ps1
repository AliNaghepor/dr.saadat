[CmdletBinding()]
param(
    [string]$ImageName
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

$gitleaks = Get-Command gitleaks -ErrorAction SilentlyContinue
if (-not $gitleaks) {
    throw "Gitleaks 8.x is required. Install the official Gitleaks release, then rerun this script."
}
$versionOutput = & $gitleaks.Source version 2>&1
$versionMatch = [regex]::Match("$versionOutput", '(?im)^\s*(?:gitleaks version\s+)?v?(?<version>\d+\.\d+\.\d+)\s*$')
if ($LASTEXITCODE -ne 0 -or -not $versionMatch.Success) {
    throw "Could not verify the installed Gitleaks version."
}
if ([version]$versionMatch.Groups["version"].Value -lt [version]"8.19.0") {
    throw "Gitleaks 8.19.0 or newer is required for the git/dir scan commands."
}

$tempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("dr-saadat-secret-scan-" + [guid]::NewGuid().ToString("N"))
$workingTree = Join-Path $tempRoot "working-tree"
New-Item -ItemType Directory -Path $workingTree -Force | Out-Null

try {
    Write-Host "Scanning all reachable Git history..." -ForegroundColor Cyan
    & $gitleaks.Source git --redact --no-banner --exit-code 1 --log-opts="--all" $repoRoot
    if ($LASTEXITCODE -ne 0) {
        throw "Gitleaks found a secret or could not complete the Git-history scan."
    }

    Write-Host "Preparing tracked and non-ignored working-tree files..." -ForegroundColor Cyan
    $files = @(& git ls-files --cached --others --exclude-standard)
    if ($LASTEXITCODE -ne 0) { throw "Could not enumerate repository files." }
    foreach ($relativePath in $files) {
        if ([string]::IsNullOrWhiteSpace($relativePath)) { continue }
        $sourcePath = Join-Path $repoRoot $relativePath
        if (-not (Test-Path -LiteralPath $sourcePath -PathType Leaf)) { continue }
        $targetPath = Join-Path $workingTree $relativePath
        $targetDirectory = Split-Path -Parent $targetPath
        if (-not (Test-Path -LiteralPath $targetDirectory)) {
            New-Item -ItemType Directory -Path $targetDirectory -Force | Out-Null
        }
        Copy-Item -LiteralPath $sourcePath -Destination $targetPath -Force
    }
    Copy-Item -LiteralPath (Join-Path $repoRoot ".gitleaks.toml") -Destination $workingTree

    Write-Host "Scanning the current tracked/non-ignored working tree..." -ForegroundColor Cyan
    & $gitleaks.Source dir --redact --no-banner --exit-code 1 $workingTree
    if ($LASTEXITCODE -ne 0) {
        throw "Gitleaks found a secret or could not complete the working-tree scan."
    }

    if ($ImageName) {
        $docker = Get-Command docker -ErrorAction SilentlyContinue
        $tar = Get-Command tar -ErrorAction SilentlyContinue
        if (-not $docker -or -not $tar) {
            throw "Docker and tar are required when -ImageName is supplied."
        }

        $imageArchive = Join-Path $tempRoot "image.tar"
        $imageRoot = Join-Path $tempRoot "image"
        New-Item -ItemType Directory -Path $imageRoot -Force | Out-Null
        Write-Host "Exporting image $ImageName for layer inspection..." -ForegroundColor Cyan
        & $docker.Source save --output $imageArchive $ImageName
        if ($LASTEXITCODE -ne 0) { throw "Could not export Docker image $ImageName." }

        & $tar.Source -xf $imageArchive -C $imageRoot
        if ($LASTEXITCODE -ne 0) { throw "Could not unpack the Docker image archive." }

        $gitleaksConfig = Join-Path $repoRoot ".gitleaks.toml"
        Write-Host "Scanning image metadata..." -ForegroundColor Cyan
        & $gitleaks.Source dir --config $gitleaksConfig --redact --no-banner --exit-code 1 $imageRoot
        if ($LASTEXITCODE -ne 0) { throw "Gitleaks found a secret in Docker image metadata." }

        $layers = @(Get-ChildItem -LiteralPath $imageRoot -Filter "layer.tar" -File -Recurse)
        $layerNumber = 0
        foreach ($layer in $layers) {
            $layerNumber++
            $layerRoot = Join-Path $tempRoot ("layer-" + $layerNumber)
            New-Item -ItemType Directory -Path $layerRoot -Force | Out-Null
            & $tar.Source -xf $layer.FullName -C $layerRoot
            if ($LASTEXITCODE -ne 0) { throw "Could not unpack Docker image layer $layerNumber." }
            Write-Host "Scanning Docker image layer $layerNumber..." -ForegroundColor Cyan
            & $gitleaks.Source dir --config $gitleaksConfig --redact --no-banner --exit-code 1 $layerRoot
            if ($LASTEXITCODE -ne 0) { throw "Gitleaks found a secret in Docker image layer $layerNumber." }
        }
    }

    Write-Host "Secret scans passed for reachable Git history and the non-ignored working tree." -ForegroundColor Green
}
finally {
    if (Test-Path -LiteralPath $tempRoot) {
        Remove-Item -LiteralPath $tempRoot -Recurse -Force
    }
}
