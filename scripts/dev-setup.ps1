[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI was not found. Install Docker Desktop and reopen PowerShell."
}
$dockerVersion = & docker version --format '{{.Server.Version}}' 2>&1
if ($LASTEXITCODE -ne 0) {
    throw "Docker Engine is unavailable. Start Docker Desktop, then rerun this script. $dockerVersion"
}

$envPath = Join-Path $repoRoot ".env.docker"
if (Test-Path $envPath) {
    # Preserve existing local values, but add the new independent backup key
    # introduced with the encrypted-backup feature when it is not configured.
    $existingContent = Get-Content -LiteralPath $envPath -Raw
    $backupKeyMatch = [regex]::Match($existingContent, '(?m)^BACKUP_ENCRYPTION_KEY=(.*)
$templatePath = Join-Path $repoRoot ".env.docker.example"
if (-not (Test-Path $templatePath)) { throw "Missing .env.docker.example." }

$bytes = New-Object byte[] 64
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
$secret = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')

$backupBytes = New-Object byte[] 32
$backupRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $backupRng.GetBytes($backupBytes) } finally { $backupRng.Dispose() }
$backupSecret = [Convert]::ToBase64String($backupBytes).Replace('+', '-').Replace('/', '_')

$content = Get-Content -LiteralPath $templatePath -Raw
$content = $content.Replace("GENERATE_WITH_dev-setup.ps1", $secret)
$content = $content.Replace("GENERATE_BACKUP_ENCRYPTION_KEY", $backupSecret)
[System.IO.File]::WriteAllText($envPath, $content, [System.Text.UTF8Encoding]::new($false))

Write-Host "Created .env.docker with separate random Django-signing and backup-encryption keys." -ForegroundColor Green
Write-Host "The file is git-ignored. Existing .env was not changed. Never reuse either key in production."
)
    if (-not $backupKeyMatch.Success -or
        [string]::IsNullOrWhiteSpace($backupKeyMatch.Groups[1].Value) -or
        $backupKeyMatch.Groups[1].Value -eq "GENERATE_BACKUP_ENCRYPTION_KEY") {
        $backupBytes = New-Object byte[] 32
        $backupRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
        try { $backupRng.GetBytes($backupBytes) } finally { $backupRng.Dispose() }
        $backupSecret = [Convert]::ToBase64String($backupBytes).Replace('+', '-').Replace('/', '_')
        if ($backupKeyMatch.Success) {
            $existingContent = [regex]::Replace(
                $existingContent,
                '(?m)^BACKUP_ENCRYPTION_KEY=.*
$templatePath = Join-Path $repoRoot ".env.docker.example"
if (-not (Test-Path $templatePath)) { throw "Missing .env.docker.example." }

$bytes = New-Object byte[] 64
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
$secret = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')

$backupBytes = New-Object byte[] 32
$backupRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $backupRng.GetBytes($backupBytes) } finally { $backupRng.Dispose() }
$backupSecret = [Convert]::ToBase64String($backupBytes).Replace('+', '-').Replace('/', '_')

$content = Get-Content -LiteralPath $templatePath -Raw
$content = $content.Replace("GENERATE_WITH_dev-setup.ps1", $secret)
$content = $content.Replace("GENERATE_BACKUP_ENCRYPTION_KEY", $backupSecret)
[System.IO.File]::WriteAllText($envPath, $content, [System.Text.UTF8Encoding]::new($false))

Write-Host "Created .env.docker with separate random Django-signing and backup-encryption keys." -ForegroundColor Green
Write-Host "The file is git-ignored. Existing .env was not changed. Never reuse either key in production."
,
                "BACKUP_ENCRYPTION_KEY=$backupSecret"
            )
        }
        else {
            $existingContent = $existingContent.TrimEnd() + [Environment]::NewLine +
                "BACKUP_ENCRYPTION_KEY=$backupSecret" + [Environment]::NewLine
        }
        [System.IO.File]::WriteAllText($envPath, $existingContent, [System.Text.UTF8Encoding]::new($false))
        Write-Host "Preserved .env.docker and added a separate random backup-encryption key." -ForegroundColor Green
    }
    else {
        Write-Host ".env.docker already exists; preserving your Docker configuration and backup key." -ForegroundColor Yellow
    }
    return
}

$templatePath = Join-Path $repoRoot ".env.docker.example"
if (-not (Test-Path $templatePath)) { throw "Missing .env.docker.example." }

$bytes = New-Object byte[] 64
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
$secret = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')

$backupBytes = New-Object byte[] 32
$backupRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
try { $backupRng.GetBytes($backupBytes) } finally { $backupRng.Dispose() }
$backupSecret = [Convert]::ToBase64String($backupBytes).Replace('+', '-').Replace('/', '_')

$content = Get-Content -LiteralPath $templatePath -Raw
$content = $content.Replace("GENERATE_WITH_dev-setup.ps1", $secret)
$content = $content.Replace("GENERATE_BACKUP_ENCRYPTION_KEY", $backupSecret)
[System.IO.File]::WriteAllText($envPath, $content, [System.Text.UTF8Encoding]::new($false))

Write-Host "Created .env.docker with separate random Django-signing and backup-encryption keys." -ForegroundColor Green
Write-Host "The file is git-ignored. Existing .env was not changed. Never reuse either key in production."
