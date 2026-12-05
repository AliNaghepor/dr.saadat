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
    if ($check.Name -eq "OpenAPI validation") {
        # drf-spectacular can report schema errors while still returning exit code 0.
        # Capture its summary and fail closed unless it explicitly reports zero errors.
        # PowerShell may promote native stderr (Docker progress output) to terminating
        # NativeCommandError records when ErrorActionPreference is Stop.
        $previousErrorActionPreference = $ErrorActionPreference
        try {
            $ErrorActionPreference = "Continue"
            $checkOutput = & docker compose --progress quiet run --rm api @commandArgs 2>&1
            $checkExitCode = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $previousErrorActionPreference
        }
        $checkOutput | ForEach-Object { Write-Host $_ }

        if ($checkExitCode -ne 0) {
            throw "$($check.Name) failed with exit code $checkExitCode."
        }

        $summary = ($checkOutput | ForEach-Object { "$_" }) -join "`n"
        $errorMatch = [regex]::Match($summary, '(?m)^\s*Errors:\s*(\d+)')
        if (-not $errorMatch.Success) {
            throw "$($check.Name) did not emit an error summary; refusing to treat it as successful."
        }
        if ([int]$errorMatch.Groups[1].Value -gt 0) {
            throw "$($check.Name) reported $($errorMatch.Groups[1].Value) schema errors."
        }
    }
    else {
        & docker compose run --rm api @commandArgs
        if ($LASTEXITCODE -ne 0) { throw "$($check.Name) failed with exit code $LASTEXITCODE." }
    }
}
Write-Host "`nAll static/backend configuration checks passed." -ForegroundColor Green
Write-Host "Run .\scripts\test-backend.ps1 for the PostgreSQL-backed test suite."
