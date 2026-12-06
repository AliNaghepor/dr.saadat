[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory)][ValidateSet("Host", "Client", "Auto")][string]$Role,
    [string]$ApiBaseUrl,
    [string]$ClinicName,
    [string]$ResponsibleDoctorName = "",
    [string]$ClinicAddress = "",
    [string]$ClinicPhoneNumber = "",
    [string]$Timezone = "Asia/Tehran",
    [string]$InstallRoot = "$env:ProgramFiles\SaadatClinic",
    [string]$DataRoot = "$env:ProgramData\SaadatClinic",
    [string]$BundleRoot = (Join-Path $PSScriptRoot "..\offline"),
    [switch]$ValidateOnly
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Import-Module (Join-Path $PSScriptRoot "ClinicRuntime.Common.psm1") -Force

function Invoke-ClinicService {
    param([string]$WrapperPath, [string]$Action, [string]$Description)
    & $WrapperPath $Action
    if ($LASTEXITCODE -ne 0) { throw "$Description failed (exit code $LASTEXITCODE)." }
}

function Set-ClinicAdminSecretAcl {
    param([Parameter(Mandatory)][string]$Path, [switch]$Directory)
    $grants = if ($Directory) {
        @("*S-1-5-18:(OI)(CI)(F)", "*S-1-5-32-544:(OI)(CI)(F)")
    } else {
        @("*S-1-5-18:(F)", "*S-1-5-32-544:(F)")
    }
    & icacls.exe $Path /inheritance:r /grant:r @grants /C
    if ($LASTEXITCODE -ne 0) { throw "Could not restrict the PostgreSQL administrator secret ACL." }
}

function Write-ClinicAdminSecret {
    param([Parameter(Mandatory)][string]$Path, [Parameter(Mandatory)][string]$Password)
    $parent = Split-Path -Parent $Path
    $null = New-Item -ItemType Directory -Path $parent -Force
    Set-ClinicAdminSecretAcl -Path $parent -Directory
    $plain = [Text.Encoding]::UTF8.GetBytes((@{ POSTGRES_ADMIN_PASSWORD = $Password } | ConvertTo-Json))
    try {
        $protected = Protect-ClinicMachineSecret -Plaintext $plain
        [IO.File]::WriteAllBytes($Path, $protected)
        Set-ClinicAdminSecretAcl -Path $Path
    } finally {
        [Array]::Clear($plain, 0, $plain.Length)
    }
}

function Read-ClinicAdminSecret {
    param([Parameter(Mandatory)][string]$Path)
    Set-ClinicAdminSecretAcl -Path (Split-Path -Parent $Path) -Directory
    Set-ClinicAdminSecretAcl -Path $Path
    $ciphertext = [IO.File]::ReadAllBytes($Path)
    $plain = Unprotect-ClinicMachineSecret -Ciphertext $ciphertext
    try {
        $stored = [Text.Encoding]::UTF8.GetString($plain) | ConvertFrom-Json
        if ([string]::IsNullOrWhiteSpace($stored.POSTGRES_ADMIN_PASSWORD)) {
            throw "Protected PostgreSQL administrator configuration is invalid."
        }
        return [string]$stored.POSTGRES_ADMIN_PASSWORD
    } finally {
        [Array]::Clear($plain, 0, $plain.Length)
    }
}

function New-ClinicWinSwConfig {
    param(
        [string]$Path, [string]$ServiceId, [string]$ServiceName,
        [string]$Executable, [string]$Arguments, [string]$WorkingDirectory,
        [string]$LogPath, [string]$EnvironmentXml = "", [string]$DependenciesXml = "",
        [string]$StartArguments = "", [string]$StopExecutable = "", [string]$StopArguments = ""
    )
    $escape = [System.Security.SecurityElement]
    if ($StopArguments) {
        if (-not $StopExecutable -or -not $StartArguments) {
            throw "WinSW graceful-stop configuration requires start arguments and a stop executable."
        }
        $argumentsXml = '<startarguments>{0}</startarguments><stopexecutable>{1}</stopexecutable><stoparguments>{2}</stoparguments>' -f $escape::Escape($StartArguments), $escape::Escape($StopExecutable), $escape::Escape($StopArguments)
    } else {
        $argumentsXml = '<arguments>{0}</arguments>' -f $escape::Escape($Arguments)
    }
    $xml = @"
<service>
  <id>$($escape::Escape($ServiceId))</id>
  <name>$($escape::Escape($ServiceName))</name>
  <description>Saadat Clinic local runtime service.</description>
  <executable>$($escape::Escape($Executable))</executable>
  $argumentsXml
  <workingdirectory>$($escape::Escape($WorkingDirectory))</workingdirectory>
  <startmode>Automatic</startmode>
  <delayedAutoStart>true</delayedAutoStart>
  <onfailure action="restart" delay="10 sec" />
  <onfailure action="restart" delay="30 sec" />
  <onfailure action="none" />
  <resetfailure>1 hour</resetfailure>
  <logpath>$($escape::Escape($LogPath))</logpath>
  <log mode="roll" />
  <stoptimeout>60 sec</stoptimeout>
  <serviceaccount><domain>NT AUTHORITY</domain><user>LocalService</user></serviceaccount>
  $DependenciesXml
  $EnvironmentXml
</service>
"@
    [IO.File]::WriteAllText($Path, $xml, [Text.UTF8Encoding]::new($false))
}

