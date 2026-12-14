[CmdletBinding()]
param([string]$PostgresBin = "", [switch]$SeedUiReview, [switch]$LaunchUiReview)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $repoRoot
if ($LaunchUiReview) { $SeedUiReview = $true }
$reviewApiPort = 15318
$reviewWebPort = 15317
if ($LaunchUiReview) {
    foreach ($reviewPort in @($reviewApiPort, $reviewWebPort)) {
        $probe = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, $reviewPort)
        try { $probe.Start() } finally { $probe.Stop() }
    }
    if (-not (Test-Path -LiteralPath (Join-Path $repoRoot 'frontend/node_modules/vite/bin/vite.js') -PathType Leaf)) {
        throw 'Frontend dependencies missing; run npm ci in frontend first.'
    }
    $null = Get-Command node.exe -ErrorAction Stop
}

function Assert-Native([string]$Step) {
    if ($LASTEXITCODE -ne 0) { throw "$Step failed (exit $LASTEXITCODE)." }
}
function New-TestSecret([int]$Size) {
    $bytes = New-Object byte[] $Size
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($bytes)
}

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if ($principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw 'Run this test runner in ordinary, non-elevated PowerShell.'
}
& py -3.14 -c "import django, rest_framework, psycopg, pytest, pytest_django, waitress, persiantools, cryptography, drf_spectacular"
Assert-Native 'Python development dependencies'
if (-not $PostgresBin) {
    $installedRuntime = Join-Path $env:ProgramFiles 'SaadatClinic\runtime\postgresql'
    $standardRuntime = Join-Path $env:ProgramFiles 'PostgreSQL'
    $testRuntimes = @(Get-ChildItem -LiteralPath $env:LOCALAPPDATA -Directory -Filter 'DR-Postgres-Test-*' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | ForEach-Object { $_.FullName })
    foreach ($candidate in @($testRuntimes + @($standardRuntime, $installedRuntime))) {
        try {
            if (-not (Test-Path -LiteralPath $candidate -ErrorAction Stop)) { continue }
            $found = Get-ChildItem -LiteralPath $candidate -Filter pg_ctl.exe -File -Recurse -ErrorAction SilentlyContinue | Where-Object {
                $bin = $_.Directory.FullName
                $missing = @('initdb.exe','pg_ctl.exe','postgres.exe','psql.exe','pg_dump.exe','pg_restore.exe') | Where-Object {
                    -not (Test-Path -LiteralPath (Join-Path $bin $_) -PathType Leaf -ErrorAction SilentlyContinue)
                }
                -not $missing
            } | Select-Object -First 1
            if ($found) { $PostgresBin = $found.Directory.FullName; break }
        } catch {
            Write-Warning "Skipping inaccessible PostgreSQL runtime: $candidate"
        }
    }
}
if (-not $PostgresBin) { throw 'PostgreSQL binaries not found; supply -PostgresBin with the bin directory.' }
$PostgresBin = (Resolve-Path -LiteralPath $PostgresBin).Path
foreach ($binary in @('initdb.exe','pg_ctl.exe','postgres.exe','psql.exe','pg_dump.exe','pg_restore.exe')) {
    if (-not (Test-Path -LiteralPath (Join-Path $PostgresBin $binary) -PathType Leaf)) {
        throw "Missing PostgreSQL binary: $binary"
    }
}

# Preserve all relevant process-level environment variables and restore them on exit.
# No machine/user environment settings, services, production credentials or data are changed.
$pattern = '^(PG|DR_LICENSE_|DR_INITIAL_SETUP_|DJANGO_|BACKUP_|DOCUMENT_|CLAMD_|APPOINTMENT_CALENDAR_|VITE_)|^(DATABASE_URL|TEST_DATABASE_URL|PATH|SAADAT_UI_REVIEW_CONFIRM|SAADAT_UI_REVIEW_PASSWORD)$'
$saved = @{}
Get-ChildItem Env: | Where-Object { $_.Name -match $pattern } | ForEach-Object { $saved[$_.Name] = $_.Value }
$root = Join-Path $env:LOCALAPPDATA ('Saadat-Settings-Test-' + [Guid]::NewGuid().ToString('N'))
$null = New-Item -ItemType Directory -Path $root
$data = Join-Path $root 'pgdata'
$log = Join-Path $root 'postgres.log'
$passwordFile = Join-Path $root 'init-password.txt'
$testUser = if ($SeedUiReview) { 'saadat_ui_review' } else { 'saadat_test' }
$testDb = if ($SeedUiReview) { 'saadat_ui_review_test' } else { 'saadat_test_runner' }
$password = (New-TestSecret 32).Replace('+','a').Replace('/','b').TrimEnd('=')
$startAttempted = $false
$listener = New-Object System.Net.Sockets.TcpListener([System.Net.IPAddress]::Loopback, 0)
$listener.Start()
try { $port = ([System.Net.IPEndPoint]$listener.LocalEndpoint).Port } finally { $listener.Stop() }
if ($port -in @(5432, $reviewApiPort, $reviewWebPort)) { throw 'Refusing conflicting PostgreSQL port.' }

