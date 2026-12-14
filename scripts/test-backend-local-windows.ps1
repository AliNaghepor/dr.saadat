[CmdletBinding()]
param([string]$PostgresBin = "", [switch]$SeedUiReview)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Set-Location $repoRoot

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
$pattern = '^(PG|DR_LICENSE_|DR_INITIAL_SETUP_|DJANGO_|BACKUP_|DOCUMENT_|CLAMD_|APPOINTMENT_CALENDAR_)|^(DATABASE_URL|TEST_DATABASE_URL|PATH|SAADAT_UI_REVIEW_CONFIRM|SAADAT_UI_REVIEW_PASSWORD)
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
if ($port -eq 5432) { throw 'Refusing default PostgreSQL port.' }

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
if ($port -eq 5432) { throw 'Refusing default PostgreSQL port.' }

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