Assert-ClinicWindowsHost -SkipAdministratorCheck:$ValidateOnly
Assert-ClinicInstallPaths -InstallRoot $InstallRoot -DataRoot $DataRoot
$installRootFull = [IO.Path]::GetFullPath($InstallRoot)
$dataRootFull = [IO.Path]::GetFullPath($DataRoot)
$configRoot = Join-Path $dataRootFull "config"
$secretsRoot = Join-Path $dataRootFull "secrets"
$logsRoot = Join-Path $dataRootFull "logs"
$documentsRoot = Join-Path $dataRootFull "documents"
$backupsRoot = Join-Path $dataRootFull "backups"
$clientConfigPath = Join-Path $configRoot "client.json"
$secretFile = Join-Path $secretsRoot "api-service.dpapi"
$adminSecretsRoot = Join-Path $dataRootFull "admin-secrets"
$adminSecretFile = Join-Path $adminSecretsRoot "postgres-admin.dpapi"
if ($Role -eq "Auto") {
    if (-not (Test-Path -LiteralPath $clientConfigPath -PathType Leaf)) {
        throw "Cannot upgrade because the previous Host/Client role configuration is missing."
    }
    $previousConfig = Get-Content -LiteralPath $clientConfigPath -Raw | ConvertFrom-Json
    if ($previousConfig.mode -eq "host") {
        $Role = "Host"
    } elseif ($previousConfig.mode -eq "client" -and $previousConfig.apiBaseUrl) {
        $Role = "Client"
        $ApiBaseUrl = [string]$previousConfig.apiBaseUrl
    } else {
        throw "The previous installation role configuration is invalid; refusing to guess."
    }
}