try {
    Get-ChildItem Env: | Where-Object { $_.Name -match $pattern -and $_.Name -ne 'PATH' } | ForEach-Object {
        [Environment]::SetEnvironmentVariable($_.Name, $null, 'Process')
    }
    $env:PATH = "$PostgresBin;$($saved['PATH'])"
    $env:DJANGO_SECRET_KEY = (New-TestSecret 64)
    $env:DJANGO_DEBUG = 'false'
    $env:DJANGO_SETTINGS_MODULE = 'dr_saadat.config.test_settings'
    $env:DATABASE_URL = "postgresql://${testUser}:$password@127.0.0.1:$port/saadat_unused"
    $env:TEST_DATABASE_URL = "postgresql://${testUser}:$password@127.0.0.1:$port/$testDb"
    $env:BACKUP_ENCRYPTION_KEY = New-TestSecret 32
    $env:BACKUP_STORAGE_ROOT = Join-Path $root 'backups'
    $env:DOCUMENT_STORAGE_ROOT = Join-Path $root 'documents'
    $env:BACKUP_PG_DUMP_PATH = Join-Path $PostgresBin 'pg_dump.exe'
    $env:PGPASSWORD = $password
    $env:PGCONNECT_TIMEOUT = '5'
    $null = New-Item -ItemType Directory -Path $env:BACKUP_STORAGE_ROOT, $env:DOCUMENT_STORAGE_ROOT
    [IO.File]::WriteAllText($passwordFile, $password + [Environment]::NewLine, (New-Object Text.UTF8Encoding($false)))
    Write-Host "Isolated test directory: $root"
    Write-Host "Isolated loopback port: $port"
    & (Join-Path $PostgresBin 'initdb.exe') -D $data "--username=$testUser" --auth=scram-sha-256 "--pwfile=$passwordFile" --encoding=UTF8 --no-locale
    Assert-Native 'Isolated initdb'
    Remove-Item -LiteralPath $passwordFile
    $startAttempted = $true
    & (Join-Path $PostgresBin 'pg_ctl.exe') -D $data -l $log -w -t 90 -o "-h 127.0.0.1 -p $port" start
    Assert-Native 'Isolated PostgreSQL start'
    & (Join-Path $PostgresBin 'psql.exe') -X -w -h 127.0.0.1 -p $port -U $testUser -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE $testDb"
    Assert-Native 'Create isolated test-runner database'
    Write-Host '========== Migration consistency ==========' -ForegroundColor Cyan
    & py -3.14 -m django makemigrations --check --dry-run --settings=dr_saadat.config.test_settings
    Assert-Native 'Migration consistency'
    if ($SeedUiReview) {
        Write-Host '========== Synthetic review data ==========' -ForegroundColor Cyan
        & py -3.14 -m django migrate --noinput
        Assert-Native 'Review database migration'
        $env:SAADAT_UI_REVIEW_CONFIRM = 'CREATE_SYNTHETIC_REVIEW'
        $env:SAADAT_UI_REVIEW_PASSWORD = New-TestSecret 24
        try {
            & py -3.14 -m django shell -c "exec(open('scripts/seed-ui-review.py', encoding='utf-8').read())"
            Assert-Native 'Synthetic review data'
            Write-Host 'ISOLATED SYNTHETIC DATA SEED PASSED' -ForegroundColor Green
            if ($LaunchUiReview) {
                $apiProcess = $null
                $webProcess = $null
                $env:DJANGO_ALLOWED_HOSTS = '127.0.0.1'
                $env:DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES = 'true'
                $env:DJANGO_SECURE_SSL_REDIRECT = 'false'
                $env:DJANGO_SECURE_HSTS_SECONDS = '0'
                # Production parser requires HTTPS; review process scopes its own local origin.
                Remove-Item Env:DJANGO_CSRF_TRUSTED_ORIGINS -ErrorAction SilentlyContinue
                $env:VITE_DATA_MODE = 'api'
                $env:VITE_API_BASE_URL = '/'
                $env:VITE_API_PROXY_TARGET = "http://127.0.0.1:$reviewApiPort"
                try {
                    $apiProcess = Start-Process -FilePath 'py.exe' -ArgumentList @('-3.14', 'scripts/serve-ui-review.py', [string]$reviewApiPort) -WorkingDirectory $repoRoot -PassThru -NoNewWindow
                    $ready = $false
                    for ($attempt = 0; $attempt -lt 40; $attempt++) {
                        if ($apiProcess.HasExited) { throw 'Review API exited before readiness.' }
                        try {
                            $response = Invoke-RestMethod -Uri "http://127.0.0.1:$reviewApiPort/api/v1/health/ready/" -TimeoutSec 2
                            if ($response.status -eq 'ready' -and $response.database -eq 'ok') { $ready = $true; break }
                        } catch {}
                        Start-Sleep -Milliseconds 500
                    }
                    if (-not $ready) { throw 'Review API did not become ready.' }
                    $webProcess = Start-Process -FilePath 'node.exe' -ArgumentList @('node_modules/vite/bin/vite.js','--host','127.0.0.1','--port',[string]$reviewWebPort,'--strictPort') -WorkingDirectory (Join-Path $repoRoot 'frontend') -PassThru -NoNewWindow
                    $ready = $false
                    for ($attempt = 0; $attempt -lt 40; $attempt++) {
                        if ($webProcess.HasExited) { throw 'Review frontend exited before readiness.' }
                        try {
                            $response = Invoke-RestMethod -Uri "http://127.0.0.1:$reviewWebPort/api/v1/license/status/" -TimeoutSec 2
                            if ($response.reason -eq 'synthetic_ui_review') { $ready = $true; break }
                        } catch {}
                        Start-Sleep -Milliseconds 500
                    }
                    if (-not $ready) { throw 'Review frontend proxy did not reach the synthetic API.' }
                    # Exercise the same browser origin and CSRF session flow before opening the UI.
                    $reviewUrl = "http://127.0.0.1:$reviewWebPort"
                    $csrf = Invoke-RestMethod -Uri "$reviewUrl/api/v1/auth/csrf/" -SessionVariable reviewSession -TimeoutSec 5
                    $body = @{username='review-manager'; password=$env:SAADAT_UI_REVIEW_PASSWORD} | ConvertTo-Json -Compress
                    $login = Invoke-RestMethod -Uri "$reviewUrl/api/v1/auth/login/" -Method Post -WebSession $reviewSession -ContentType 'application/json' -Headers @{Origin=$reviewUrl; 'X-CSRFToken'=$csrf.csrf_token} -Body $body -TimeoutSec 10
                    if ($login.user.username -ne 'review-manager') { throw 'Review login smoke test failed.' }
                    Write-Host 'ISOLATED REVIEW LOGIN PASSED' -ForegroundColor Green
                    Write-Host 'ISOLATED UI REVIEW READY' -ForegroundColor Green
                    Write-Host "URL: http://127.0.0.1:$reviewWebPort"
                    Write-Host 'Username: review-manager'
                    Write-Host "Temporary review password: $env:SAADAT_UI_REVIEW_PASSWORD"
                    Write-Host 'Synthetic data and test license fixture only. Do not enter real patient data.'
                    Start-Process "http://127.0.0.1:$reviewWebPort"
                    $null = Read-Host 'Press ENTER here to stop the isolated review'
                } finally {
                    foreach ($process in @($webProcess, $apiProcess)) {
                        if ($null -ne $process -and -not $process.HasExited) {
                            # Only the child process tree created by this run.
                            & taskkill.exe /PID $process.Id /T /F | Out-Null
                        }
                    }
                }
            }
        } finally {
            Remove-Item Env:SAADAT_UI_REVIEW_CONFIRM, Env:SAADAT_UI_REVIEW_PASSWORD -ErrorAction SilentlyContinue
        }
        return
    }
    Write-Host '========== Backend pytest ==========' -ForegroundColor Cyan
    & py -3.14 -m pytest -q
    Assert-Native 'Backend pytest'
    Write-Host 'ISOLATED BACKEND TESTS PASSED' -ForegroundColor Green
} finally {
    if (Test-Path -LiteralPath $passwordFile) { Remove-Item -LiteralPath $passwordFile -ErrorAction SilentlyContinue }
    try {
        if ($startAttempted -and (Test-Path -LiteralPath (Join-Path $data 'postmaster.pid'))) {
            & (Join-Path $PostgresBin 'pg_ctl.exe') -D $data -m fast -w -t 60 stop
            if ($LASTEXITCODE -ne 0) { Write-Warning "Temporary PostgreSQL did not stop; inspect $log" }
        }
    } finally {
        Get-ChildItem Env: | Where-Object { $_.Name -match $pattern } | ForEach-Object {
            [Environment]::SetEnvironmentVariable($_.Name, $null, 'Process')
        }
        foreach ($name in $saved.Keys) { [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process') }
        Write-Host "Test files and diagnostics retained: $root"
    }
}
