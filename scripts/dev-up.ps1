[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

if (-not (Test-Path ".env.docker")) {
    & (Join-Path $PSScriptRoot "dev-setup.ps1")
    if ($LASTEXITCODE -ne 0) { throw "Development setup failed." }
}

& docker compose config --quiet
if ($LASTEXITCODE -ne 0) { throw "Docker Compose configuration is invalid." }

& docker compose up --detach --build db api
if ($LASTEXITCODE -ne 0) { throw "Docker Compose failed to start the development services." }

Write-Host ""
Write-Host "Backend: http://127.0.0.1:8000" -ForegroundColor Green
Write-Host "PostgreSQL: 127.0.0.1:5432 (Docker-managed volume)"
Write-Host "Logs: docker compose logs -f api"
Write-Host "Stop: .\scripts\dev-down.ps1"
Write-Host "No migrations are applied automatically."