if ($Role -eq "Client") {
    $validatedApiOrigin = ConvertTo-ClinicApiOrigin -Value $ApiBaseUrl
    if ($ValidateOnly) {
        Write-Host "VALID: Windows 11 x64 administrator; Client HTTPS origin and separated paths are valid."
        Write-Host "PLAN: write Client configuration only; no Host services or database will be installed."
        return
    }
    if ($PSCmdlet.ShouldProcess($clientConfigPath, "Write Client API configuration")) {
        $null = New-Item -ItemType Directory -Path $configRoot -Force
        $clientConfig = [ordered]@{ mode = "client"; apiBaseUrl = $validatedApiOrigin }
        [IO.File]::WriteAllText($clientConfigPath, ($clientConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
        & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" /C
        if ($LASTEXITCODE -ne 0) { throw "Could not apply Client configuration ACL." }
        & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" /C
        if ($LASTEXITCODE -ne 0) { throw "Could not apply Client configuration file ACL." }
    }
    Write-Host "Client configuration installed. No database or backend service was installed."
    return
}

if ($ClinicName.Length -gt 200 -or $ResponsibleDoctorName.Length -gt 200 -or $ClinicAddress.Length -gt 500 -or $ClinicPhoneNumber.Length -gt 40) {
    throw "Clinic profile values exceed their supported maximum lengths."
}

$bundleFull = [IO.Path]::GetFullPath($BundleRoot)
$bundleVerifier = Join-Path $PSScriptRoot "Test-OfflinePrerequisiteBundle.ps1"
& $bundleVerifier -BundleRoot $bundleFull

$pythonInstaller = Join-Path $bundleFull "python-3.14.10-amd64.exe"
$postgresArchive = Join-Path $bundleFull "postgresql-18.7-1-windows-x64-binaries.zip"
$winSwSource = Join-Path $bundleFull "WinSW-x64.exe"
$wheelhouse = Join-Path $bundleFull "wheelhouse"
$pythonRoot = Join-Path $installRootFull "runtime\python"
$postgresRoot = Join-Path $installRootFull "runtime\postgresql"
$postgresData = Join-Path $dataRootFull "postgresql"
$serviceRoot = Join-Path $installRootFull "services"
$backendRoot = Join-Path $installRootFull "backend"
$venvPython = Join-Path $backendRoot "venv\Scripts\python.exe"
$serviceNames = @("SaadatClinicPostgreSQL", "SaadatClinicApi")

$existingHostData = Test-Path -LiteralPath $postgresData
$adminSecretExists = Test-Path -LiteralPath $adminSecretFile -PathType Leaf
$apiSecretExists = Test-Path -LiteralPath $secretFile -PathType Leaf
if (-not $existingHostData -and [string]::IsNullOrWhiteSpace($ClinicName)) { throw "First-time Host installation requires -ClinicName." }
if (($existingHostData -or $apiSecretExists) -and -not $adminSecretExists) {
    throw "PostgreSQL data or API configuration exists without the protected administrator recovery secret. Refusing to reset database credentials."
}
$portProbe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 5432)
try {
    $portProbe.Start()
} catch {
    throw "TCP port 5432 on loopback is already in use; stop the conflicting service before installing the Host."
} finally {
    $portProbe.Stop()
}
foreach ($serviceName in $serviceNames) {
    if (Get-Service -Name $serviceName -ErrorAction SilentlyContinue) { throw "Service '$serviceName' already exists. Maintenance workflow is required." }
}
if ($ValidateOnly) {
    Write-Host "VALID: Windows 11 x64 administrator; offline manifest and bundled file hashes are valid."
    Write-Host "PLAN: install private Python/PostgreSQL runtimes, loopback-only PostgreSQL, backend wheelhouse, clinic profile, and API service."
    Write-Host "PERSISTENT DATA: $dataRootFull (not removed by application uninstall)."
    return
}
if (-not $PSCmdlet.ShouldProcess($installRootFull, "Install offline Saadat Clinic Host runtime")) { return }

$createdPaths = [System.Collections.Generic.List[string]]::new()
$postgresWrapper = Join-Path $serviceRoot "SaadatClinicPostgreSQL.exe"
$apiWrapper = Join-Path $serviceRoot "SaadatClinicApi.exe"
$postgresXml = Join-Path $serviceRoot "SaadatClinicPostgreSQL.xml"
$apiXml = Join-Path $serviceRoot "SaadatClinicApi.xml"
$secretFile = Join-Path $secretsRoot "api-service.dpapi"
$postgresPasswordFile = Join-Path $secretsRoot "postgresql-superuser.tmp"
$databaseProvisioningFile = Join-Path $adminSecretsRoot "database-provisioning.sql"
$environmentNames = @(
    "DJANGO_SECRET_KEY", "DATABASE_URL", "DJANGO_DEBUG", "DJANGO_ALLOWED_HOSTS",
    "DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES", "DJANGO_SECURE_SSL_REDIRECT",
    "DJANGO_SECURE_HSTS_SECONDS", "DOCUMENT_STORAGE_ROOT", "DJANGO_SETTINGS_MODULE", "PGPASSWORD"
)
$oldEnvironment = @{}
foreach ($name in $environmentNames) { $oldEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process") }
$postgresPassword = $null
$djangoSecret = $null

try {
    foreach ($path in @($installRootFull, $dataRootFull, $logsRoot, $documentsRoot, $backupsRoot, $serviceRoot, $backendRoot)) {
        if (-not (Test-Path -LiteralPath $path)) {
            $null = New-Item -ItemType Directory -Path $path -Force
            $createdPaths.Add($path)
        }
    }

    if ($adminSecretExists) {
        $postgresPassword = Read-ClinicAdminSecret -Path $adminSecretFile
    } else {
        $postgresPassword = New-ClinicRandomSecret -ByteCount 48
        Write-ClinicAdminSecret -Path $adminSecretFile -Password $postgresPassword
    }

    if ($apiSecretExists) {
        Set-ClinicRestrictedAcl -Path $secretsRoot -Directory
        Set-ClinicRestrictedAcl -Path $secretFile
        $protectedEnvironment = [IO.File]::ReadAllBytes($secretFile)
        $plainEnvironment = Unprotect-ClinicMachineSecret -Ciphertext $protectedEnvironment
        try {
            $storedEnvironment = [Text.Encoding]::UTF8.GetString($plainEnvironment) | ConvertFrom-Json
            $serviceEnvironment = @{}
            foreach ($property in $storedEnvironment.PSObject.Properties) {
                $serviceEnvironment[$property.Name] = [string]$property.Value
            }
        } finally {
            [Array]::Clear($plainEnvironment, 0, $plainEnvironment.Length)
        }
        $documentRootMatches = [string]::Equals(
            [string]$serviceEnvironment.DOCUMENT_STORAGE_ROOT,
            $documentsRoot,
            [StringComparison]::OrdinalIgnoreCase
        )
        if ($serviceEnvironment.DATABASE_URL -notmatch '^postgresql://dr_saadat:(?<password>[A-Za-z0-9_-]+)@127\.0\.0\.1:5432/dr_saadat    $pythonExe = Join-Path $pythonRoot "python.exe"
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        Write-Host "Installing private CPython 3.14.10."
        Invoke-ClinicNativeCommand -FilePath $pythonInstaller -ArgumentList @(
            "/quiet", "InstallAllUsers=1", "TargetDir=$pythonRoot", "PrependPath=0",
            "Include_launcher=0", "Include_test=0", "Include_pip=1", "Shortcuts=0"
        ) -FailureMessage "Python installation failed"
    }
    if (-not (Test-Path -LiteralPath $pythonExe)) { throw "Private Python runtime was not installed at the expected path." }
    $installedPythonVersion = & $pythonExe -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
    if ($LASTEXITCODE -ne 0 -or $installedPythonVersion.Trim() -ne "3.14.10") {
        throw "The private Python runtime must be exactly 3.14.10; found '$($installedPythonVersion.Trim())'."
    }

    Write-Host "Preparing private PostgreSQL 18.7 runtime."
    $null = New-Item -ItemType Directory -Path $postgresRoot -Force
    $pgCtl = Get-ChildItem -LiteralPath $postgresRoot -Filter "pg_ctl.exe" -File -Recurse | Select-Object -First 1
    if (-not $pgCtl) {
        Expand-Archive -LiteralPath $postgresArchive -DestinationPath $postgresRoot -Force
        $pgCtl = Get-ChildItem -LiteralPath $postgresRoot -Filter "pg_ctl.exe" -File -Recurse | Select-Object -First 1
    }
    if (-not $pgCtl) { throw "PostgreSQL archive does not contain pg_ctl.exe." }
    $postgresBin = $pgCtl.Directory.FullName
    foreach ($binary in @("initdb.exe", "postgres.exe", "psql.exe")) {
        if (-not (Test-Path -LiteralPath (Join-Path $postgresBin $binary))) { throw "PostgreSQL runtime is missing $binary." }
    }

    Write-Host "Creating private Python environment and installing only bundled wheels."
    Invoke-ClinicNativeCommand -FilePath $pythonExe -ArgumentList @("-m", "venv", (Join-Path $backendRoot "venv")) -FailureMessage "Creating backend virtual environment failed"
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
        "-m", "pip", "install", "--no-index", "--find-links", $wheelhouse, "dr-saadat-backend"
    ) -FailureMessage "Offline backend wheel installation failed"

    if (-not $existingHostData) {
        Write-Host "Initializing PostgreSQL with loopback-only network access."
        $null = New-Item -ItemType Directory -Path $secretsRoot -Force
        Set-ClinicRestrictedAcl -Path $secretsRoot -Directory
        $null = New-Item -ItemType Directory -Path $postgresData -Force
        Set-ClinicRestrictedAcl -Path $postgresData -Directory
        $postgresPassword = New-ClinicRandomSecret -ByteCount 48
        [IO.File]::WriteAllText($postgresPasswordFile, $postgresPassword, [Text.UTF8Encoding]::new($false))
        Set-ClinicRestrictedAcl -Path $postgresPasswordFile
        Invoke-ClinicNativeCommand -FilePath (Join-Path $postgresBin "initdb.exe") -ArgumentList @(
            "-D", $postgresData, "-U", "postgres", "--auth=scram-sha-256",
            "--pwfile=$postgresPasswordFile", "--encoding=UTF8"
        ) -FailureMessage "PostgreSQL database initialization failed"
        Remove-Item -LiteralPath $postgresPasswordFile -Force
        Add-Content -LiteralPath (Join-Path $postgresData "postgresql.conf") -Value @"
listen_addresses = '127.0.0.1'
port = 5432
password_encryption = 'scram-sha-256'
"@
        Add-Content -LiteralPath (Join-Path $postgresData "pg_hba.conf") -Value "host all all 127.0.0.1/32 scram-sha-256"
    }
    Set-ClinicRestrictedAcl -Path $postgresData -Directory
    Set-ClinicRestrictedAcl -Path $documentsRoot -Directory
    Set-ClinicRestrictedAcl -Path $logsRoot -Directory
    Set-ClinicRestrictedAcl -Path $backupsRoot -Directory

    $postgresExecutable = Join-Path $postgresBin "postgres.exe"
    $effectiveListenAddresses = (& $postgresExecutable -D $postgresData -C listen_addresses 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or $effectiveListenAddresses -ne "127.0.0.1") {
        throw "PostgreSQL effective listen_addresses must be exactly 127.0.0.1; refusing to expose the database."
    }
    $effectivePostgresPort = (& $postgresExecutable -D $postgresData -C port 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or $effectivePostgresPort -ne "5432") {
        throw "PostgreSQL effective port must be 5432; refusing to register the service."
    }

    Copy-Item -LiteralPath $winSwSource -Destination $postgresWrapper
    Copy-Item -LiteralPath $winSwSource -Destination $apiWrapper
    New-ClinicWinSwConfig -Path $postgresXml -ServiceId "SaadatClinicPostgreSQL" -ServiceName "Saadat Clinic PostgreSQL" -Executable (Join-Path $postgresBin "postgres.exe") -Arguments "" -WorkingDirectory $postgresBin -LogPath $logsRoot -StartArguments ('-D "' + $postgresData + '"') -StopExecutable (Join-Path $postgresBin "pg_ctl.exe") -StopArguments ('-D "' + $postgresData + '" -m fast stop')
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "install" -Description "PostgreSQL service registration"
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "start" -Description "PostgreSQL service start"
    Wait-ClinicTcpPort -HostName "127.0.0.1" -Port 5432 -TimeoutSeconds 90

    if (-not $existingHostData) {
        $applicationPassword = New-ClinicRandomSecret -ByteCount 48
        $databaseSql = "CREATE ROLE dr_saadat LOGIN PASSWORD '$applicationPassword';" + [Environment]::NewLine + "CREATE DATABASE dr_saadat OWNER dr_saadat ENCODING 'UTF8';"
        [IO.File]::WriteAllText($databaseProvisioningFile, $databaseSql, [Text.UTF8Encoding]::new($false))
        Set-ClinicRestrictedAcl -Path $databaseProvisioningFile
        $env:PGPASSWORD = $postgresPassword
        try {
            $psql = Join-Path $postgresBin "psql.exe"
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", "5432", "-U", "postgres", "-d", "postgres",
                "-v", "ON_ERROR_STOP=1", "-f", $databaseProvisioningFile
            ) -FailureMessage "Creating application database role and database failed"
        } finally {
            Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $databaseProvisioningFile -Force -ErrorAction SilentlyContinue
        }

        $databaseUrl = "postgresql://dr_saadat:$($applicationPassword)@127.0.0.1:5432/dr_saadat"
        $djangoSecret = New-ClinicRandomSecret -ByteCount 64
        $serviceEnvironment = @{
            DJANGO_SECRET_KEY = $djangoSecret
            DATABASE_URL = $databaseUrl
            DJANGO_DEBUG = "false"
            DJANGO_ALLOWED_HOSTS = "127.0.0.1,localhost"
            DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES = "true"
            DJANGO_SECURE_SSL_REDIRECT = "false"
            DJANGO_SECURE_HSTS_SECONDS = "0"
            DOCUMENT_STORAGE_ROOT = $documentsRoot
            DJANGO_SETTINGS_MODULE = "dr_saadat.config.settings"
        }
        Write-ClinicProtectedEnvironment -Path $secretFile -Environment $serviceEnvironment
    } else {
        Write-Host "Reusing existing encrypted Host configuration and PostgreSQL data."
        Set-ClinicRestrictedAcl -Path $secretsRoot -Directory
        Set-ClinicRestrictedAcl -Path $secretFile
        $protectedEnvironment = [IO.File]::ReadAllBytes($secretFile)
        $plainEnvironment = Unprotect-ClinicMachineSecret -Ciphertext $protectedEnvironment
        try {
            $storedEnvironment = [Text.Encoding]::UTF8.GetString($plainEnvironment) | ConvertFrom-Json
            $serviceEnvironment = @{}
            foreach ($property in $storedEnvironment.PSObject.Properties) {
                $serviceEnvironment[$property.Name] = [string]$property.Value
            }
        } finally {
            [Array]::Clear($plainEnvironment, 0, $plainEnvironment.Length)
        }
        $documentRootMatches = [string]::Equals(
            [string]$serviceEnvironment.DOCUMENT_STORAGE_ROOT,
            $documentsRoot,
            [StringComparison]::OrdinalIgnoreCase
        )
        if ($serviceEnvironment.DATABASE_URL -notmatch '^postgresql://dr_saadat:.+@127\.0\.0\.1:5432/dr_saadat        $databaseUrl = $serviceEnvironment.DATABASE_URL
        $djangoSecret = $serviceEnvironment.DJANGO_SECRET_KEY
    }

    foreach ($entry in $serviceEnvironment.GetEnumerator()) {
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "Process")
    }
    $managePath = Join-Path $backendRoot "manage.py"
    $manageSource = @"
import os
import sys
from django.core.management import execute_from_command_line

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "dr_saadat.config.settings")
    execute_from_command_line(sys.argv)
"@
    [IO.File]::WriteAllText($managePath, $manageSource, [Text.UTF8Encoding]::new($false))
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @($managePath, "migrate", "--noinput") -FailureMessage "Applying database migrations failed"
    $profileState = & $venvPython $managePath shell -c "from dr_saadat.apps.clinic.models import ClinicProfile; print('CLINIC_PROFILE_EXISTS=' + str(ClinicProfile.objects.exists()).lower())"
    if ($LASTEXITCODE -ne 0) { throw "Could not inspect existing clinic provisioning state." }
    if ($profileState -notcontains "CLINIC_PROFILE_EXISTS=True") {
        Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
            $managePath, "provision_installation", "--name", $ClinicName,
            "--responsible-doctor-name", $ResponsibleDoctorName, "--address", $ClinicAddress,
            "--phone-number", $ClinicPhoneNumber, "--timezone", $Timezone
        ) -FailureMessage "Creating clinic installation profile failed"
    }

    $envXml = '<env name="DR_SAADAT_SECRETS_FILE" value="{0}" />' -f [System.Security.SecurityElement]::Escape($secretFile)
    New-ClinicWinSwConfig -Path $apiXml -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API" -Executable $venvPython -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory $backendRoot -LogPath $logsRoot -EnvironmentXml $envXml -DependenciesXml "<depend>SaadatClinicPostgreSQL</depend>"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "install" -Description "API service registration"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "start" -Description "API service start"
    Wait-ClinicHttpReady -Uri "http://127.0.0.1:8000/api/v1/health/ready/" -TimeoutSeconds 90

    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $clientConfig = [ordered]@{ mode = "host"; apiBaseUrl = "http://127.0.0.1:8000" }
    [IO.File]::WriteAllText($clientConfigPath, ($clientConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" "*S-1-5-19:(OI)(CI)(M)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host client configuration ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" "*S-1-5-19:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host client configuration file ACL." }

    Write-Host "Host runtime installed. Clinic data is stored separately under $dataRootFull."
    Write-Host "Verify readiness with: Invoke-WebRequest http://127.0.0.1:8000/api/v1/health/ready/"
} catch {
    Write-Error "Host installation failed. Clinic data directories are intentionally retained for manual recovery: $_"
    throw
} finally {
    Remove-Item -LiteralPath $postgresPasswordFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $databaseProvisioningFile -Force -ErrorAction SilentlyContinue
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $oldEnvironment[$name], "Process")
    }
    $postgresPassword = $null
    $djangoSecret = $null
    $applicationPassword = $null
}
 -or
            [string]::IsNullOrWhiteSpace($serviceEnvironment.DJANGO_SECRET_KEY) -or
            $serviceEnvironment.DJANGO_DEBUG -ne "false" -or
            $serviceEnvironment.DJANGO_ALLOWED_HOSTS -ne "127.0.0.1,localhost" -or
            $serviceEnvironment.DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES -ne "true" -or
            $serviceEnvironment.DJANGO_SECURE_SSL_REDIRECT -ne "false" -or
            $serviceEnvironment.DJANGO_SECURE_HSTS_SECONDS -ne "0" -or
            $serviceEnvironment.DJANGO_SETTINGS_MODULE -ne "dr_saadat.config.settings" -or
            -not $documentRootMatches) {
            throw "Existing protected Host configuration does not satisfy the loopback-only production contract."
        }
        $databaseUrl = $serviceEnvironment.DATABASE_URL
        $djangoSecret = $serviceEnvironment.DJANGO_SECRET_KEY
    }

    foreach ($entry in $serviceEnvironment.GetEnumerator()) {
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "Process")
    }
    $managePath = Join-Path $backendRoot "manage.py"
    $manageSource = @"
