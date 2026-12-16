[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

function New-RandomUrlSafeBase64 {
    param(
        [Parameter(Mandatory = $true)]
        [ValidateRange(1, 1024)]
        [int]$ByteCount
    )

    $bytes = New-Object byte[] $ByteCount
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
    }
    finally {
        $rng.Dispose()
    }

    return [Convert]::ToBase64String($bytes).Replace('+', '-').Replace('/', '_')
}

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI was not found. Install Docker Desktop and reopen PowerShell."
}
$dockerVersion = & docker version --format '{{.Server.Version}}' 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "Docker Engine is unavailable. Start Docker Desktop, then rerun this script. $dockerVersion"
}

$envPath = Join-Path $repoRoot ".env.docker"
if (Test-Path $envPath) {
    # Preserve every existing local setting. Add a backup key only when absent,
    # empty, or still set to the template placeholder.
    $lines = [System.IO.File]::ReadAllLines($envPath)
    $backupKeyIndex = -1
    $backupKeyValue = ""

    for ($index = 0; $index -lt $lines.Length; $index++) {
        $prefix = "BACKUP_ENCRYPTION_KEY="
        if ($lines[$index].StartsWith($prefix, [System.StringComparison]::Ordinal)) {
            $backupKeyIndex = $index
            $backupKeyValue = $lines[$index].Substring($prefix.Length)
            break
        }
    }

    if ([string]::IsNullOrWhiteSpace($backupKeyValue) -or
        $backupKeyValue -eq "GENERATE_BACKUP_ENCRYPTION_KEY") {
        $backupSecret = New-RandomUrlSafeBase64 -ByteCount 32
        $backupLine = "BACKUP_ENCRYPTION_KEY=$backupSecret"

        if ($backupKeyIndex -ge 0) {
            $lines[$backupKeyIndex] = $backupLine
        }
        else {
            $lines = @($lines) + @($backupLine)
        }

        $updatedContent = [string]::Join([Environment]::NewLine, $lines) + [Environment]::NewLine
        [System.IO.File]::WriteAllText(
            $envPath,
            $updatedContent,
            [System.Text.UTF8Encoding]::new($false)
        )
        Write-Host "Preserved .env.docker and added a separate random backup-encryption key." -ForegroundColor Green
    }
    else {
        Write-Host ".env.docker already exists; preserving your Docker configuration and backup key." -ForegroundColor Yellow
    }
    return
}

$templatePath = Join-Path $repoRoot ".env.docker.example"
if (-not (Test-Path $templatePath)) {
    throw "Missing .env.docker.example."
}

$signingSecret = (New-RandomUrlSafeBase64 -ByteCount 64).TrimEnd('=')
$backupSecret = New-RandomUrlSafeBase64 -ByteCount 32

$content = Get-Content -LiteralPath $templatePath -Raw
$content = $content.Replace("GENERATE_WITH_dev-setup.ps1", $signingSecret)
$content = $content.Replace("GENERATE_BACKUP_ENCRYPTION_KEY", $backupSecret)
[System.IO.File]::WriteAllText(
    $envPath,
    $content,
    [System.Text.UTF8Encoding]::new($false)
)

Write-Host "Created .env.docker with separate random Django-signing and backup-encryption keys." -ForegroundColor Green
Write-Host "The file is git-ignored. Existing .env was not changed. Never reuse either key in production."
