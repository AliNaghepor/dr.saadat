[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

& docker compose down
if ($LASTEXITCODE -ne 0) { throw "Docker Compose could not stop the development services." }
Write-Host "Containers stopped. Database and document volumes were preserved." -ForegroundColor Green