import os
import sys
from django.core.management import execute_from_command_line

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "dr_saadat.config.settings")
    execute_from_command_line(sys.argv)
"@
    [IO.File]::WriteAllText($managePath, $manageSource, [Text.UTF8Encoding]::new($false))
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @($managePath, "migrate", "--noinput") -FailureMessage "Applying database migrations failed"
    $profileState = & $venvPython $managePath shell -c "from dr_saadat.apps.clinic.models import ClinicProfile; print('CLINIC_PROFILE_EXISTS=' + str(ClinicProfile.objects.exists()).lower())"
    if ($LASTEXITCODE -ne 0) { throw "Could not inspect existing clinic provisioning state." }
    if ($profileState -notcontains "CLINIC_PROFILE_EXISTS=True") {
        Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
            $managePath, "provision_installation", "--name", $ClinicName,
            "--responsible-doctor-name", $ResponsibleDoctorName, "--address", $ClinicAddress,
            "--phone-number", $ClinicPhoneNumber, "--timezone", $Timezone
        ) -FailureMessage "Creating clinic installation profile failed"
    }

    $envXml = '<env name="DR_SAADAT_SECRETS_FILE" value="{0}" />' -f [System.Security.SecurityElement]::Escape($secretFile)
    New-ClinicWinSwConfig -Path $apiXml -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API" -Executable $venvPython -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory $backendRoot -LogPath $logsRoot -EnvironmentXml $envXml -DependenciesXml "<depend>SaadatClinicPostgreSQL</depend>"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "install" -Description "API service registration"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "start" -Description "API service start"
    Wait-ClinicHttpReady -Uri "http://127.0.0.1:8000/api/v1/health/ready/" -TimeoutSeconds 90

    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $clientConfig = [ordered]@{ mode = "host"; apiBaseUrl = "http://127.0.0.1:8000" }
    [IO.File]::WriteAllText($clientConfigPath, ($clientConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" "*S-1-5-19:(OI)(CI)(M)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host client configuration ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" "*S-1-5-19:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host client configuration file ACL." }

    Write-Host "Host runtime installed. Clinic data is stored separately under $dataRootFull."
    Write-Host "Verify readiness with: Invoke-WebRequest http://127.0.0.1:8000/api/v1/health/ready/"
} catch {
    Write-Error "Host installation failed. Clinic data directories are intentionally retained for manual recovery: $_"
    throw
} finally {
    Remove-Item -LiteralPath $postgresPasswordFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $databaseProvisioningFile -Force -ErrorAction SilentlyContinue
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $oldEnvironment[$name], "Process")
    }
    $postgresPassword = $null
    $djangoSecret = $null
    $applicationPassword = $null
}
 -or
            [string]::IsNullOrWhiteSpace($serviceEnvironment.DJANGO_SECRET_KEY) -or
            $serviceEnvironment.DJANGO_DEBUG -ne "false" -or
            $serviceEnvironment.DJANGO_ALLOWED_HOSTS -ne "127.0.0.1,localhost" -or
            $serviceEnvironment.DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES -ne "true" -or
            $serviceEnvironment.DJANGO_SECURE_SSL_REDIRECT -ne "false" -or
            $serviceEnvironment.DJANGO_SECURE_HSTS_SECONDS -ne "0" -or
            $serviceEnvironment.DJANGO_SETTINGS_MODULE -ne "dr_saadat.config.settings" -or
            -not $documentRootMatches) {
            throw "Existing protected Host configuration does not satisfy the loopback-only production contract."
        }
        $applicationPassword = $Matches.password
        $databaseUrl = $serviceEnvironment.DATABASE_URL
        $djangoSecret = $serviceEnvironment.DJANGO_SECRET_KEY
    } else {
        $applicationPassword = New-ClinicRandomSecret -ByteCount 48
        $databaseUrl = "postgresql://dr_saadat:$($applicationPassword)@127.0.0.1:5432/dr_saadat"
        $djangoSecret = New-ClinicRandomSecret -ByteCount 64
        $serviceEnvironment = @{
            DJANGO_SECRET_KEY = $djangoSecret
            DATABASE_URL = $databaseUrl
            DJANGO_DEBUG = "false"
            DJANGO_ALLOWED_HOSTS = "127.0.0.1,localhost"
            DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES = "true"
            DJANGO_SECURE_SSL_REDIRECT = "false"
            DJANGO_SECURE_HSTS_SECONDS = "0"
            DOCUMENT_STORAGE_ROOT = $documentsRoot
            DJANGO_SETTINGS_MODULE = "dr_saadat.config.settings"
        }
        Write-ClinicProtectedEnvironment -Path $secretFile -Environment $serviceEnvironment
    }

    $pythonExe = Join-Path $pythonRoot "python.exe"
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        Write-Host "Installing private CPython 3.14.10."
        Invoke-ClinicNativeCommand -FilePath $pythonInstaller -ArgumentList @(
            "/quiet", "InstallAllUsers=1", "TargetDir=$pythonRoot", "PrependPath=0",
            "Include_launcher=0", "Include_test=0", "Include_pip=1", "Shortcuts=0"
        ) -FailureMessage "Python installation failed"
    }
    if (-not (Test-Path -LiteralPath $pythonExe)) { throw "Private Python runtime was not installed at the expected path." }
    $installedPythonVersion = & $pythonExe -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
    if ($LASTEXITCODE -ne 0 -or $installedPythonVersion.Trim() -ne "3.14.10") {
        throw "The private Python runtime must be exactly 3.14.10; found '$($installedPythonVersion.Trim())'."
    }

    Write-Host "Preparing private PostgreSQL 18.7 runtime."
    $null = New-Item -ItemType Directory -Path $postgresRoot -Force
    $pgCtl = Get-ChildItem -LiteralPath $postgresRoot -Filter "pg_ctl.exe" -File -Recurse | Select-Object -First 1
    if (-not $pgCtl) {
        Expand-Archive -LiteralPath $postgresArchive -DestinationPath $postgresRoot -Force
        $pgCtl = Get-ChildItem -LiteralPath $postgresRoot -Filter "pg_ctl.exe" -File -Recurse | Select-Object -First 1
    }
    if (-not $pgCtl) { throw "PostgreSQL archive does not contain pg_ctl.exe." }
    $postgresBin = $pgCtl.Directory.FullName
    foreach ($binary in @("initdb.exe", "postgres.exe", "psql.exe")) {
        if (-not (Test-Path -LiteralPath (Join-Path $postgresBin $binary))) { throw "PostgreSQL runtime is missing $binary." }
    }

    Write-Host "Creating private Python environment and installing only bundled wheels."
    Invoke-ClinicNativeCommand -FilePath $pythonExe -ArgumentList @("-m", "venv", (Join-Path $backendRoot "venv")) -FailureMessage "Creating backend virtual environment failed"
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
        "-m", "pip", "install", "--no-index", "--find-links", $wheelhouse, "dr-saadat-backend"
    ) -FailureMessage "Offline backend wheel installation failed"

    if (-not $existingHostData) {
        Write-Host "Initializing PostgreSQL with loopback-only network access."
        $null = New-Item -ItemType Directory -Path $secretsRoot -Force
        Set-ClinicRestrictedAcl -Path $secretsRoot -Directory
        $null = New-Item -ItemType Directory -Path $postgresData -Force
        Set-ClinicRestrictedAcl -Path $postgresData -Directory
        $postgresPassword = New-ClinicRandomSecret -ByteCount 48
        [IO.File]::WriteAllText($postgresPasswordFile, $postgresPassword, [Text.UTF8Encoding]::new($false))
        Set-ClinicRestrictedAcl -Path $postgresPasswordFile
        Invoke-ClinicNativeCommand -FilePath (Join-Path $postgresBin "initdb.exe") -ArgumentList @(
            "-D", $postgresData, "-U", "postgres", "--auth=scram-sha-256",
            "--pwfile=$postgresPasswordFile", "--encoding=UTF8"
        ) -FailureMessage "PostgreSQL database initialization failed"
        Remove-Item -LiteralPath $postgresPasswordFile -Force
        Add-Content -LiteralPath (Join-Path $postgresData "postgresql.conf") -Value @"
listen_addresses = '127.0.0.1'
port = 5432
password_encryption = 'scram-sha-256'
"@
        Add-Content -LiteralPath (Join-Path $postgresData "pg_hba.conf") -Value "host all all 127.0.0.1/32 scram-sha-256"
    }
    Set-ClinicRestrictedAcl -Path $postgresData -Directory
    Set-ClinicRestrictedAcl -Path $documentsRoot -Directory
    Set-ClinicRestrictedAcl -Path $logsRoot -Directory
    Set-ClinicRestrictedAcl -Path $backupsRoot -Directory

    $postgresExecutable = Join-Path $postgresBin "postgres.exe"
    $effectiveListenAddresses = (& $postgresExecutable -D $postgresData -C listen_addresses 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or $effectiveListenAddresses -ne "127.0.0.1") {
        throw "PostgreSQL effective listen_addresses must be exactly 127.0.0.1; refusing to expose the database."
    }
    $effectivePostgresPort = (& $postgresExecutable -D $postgresData -C port 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or $effectivePostgresPort -ne "5432") {
        throw "PostgreSQL effective port must be 5432; refusing to register the service."
    }

    Copy-Item -LiteralPath $winSwSource -Destination $postgresWrapper
    Copy-Item -LiteralPath $winSwSource -Destination $apiWrapper
    New-ClinicWinSwConfig -Path $postgresXml -ServiceId "SaadatClinicPostgreSQL" -ServiceName "Saadat Clinic PostgreSQL" -Executable (Join-Path $postgresBin "postgres.exe") -Arguments "" -WorkingDirectory $postgresBin -LogPath $logsRoot -StartArguments ('-D "' + $postgresData + '"') -StopExecutable (Join-Path $postgresBin "pg_ctl.exe") -StopArguments ('-D "' + $postgresData + '" -m fast stop')
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "install" -Description "PostgreSQL service registration"
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "start" -Description "PostgreSQL service start"
    Wait-ClinicTcpPort -HostName "127.0.0.1" -Port 5432 -TimeoutSeconds 90

    if (-not $existingHostData) {
        $applicationPassword = New-ClinicRandomSecret -ByteCount 48
        $databaseSql = "CREATE ROLE dr_saadat LOGIN PASSWORD '$applicationPassword';" + [Environment]::NewLine + "CREATE DATABASE dr_saadat OWNER dr_saadat ENCODING 'UTF8';"
        [IO.File]::WriteAllText($databaseProvisioningFile, $databaseSql, [Text.UTF8Encoding]::new($false))
        Set-ClinicRestrictedAcl -Path $databaseProvisioningFile
        $env:PGPASSWORD = $postgresPassword
        try {
            $psql = Join-Path $postgresBin "psql.exe"
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", "5432", "-U", "postgres", "-d", "postgres",
                "-v", "ON_ERROR_STOP=1", "-f", $databaseProvisioningFile
            ) -FailureMessage "Creating application database role and database failed"
        } finally {
            Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $databaseProvisioningFile -Force -ErrorAction SilentlyContinue
        }

        $databaseUrl = "postgresql://dr_saadat:$($applicationPassword)@127.0.0.1:5432/dr_saadat"
        $djangoSecret = New-ClinicRandomSecret -ByteCount 64
        $serviceEnvironment = @{
            DJANGO_SECRET_KEY = $djangoSecret
            DATABASE_URL = $databaseUrl
            DJANGO_DEBUG = "false"
            DJANGO_ALLOWED_HOSTS = "127.0.0.1,localhost"
            DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES = "true"
            DJANGO_SECURE_SSL_REDIRECT = "false"
            DJANGO_SECURE_HSTS_SECONDS = "0"
            DOCUMENT_STORAGE_ROOT = $documentsRoot
            DJANGO_SETTINGS_MODULE = "dr_saadat.config.settings"
        }
        Write-ClinicProtectedEnvironment -Path $secretFile -Environment $serviceEnvironment
    } else {
        Write-Host "Reusing existing encrypted Host configuration and PostgreSQL data."
        Set-ClinicRestrictedAcl -Path $secretsRoot -Directory
        Set-ClinicRestrictedAcl -Path $secretFile
        $protectedEnvironment = [IO.File]::ReadAllBytes($secretFile)
        $plainEnvironment = Unprotect-ClinicMachineSecret -Ciphertext $protectedEnvironment
        try {
            $storedEnvironment = [Text.Encoding]::UTF8.GetString($plainEnvironment) | ConvertFrom-Json
            $serviceEnvironment = @{}
            foreach ($property in $storedEnvironment.PSObject.Properties) {
                $serviceEnvironment[$property.Name] = [string]$property.Value
            }
        } finally {
            [Array]::Clear($plainEnvironment, 0, $plainEnvironment.Length)
        }
        $documentRootMatches = [string]::Equals(
            [string]$serviceEnvironment.DOCUMENT_STORAGE_ROOT,
            $documentsRoot,
            [StringComparison]::OrdinalIgnoreCase
        )
        if ($serviceEnvironment.DATABASE_URL -notmatch '^postgresql://dr_saadat:.+@127\.0\.0\.1:5432/dr_saadat        $databaseUrl = $serviceEnvironment.DATABASE_URL
        $djangoSecret = $serviceEnvironment.DJANGO_SECRET_KEY
    }

    foreach ($entry in $serviceEnvironment.GetEnumerator()) {
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "Process")
    }
    $managePath = Join-Path $backendRoot "manage.py"
    $manageSource = @"
