[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

if (-not (Test-Path ".env.docker")) { throw "Missing .env. Run .\scripts\dev-setup.ps1 first." }

$checks = @(
    @{ Name = "Ruff lint"; Args = @("ruff", "check", ".") },
    @{ Name = "Ruff format"; Args = @("ruff", "format", "--check", ".") },
    @{ Name = "Mypy"; Args = @("mypy", "dr_saadat") },
    @{ Name = "Django check"; Args = @("python", "manage.py", "check") },
    @{ Name = "OpenAPI validation"; Args = @("python", "manage.py", "spectacular", "--validate", "--file", "/tmp/dr-saadat-openapi.yml") },
    @{ Name = "Migration drift"; Args = @("python", "manage.py", "makemigrations", "--check", "--dry-run") }
)

foreach ($check in $checks) {
    Write-Host "`n=== $($check.Name) ===" -ForegroundColor Cyan
    $commandArgs = $check.Args
    & docker compose run --rm api @commandArgs
    if ($LASTEXITCODE -ne 0) { throw "$($check.Name) failed with exit code $LASTEXITCODE." }
}
Write-Host "`nAll static/backend configuration checks passed." -ForegroundColor Green
Write-Host "Run .\scripts\test-backend.ps1 for the PostgreSQL-backed test suite."
