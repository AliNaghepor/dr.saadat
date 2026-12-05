[CmdletBinding()]
param(
    [string[]]$PytestArgs = @("-q")
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

if (-not (Test-Path ".env.docker")) { throw "Missing .env. Run .\scripts\dev-setup.ps1 first." }

& docker compose up --detach db
if ($LASTEXITCODE -ne 0) { throw "Could not start PostgreSQL." }

$ready = $false
for ($attempt = 1; $attempt -le 30; $attempt++) {
    & docker compose exec --no-TTY db pg_isready -U dr_saadat -d dr_saadat *> $null
    if ($LASTEXITCODE -eq 0) { $ready = $true; break }
    Start-Sleep -Seconds 2
}
if (-not $ready) { throw "PostgreSQL did not become ready. Inspect: docker compose logs db" }

& docker compose run --rm api pytest @PytestArgs
if ($LASTEXITCODE -ne 0) { throw "Backend test suite failed with exit code $LASTEXITCODE." }
Write-Host "Backend tests passed." -ForegroundColor Green