import os
import sys
from django.core.management import execute_from_command_line

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "dr_saadat.config.settings")
    execute_from_command_line(sys.argv)
"@
    [IO.File]::WriteAllText($managePath, $manageSource, [Text.UTF8Encoding]::new($false))
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @($managePath, "migrate", "--noinput") -FailureMessage "Applying database migrations failed"
    $profileState = & $venvPython $managePath shell -c "from dr_saadat.apps.clinic.models import ClinicProfile; print('CLINIC_PROFILE_EXISTS=' + str(ClinicProfile.objects.exists()).lower())"
    if ($LASTEXITCODE -ne 0) { throw "Could not inspect existing clinic provisioning state." }
    if ($profileState -notcontains "CLINIC_PROFILE_EXISTS=True") {
        Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
            $managePath, "provision_installation", "--name", $ClinicName,
            "--responsible-doctor-name", $ResponsibleDoctorName, "--address", $ClinicAddress,
            "--phone-number", $ClinicPhoneNumber, "--timezone", $Timezone
        ) -FailureMessage "Creating clinic installation profile failed"
    }

    $envXml = '<env name="DR_SAADAT_SECRETS_FILE" value="{0}" />' -f [System.Security.SecurityElement]::Escape($secretFile)
    New-ClinicWinSwConfig -Path $apiXml -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API" -Executable $venvPython -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory $backendRoot -LogPath $logsRoot -EnvironmentXml $envXml -DependenciesXml "<depend>SaadatClinicPostgreSQL</depend>"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "install" -Description "API service registration"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "start" -Description "API service start"
    Wait-ClinicHttpReady -Uri "http://127.0.0.1:8000/api/v1/health/ready/" -TimeoutSeconds 90

    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $clientConfig = [ordered]@{ mode = "host"; apiBaseUrl = "http://127.0.0.1:8000" }
    [IO.File]::WriteAllText($clientConfigPath, ($clientConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" "*S-1-5-19:(OI)(CI)(M)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host client configuration ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" "*S-1-5-19:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host client configuration file ACL." }

    Write-Host "Host runtime installed. Clinic data is stored separately under $dataRootFull."
    Write-Host "Verify readiness with: Invoke-WebRequest http://127.0.0.1:8000/api/v1/health/ready/"
} catch {
    Write-Error "Host installation failed. Clinic data directories are intentionally retained for manual recovery: $_"
    throw
} finally {
    Remove-Item -LiteralPath $postgresPasswordFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $databaseProvisioningFile -Force -ErrorAction SilentlyContinue
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $oldEnvironment[$name], "Process")
    }
    $postgresPassword = $null
    $djangoSecret = $null
    $applicationPassword = $null
}
 -or
            [string]::IsNullOrWhiteSpace($serviceEnvironment.DJANGO_SECRET_KEY) -or
            $serviceEnvironment.DJANGO_DEBUG -ne "false" -or
            $serviceEnvironment.DJANGO_ALLOWED_HOSTS -ne "127.0.0.1,localhost" -or
            $serviceEnvironment.DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES -ne "true" -or
            $serviceEnvironment.DJANGO_SECURE_SSL_REDIRECT -ne "false" -or
            $serviceEnvironment.DJANGO_SECURE_HSTS_SECONDS -ne "0" -or
            $serviceEnvironment.DJANGO_SETTINGS_MODULE -ne "dr_saadat.config.settings" -or
            -not $documentRootMatches) {
            throw "Existing protected Host configuration does not satisfy the loopback-only production contract."
        }
        $databaseUrl = $serviceEnvironment.DATABASE_URL
        $djangoSecret = $serviceEnvironment.DJANGO_SECRET_KEY
    }

    foreach ($entry in $serviceEnvironment.GetEnumerator()) {
        [Environment]::SetEnvironmentVariable($entry.Key, $entry.Value, "Process")
    }
    $managePath = Join-Path $backendRoot "manage.py"
    $manageSource = @"
import os
import sys
from django.core.management import execute_from_command_line

if __name__ == "__main__":
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "dr_saadat.config.settings")
    execute_from_command_line(sys.argv)
"@
    [IO.File]::WriteAllText($managePath, $manageSource, [Text.UTF8Encoding]::new($false))
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @($managePath, "migrate", "--noinput") -FailureMessage "Applying database migrations failed"
    $profileState = & $venvPython $managePath shell -c "from dr_saadat.apps.clinic.models import ClinicProfile; print('CLINIC_PROFILE_EXISTS=' + str(ClinicProfile.objects.exists()).lower())"
    if ($LASTEXITCODE -ne 0) { throw "Could not inspect existing clinic provisioning state." }
    if ($profileState -notcontains "CLINIC_PROFILE_EXISTS=True") {
        Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
            $managePath, "provision_installation", "--name", $ClinicName,
            "--responsible-doctor-name", $ResponsibleDoctorName, "--address", $ClinicAddress,
            "--phone-number", $ClinicPhoneNumber, "--timezone", $Timezone
        ) -FailureMessage "Creating clinic installation profile failed"
    }

    $envXml = '<env name="DR_SAADAT_SECRETS_FILE" value="{0}" />' -f [System.Security.SecurityElement]::Escape($secretFile)
    New-ClinicWinSwConfig -Path $apiXml -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API" -Executable $venvPython -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory $backendRoot -LogPath $logsRoot -EnvironmentXml $envXml -DependenciesXml "<depend>SaadatClinicPostgreSQL</depend>"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "install" -Description "API service registration"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "start" -Description "API service start"
    Wait-ClinicHttpReady -Uri "http://127.0.0.1:8000/api/v1/health/ready/" -TimeoutSeconds 90

    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $clientConfig = [ordered]@{ mode = "host"; apiBaseUrl = "http://127.0.0.1:8000" }
    [IO.File]::WriteAllText($clientConfigPath, ($clientConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" "*S-1-5-19:(OI)(CI)(M)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host client configuration ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" "*S-1-5-19:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host client configuration file ACL." }

    Write-Host "Host runtime installed. Clinic data is stored separately under $dataRootFull."
    Write-Host "Verify readiness with: Invoke-WebRequest http://127.0.0.1:8000/api/v1/health/ready/"
} catch {
    Write-Error "Host installation failed. Clinic data directories are intentionally retained for manual recovery: $_"
    throw
} finally {
    Remove-Item -LiteralPath $postgresPasswordFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $databaseProvisioningFile -Force -ErrorAction SilentlyContinue
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $oldEnvironment[$name], "Process")
    }
    $postgresPassword = $null
    $djangoSecret = $null
    $applicationPassword = $null
}
