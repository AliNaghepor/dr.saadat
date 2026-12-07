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

function Set-ClinicRuntimeReadAcl {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        throw "Cannot secure missing runtime directory: $Path"
    }
    & icacls.exe $Path /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-19:(OI)(CI)(RX)" /C
    if ($LASTEXITCODE -ne 0) {
        throw "Could not apply read-only LocalService access to runtime directory $Path."
    }
}

function Invoke-ClinicService {
    param([Parameter(Mandatory)][string]$WrapperPath, [Parameter(Mandatory)][string]$Action)
    & $WrapperPath $Action
    if ($LASTEXITCODE -ne 0) {
        throw "WinSW action '$Action' failed for '$WrapperPath' (exit code $LASTEXITCODE)."
    }
}

function Set-ClinicAdminSecretAcl {
    param([Parameter(Mandatory)][string]$Path, [switch]$Directory)
    $grants = if ($Directory) {
        @("*S-1-5-18:(OI)(CI)(F)", "*S-1-5-32-544:(OI)(CI)(F)")
    } else {
        @("*S-1-5-18:(F)", "*S-1-5-32-544:(F)")
    }
    & icacls.exe $Path /inheritance:r /grant:r @grants /C
    if ($LASTEXITCODE -ne 0) {
        throw "Could not restrict the PostgreSQL administrator secret ACL."
    }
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
    Set-ClinicAdminSecretAcl -Path (Split-Path -Parent $Path) -Directory | Out-Null
    Set-ClinicAdminSecretAcl -Path $Path | Out-Null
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

function Read-ClinicApiEnvironment {
    param([Parameter(Mandatory)][string]$Path)
    Set-ClinicSecretReadAcl -Path (Split-Path -Parent $Path) -Directory | Out-Null
    Set-ClinicSecretReadAcl -Path $Path | Out-Null
    $ciphertext = [IO.File]::ReadAllBytes($Path)
    $plain = Unprotect-ClinicMachineSecret -Ciphertext $ciphertext
    try {
        $stored = [Text.Encoding]::UTF8.GetString($plain) | ConvertFrom-Json
        $result = @{}
        foreach ($property in $stored.PSObject.Properties) {
            $result[$property.Name] = [string]$property.Value
        }
        return $result
    } finally {
        [Array]::Clear($plain, 0, $plain.Length)
    }
}

function Assert-ClinicApiEnvironment {
    param([Parameter(Mandatory)][hashtable]$Environment, [Parameter(Mandatory)][string]$DocumentsRoot)
    if ($Environment.DATABASE_URL -notmatch '^postgresql://dr_saadat:(?<password>[A-Za-z0-9_-]+)@127\.0\.0\.1:5432/dr_saadat$') {
        throw "Protected database URL must use the local PostgreSQL role and loopback endpoint."
    }
    if ([string]::IsNullOrWhiteSpace($Environment.DJANGO_SECRET_KEY) -or
        $Environment.DJANGO_DEBUG -ne "false" -or
        $Environment.DJANGO_ALLOWED_HOSTS -ne "127.0.0.1,localhost" -or
        $Environment.DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES -ne "true" -or
        $Environment.DJANGO_SECURE_SSL_REDIRECT -ne "false" -or
        $Environment.DJANGO_SECURE_HSTS_SECONDS -ne "0" -or
        $Environment.DJANGO_SETTINGS_MODULE -ne "dr_saadat.config.settings" -or
        -not [string]::Equals([string]$Environment.DOCUMENT_STORAGE_ROOT, $DocumentsRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Protected Host environment does not satisfy the loopback-only production security contract."
    }
    return $Matches.password
}

function Assert-ClinicClientApiOrigin {
    param([string]$Value)
    return ConvertTo-ClinicApiOrigin -Value $Value
}

function Get-ClinicRegisteredPythonInstall {
    $registryPaths = @(
        "HKLM:\SOFTWARE\Python\PythonCore\3.14\InstallPath",
        "HKCU:\SOFTWARE\Python\PythonCore\3.14\InstallPath"
    )
    foreach ($registryPath in $registryPaths) {
        if (-not (Test-Path -LiteralPath $registryPath)) { continue }
        $key = Get-Item -LiteralPath $registryPath
        $registeredRoot = [string]$key.GetValue("")
        if ([string]::IsNullOrWhiteSpace($registeredRoot)) {
            $registeredExecutable = [string]$key.GetValue("ExecutablePath")
            if (-not [string]::IsNullOrWhiteSpace($registeredExecutable)) {
                $registeredRoot = Split-Path -Parent $registeredExecutable
            }
        }
        if ([string]::IsNullOrWhiteSpace($registeredRoot)) { continue }
        $registeredRoot = [IO.Path]::GetFullPath($registeredRoot)
        $registeredExecutable = Join-Path $registeredRoot "python.exe"
        $registeredVersion = $null
        if (Test-Path -LiteralPath $registeredExecutable -PathType Leaf) {
            $versionOutput = & $registeredExecutable -c "import sys; print('.'.join(map(str, sys.version_info[:3])))" 2>&1
            if ($LASTEXITCODE -eq 0) { $registeredVersion = ([string]$versionOutput).Trim() }
        }
        return [pscustomobject]@{
            Root = $registeredRoot
            Executable = $registeredExecutable
            Version = $registeredVersion
        }
    }

    $uninstallRoots = @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
        "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    )
    foreach ($uninstallRoot in $uninstallRoots) {
        if (-not (Test-Path -LiteralPath $uninstallRoot)) { continue }
        foreach ($entry in Get-ChildItem -LiteralPath $uninstallRoot) {
            # Many uninstall registry entries do not define DisplayName.
            # Read the registry value directly so StrictMode does not turn an
            # absent optional value into a terminating property-access error.
            $displayName = [string]$entry.GetValue("DisplayName", "")
            if ($displayName -match '^Python 3\.14(?:\.\d+)? \(64-bit\)$') {
                return [pscustomobject]@{
                    Root = $null
                    Executable = $null
                    Version = $null
                    BundleRegistered = $true
                }
            }
        }
    }
    return $null
}

function Ensure-ClinicVisualCppRuntime {
    param([Parameter(Mandatory)][string]$InstallerPath)
    $requiredVersion = [version]"14.52.37029.0"
    $registryPath = "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"
    $runtime = Get-ItemProperty -LiteralPath $registryPath -ErrorAction SilentlyContinue
    $installedVersion = [version]"0.0.0.0"
    if ($runtime -and $runtime.Installed -eq 1) {
        $installedVersion = [version]::new([int]$runtime.Major, [int]$runtime.Minor, [int]$runtime.Bld, [int]$runtime.Rbld)
    }
    if ($installedVersion -ge $requiredVersion) {
        Write-Host "Microsoft Visual C++ x64 runtime $installedVersion is already installed."
        return
    }

    $fileVersion = (Get-Item -LiteralPath $InstallerPath).VersionInfo.FileVersion
    if ($fileVersion -ne "14.52.37029.0") {
        throw "The bundled Visual C++ Redistributable must be version 14.52.37029.0; found '$fileVersion'."
    }

    Write-Host "Installing the offline Microsoft Visual C++ x64 runtime."
    & $InstallerPath /install /quiet /norestart
    $exitCode = $LASTEXITCODE
    if ($exitCode -eq 3010) {
        throw "Visual C++ runtime installation requires a Windows restart. Restart Windows, then rerun the clinic installer."
    }
    if ($exitCode -ne 0 -and $exitCode -ne 1638) {
        throw "Installing the offline Visual C++ runtime failed (exit code $exitCode)."
    }

    $runtime = Get-ItemProperty -LiteralPath $registryPath -ErrorAction SilentlyContinue
    if ($runtime -and $runtime.Installed -eq 1) {
        $installedVersion = [version]::new([int]$runtime.Major, [int]$runtime.Minor, [int]$runtime.Bld, [int]$runtime.Rbld)
    }
    if ($installedVersion -lt $requiredVersion) {
        throw "The required Visual C++ x64 runtime was not installed successfully."
    }
}

Assert-ClinicWindowsHost -SkipAdministratorCheck:$ValidateOnly
Assert-ClinicInstallPaths -InstallRoot $InstallRoot -DataRoot $DataRoot

$installRootFull = [IO.Path]::GetFullPath($InstallRoot)
$dataRootFull = [IO.Path]::GetFullPath($DataRoot)
$configRoot = Join-Path $dataRootFull "config"
$secretsRoot = Join-Path $dataRootFull "secrets"
$adminSecretsRoot = Join-Path $dataRootFull "admin-secrets"
$logsRoot = Join-Path $dataRootFull "logs"
$documentsRoot = Join-Path $dataRootFull "documents"
$backupsRoot = Join-Path $dataRootFull "backups"
$postgresData = Join-Path $dataRootFull "postgresql"
$clientConfigPath = Join-Path $configRoot "client.json"
$secretFile = Join-Path $secretsRoot "api-service.dpapi"
$adminSecretFile = Join-Path $adminSecretsRoot "postgres-admin.dpapi"

$isUpgrade = $Role -eq "Auto"

if ($Role -eq "Auto") {
    if (-not (Test-Path -LiteralPath $clientConfigPath -PathType Leaf)) {
        throw "Cannot upgrade because the previous Host/Client role configuration is missing."
    }
    $previousConfig = Read-ClinicRuntimeConfig -Path $clientConfigPath
    $previousConfigProperties = @($previousConfig.PSObject.Properties.Name)
    if ($previousConfigProperties -notcontains "mode") {
        throw "The previous installation role configuration is invalid; refusing to guess."
    }
    if ($previousConfig.mode -eq "host") {
        $Role = "Host"
        if ($previousConfigProperties -contains "clinicName" -and [string]::IsNullOrWhiteSpace($ClinicName)) { $ClinicName = [string]$previousConfig.clinicName }
        if ($previousConfigProperties -contains "responsibleDoctorName" -and [string]::IsNullOrWhiteSpace($ResponsibleDoctorName)) { $ResponsibleDoctorName = [string]$previousConfig.responsibleDoctorName }
        if ($previousConfigProperties -contains "clinicAddress" -and [string]::IsNullOrWhiteSpace($ClinicAddress)) { $ClinicAddress = [string]$previousConfig.clinicAddress }
        if ($previousConfigProperties -contains "clinicPhoneNumber" -and [string]::IsNullOrWhiteSpace($ClinicPhoneNumber)) { $ClinicPhoneNumber = [string]$previousConfig.clinicPhoneNumber }
        if ($previousConfigProperties -contains "timezone" -and $previousConfig.timezone) { $Timezone = [string]$previousConfig.timezone }
    } elseif ($previousConfig.mode -eq "client" -and $previousConfigProperties -contains "apiBaseUrl" -and $previousConfig.apiBaseUrl) {
        $Role = "Client"
        $ApiBaseUrl = [string]$previousConfig.apiBaseUrl
    } else {
        throw "The previous installation role configuration is invalid; refusing to guess."
    }
}

# A Client may only claim an otherwise unconfigured machine. Missing role
# metadata is not proof that Host services or persistent data are absent.
if ($Role -eq "Client") {
    $hostServiceRegistered = @("SaadatClinicApi", "SaadatClinicPostgreSQL") |
        Where-Object { Get-Service -Name $_ -ErrorAction SilentlyContinue }
    $hostArtifactsExist = ($hostServiceRegistered.Count -gt 0) -or
        (Test-Path -LiteralPath (Join-Path $postgresData "PG_VERSION") -PathType Leaf) -or
        (Test-Path -LiteralPath $secretFile -PathType Leaf) -or
        (Test-Path -LiteralPath $adminSecretFile -PathType Leaf)
    if ($hostArtifactsExist) {
        throw "Host runtime or persistent data already exists on this machine. Refusing to configure Client mode over shared Host resources."
    }
}

# Host mode must not replace an existing Client identity or an unreadable role
# marker. A deliberate migration requires explicit removal first.
if ($Role -eq "Host" -and (Test-Path -LiteralPath $clientConfigPath -PathType Leaf)) {
    $existingRoleConfig = Read-ClinicRuntimeConfig -Path $clientConfigPath
    if ($existingRoleConfig.mode -ne "host") {
        throw "A non-Host installation already owns this machine configuration. Uninstall or migrate it explicitly before configuring Host mode."
    }
}

$bundleFull = [IO.Path]::GetFullPath($BundleRoot)
$bundleVerifier = Join-Path $PSScriptRoot "Test-OfflinePrerequisiteBundle.ps1"
if (-not (Test-Path -LiteralPath $bundleVerifier -PathType Leaf)) {
    throw "Offline prerequisite verifier is missing from the installation media."
}
& $bundleVerifier -BundleRoot $bundleFull
Write-Host "[1/8] Offline prerequisite bundle verified."
$vcRuntimeInstaller = Join-Path $bundleFull "vc_redist.x64.exe"

if ($Role -eq "Client") {
    $validatedApiOrigin = Assert-ClinicClientApiOrigin -Value $ApiBaseUrl
    if (Test-Path -LiteralPath $clientConfigPath -PathType Leaf) {
        $existingClientConfig = Read-ClinicRuntimeConfig -Path $clientConfigPath
        if ($existingClientConfig.mode -ne "client") {
            throw "A non-Client installation already owns this machine configuration. Uninstall or migrate it explicitly before configuring Client mode."
        }
    }
    if ($ValidateOnly) {
        Write-Host "VALID: Windows 11 x64 target, offline bundle, and Client HTTPS origin."
        Write-Host "PLAN: write a non-secret Client API configuration; no Host services or database will be installed."
        return
    }
    if (-not $PSCmdlet.ShouldProcess($clientConfigPath, "Write Client API configuration")) {
        return
    }
    Ensure-ClinicVisualCppRuntime -InstallerPath $vcRuntimeInstaller
    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $clientConfig = [ordered]@{ mode = "client"; apiBaseUrl = $validatedApiOrigin }
    [IO.File]::WriteAllText($clientConfigPath, ($clientConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Client configuration directory ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Client configuration file ACL." }
    Write-Host "Client configuration installed. No database or backend service was installed."
    return
}

if (([string]$ClinicName).Length -gt 200 -or ([string]$ResponsibleDoctorName).Length -gt 200 -or ([string]$ClinicAddress).Length -gt 500 -or ([string]$ClinicPhoneNumber).Length -gt 40) {
    throw "Clinic profile values exceed their supported maximum lengths."
}

$vcRuntimeInstaller = Join-Path $bundleFull "vc_redist.x64.exe"
$pythonInstaller = Join-Path $bundleFull "python-3.14.10-amd64.exe"
$postgresArchive = Join-Path $bundleFull "postgresql-18.7-1-windows-x64-binaries.zip"
$winSwSource = Join-Path $bundleFull "WinSW-x64.exe"
$wheelhouse = Join-Path $bundleFull "wheelhouse"
$pythonRoot = Join-Path $installRootFull "runtime\python"
$postgresRoot = Join-Path $installRootFull "runtime\postgresql"
$serviceRoot = Join-Path $installRootFull "services"
$backendRoot = Join-Path $installRootFull "backend"
$pythonExe = Join-Path $pythonRoot "python.exe"
$venvPython = Join-Path $backendRoot "venv\Scripts\python.exe"
$postgresWrapper = Join-Path $serviceRoot "SaadatClinicPostgreSQL.exe"
$apiWrapper = Join-Path $serviceRoot "SaadatClinicApi.exe"
$postgresXml = Join-Path $serviceRoot "SaadatClinicPostgreSQL.xml"
$apiXml = Join-Path $serviceRoot "SaadatClinicApi.xml"
$postgresPasswordFile = Join-Path $secretsRoot "postgresql-superuser.tmp"
$databaseProvisioningFile = Join-Path $adminSecretsRoot "database-provisioning.sql"
$serviceNames = @("SaadatClinicPostgreSQL", "SaadatClinicApi")
if (Test-Path -LiteralPath $postgresData -PathType Leaf) {
    throw "PostgreSQL data path exists as a file; refusing to overwrite it."
}
$partialPostgresData = (Test-Path -LiteralPath $postgresData -PathType Container) -and
    -not (Test-Path -LiteralPath (Join-Path $postgresData "PG_VERSION") -PathType Leaf)
$existingHostData = Test-Path -LiteralPath (Join-Path $postgresData "PG_VERSION") -PathType Leaf
$adminSecretExists = Test-Path -LiteralPath $adminSecretFile -PathType Leaf
$apiSecretExists = Test-Path -LiteralPath $secretFile -PathType Leaf

if (-not $existingHostData -and [string]::IsNullOrWhiteSpace($ClinicName)) {
    throw "First-time Host installation requires -ClinicName."
}
if (($existingHostData -or $apiSecretExists) -and -not $adminSecretExists) {
    throw "PostgreSQL data or API configuration exists without the protected administrator recovery secret. Refusing to reset database credentials."
}
if (-not $isUpgrade) {
    foreach ($serviceName in $serviceNames) {
        if (Get-Service -Name $serviceName -ErrorAction SilentlyContinue) {
            throw "Service '$serviceName' is already registered. Use the existing installation upgrade workflow or remove the runtime before a fresh installation."
        }
    }
}
# During an in-place Host upgrade, the existing PostgreSQL service is
# expected to own loopback port 5432. Keep the conflict check for fresh
# installs and upgrades where that service is not currently running.
$registeredPostgresService = Get-Service -Name "SaadatClinicPostgreSQL" -ErrorAction SilentlyContinue
$existingPostgresServiceIsRunning = $isUpgrade -and $registeredPostgresService -and
    $registeredPostgresService.Status -ne "Stopped"
if (-not $existingPostgresServiceIsRunning) {
    $portProbe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 5432)
    try {
        $portProbe.Start()
    } catch {
        throw "TCP port 5432 on loopback is already in use; stop the conflicting service before installing the Host."
    } finally {
        $portProbe.Stop()
    }
}

if ($ValidateOnly) {
    Write-Host "VALID: Windows 11 x64 target; offline manifest and bundled file hashes are valid."
    Write-Host "PLAN: install private Python/PostgreSQL runtimes, loopback-only PostgreSQL, backend wheelhouse, clinic profile, and API service."
    Write-Host "PERSISTENT DATA: $dataRootFull (retained by normal uninstall)."
    return
}
if (-not $PSCmdlet.ShouldProcess($installRootFull, "Install offline Saadat Clinic Host runtime")) {
    return
}

Write-Host "[2/8] Checking Microsoft Visual C++ runtime."
Ensure-ClinicVisualCppRuntime -InstallerPath $vcRuntimeInstaller
Write-Host "[2/8] Visual C++ runtime is ready."

$environmentNames = @(
    "DJANGO_SECRET_KEY", "DATABASE_URL", "DJANGO_DEBUG", "DJANGO_ALLOWED_HOSTS",
    "DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES", "DJANGO_SECURE_SSL_REDIRECT",
    "DJANGO_SECURE_HSTS_SECONDS", "DOCUMENT_STORAGE_ROOT", "DJANGO_SETTINGS_MODULE", "PGPASSWORD"
)
$oldEnvironment = @{}
foreach ($name in $environmentNames) {
    $oldEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}
$postgresPassword = $null
$applicationPassword = $null
$djangoSecret = $null
$serviceEnvironment = $null

try {
    if ($isUpgrade) {
        # Do not stop services during validation or WhatIf. At this point the
        # bundle is verified, ShouldProcess has approved, and the VC runtime
        # prerequisite has been checked/installed.
        foreach ($serviceName in @("SaadatClinicApi", "SaadatClinicPostgreSQL")) {
            $registeredService = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
            if (-not $registeredService) { continue }

            $wrapperPath = Join-Path $serviceRoot ($serviceName + ".exe")
            if (-not (Test-Path -LiteralPath $wrapperPath -PathType Leaf)) {
                throw "Cannot safely upgrade registered service '$serviceName': its WinSW wrapper is missing."
            }
            if ($registeredService.Status -ne "Stopped") {
                Invoke-ClinicService -WrapperPath $wrapperPath -Action "stop"
            }
            Invoke-ClinicService -WrapperPath $wrapperPath -Action "uninstall"

            for ($attempt = 0; $attempt -lt 30; $attempt++) {
                if (-not (Get-Service -Name $serviceName -ErrorAction SilentlyContinue)) { break }
                Start-Sleep -Seconds 1
            }
            if (Get-Service -Name $serviceName -ErrorAction SilentlyContinue) {
                throw "Service '$serviceName' remains registered; refusing to overwrite its runtime files."
            }
        }
    }

    if ($partialPostgresData) {
        $partialDataPath = "$postgresData.incomplete-$([Guid]::NewGuid().ToString('N'))"
        Move-Item -LiteralPath $postgresData -Destination $partialDataPath
        Set-ClinicRestrictedAcl -Path $partialDataPath -Directory
        Write-Warning "An incomplete PostgreSQL initialization was preserved at $partialDataPath before retry."
    }
    foreach ($path in @($installRootFull, $dataRootFull, $logsRoot, $documentsRoot, $backupsRoot, $serviceRoot, $backendRoot)) {
        if (-not (Test-Path -LiteralPath $path)) {
            $null = New-Item -ItemType Directory -Path $path -Force
        }
    }

    Set-ClinicRuntimeReadAcl -Path $installRootFull

    if ($adminSecretExists) {
        $postgresPassword = Read-ClinicAdminSecret -Path $adminSecretFile
    } else {
        $postgresPassword = New-ClinicRandomSecret -ByteCount 48
        Write-ClinicAdminSecret -Path $adminSecretFile -Password $postgresPassword
    }

    if ($apiSecretExists) {
        $serviceEnvironment = Read-ClinicApiEnvironment -Path $secretFile
        $applicationPassword = Assert-ClinicApiEnvironment -Environment $serviceEnvironment -DocumentsRoot $documentsRoot
        $djangoSecret = $serviceEnvironment.DJANGO_SECRET_KEY
    } else {
        $applicationPassword = New-ClinicRandomSecret -ByteCount 48
        $djangoSecret = New-ClinicRandomSecret -ByteCount 64
        $databaseUrl = "postgresql://dr_saadat:$applicationPassword@127.0.0.1:5432/dr_saadat"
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

    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $hostConfig = [ordered]@{ mode = "host"; apiBaseUrl = "http://127.0.0.1:8000"; clinicName = $ClinicName; responsibleDoctorName = $ResponsibleDoctorName; clinicAddress = $ClinicAddress; clinicPhoneNumber = $ClinicPhoneNumber; timezone = $Timezone }
    [IO.File]::WriteAllText($clientConfigPath, ($hostConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" "*S-1-5-19:(OI)(CI)(M)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host configuration directory ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" "*S-1-5-19:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host configuration file ACL." }

    Write-Host "[3/8] Preparing private Python runtime."
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        $registeredPython = Get-ClinicRegisteredPythonInstall
        if ($registeredPython) {
            if ([string]::IsNullOrWhiteSpace($registeredPython.Root) -or $registeredPython.Version -ne "3.14.10") {
                throw "A registered CPython 3.14 installer/runtime was found, but an exact 3.14.10 install path could not be verified. Python setup may enter maintenance mode and cannot change its install directory; refusing to modify or uninstall the existing Python installation."
            }
            $sourceRoot = [IO.Path]::GetFullPath($registeredPython.Root).TrimEnd([IO.Path]::DirectorySeparatorChar)
            $targetRoot = [IO.Path]::GetFullPath($pythonRoot).TrimEnd([IO.Path]::DirectorySeparatorChar)
            if (-not [string]::Equals($sourceRoot, $targetRoot, [StringComparison]::OrdinalIgnoreCase)) {
                Write-Host "Found registered CPython 3.14.10; copying it into the clinic-private runtime directory."
                $null = New-Item -ItemType Directory -Path $targetRoot -Force
                foreach ($item in Get-ChildItem -LiteralPath $sourceRoot -Force) {
                    Copy-Item -LiteralPath $item.FullName -Destination $targetRoot -Recurse -Force
                }
                Set-ClinicRuntimeReadAcl -Path $targetRoot
            }
        } else {
            Write-Host "Installing private CPython 3.14.10."
            Invoke-ClinicNativeCommand -FilePath $pythonInstaller -ArgumentList @(
                "/quiet", "InstallAllUsers=1", "TargetDir=$pythonRoot", "PrependPath=0",
                "Include_launcher=0", "Include_test=0", "Include_pip=1", "Shortcuts=0"
            ) -FailureMessage "Python installation failed"
        }
    }
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        throw "Private Python runtime was not installed at the expected path."
    }
    $installedPythonVersion = & $pythonExe -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
    if ($LASTEXITCODE -ne 0 -or $installedPythonVersion.Trim() -ne "3.14.10") {
        throw "Private Python runtime must be exactly 3.14.10; found '$($installedPythonVersion.Trim())'."
    }

    Write-Host "[4/8] Preparing private PostgreSQL 18.7 runtime."
    $null = New-Item -ItemType Directory -Path $postgresRoot -Force
    $pgCtl = Get-ChildItem -LiteralPath $postgresRoot -Filter "pg_ctl.exe" -File -Recurse | Select-Object -First 1
    if (-not $pgCtl) {
        Expand-Archive -LiteralPath $postgresArchive -DestinationPath $postgresRoot -Force
        $pgCtl = Get-ChildItem -LiteralPath $postgresRoot -Filter "pg_ctl.exe" -File -Recurse | Select-Object -First 1
    }
    if (-not $pgCtl) {
        throw "PostgreSQL archive does not contain pg_ctl.exe."
    }
    $postgresBin = $pgCtl.Directory.FullName
    foreach ($binary in @("initdb.exe", "postgres.exe", "psql.exe")) {
        if (-not (Test-Path -LiteralPath (Join-Path $postgresBin $binary))) {
            throw "PostgreSQL runtime is missing $binary."
        }
    }
    $postgresVersion = & (Join-Path $postgresBin "postgres.exe") --version
    if ($LASTEXITCODE -ne 0 -or $postgresVersion -notmatch 'PostgreSQL\) 18\.7') {
        throw "Private PostgreSQL runtime must be version 18.7."
    }

    Write-Host "[5/8] Creating the backend virtual environment and installing offline wheels."
    Invoke-ClinicNativeCommand -FilePath $pythonExe -ArgumentList @(
        "-m", "venv", "--clear", (Join-Path $backendRoot "venv")
    ) -FailureMessage "Creating the backend virtual environment failed"
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
        "-m", "pip", "install", "--no-index", "--find-links", $wheelhouse, "--upgrade", "dr-saadat-backend"
    ) -FailureMessage "Offline backend wheel installation failed"

    if (-not $existingHostData) {
        Write-Host "[6/8] Initializing PostgreSQL with loopback-only network access."
        $null = New-Item -ItemType Directory -Path $secretsRoot -Force
        Set-ClinicSecretReadAcl -Path $secretsRoot -Directory
        $null = New-Item -ItemType Directory -Path $postgresData -Force
        Set-ClinicRestrictedAcl -Path $postgresData -Directory
        [IO.File]::WriteAllText($postgresPasswordFile, $postgresPassword, [Text.UTF8Encoding]::new($false))
        Set-ClinicAdminSecretAcl -Path $postgresPasswordFile
        Invoke-ClinicNativeCommand -FilePath (Join-Path $postgresBin "initdb.exe") -ArgumentList @(
            "-D", $postgresData, "-U", "postgres", "--auth=scram-sha-256",
            "--pwfile=$postgresPasswordFile", "--encoding=UTF8"
        ) -FailureMessage "PostgreSQL database initialization failed"
        Remove-Item -LiteralPath $postgresPasswordFile -Force
        $postgresConfig = Join-Path $postgresData "postgresql.conf"
        $pgHbaConfig = Join-Path $postgresData "pg_hba.conf"
        [IO.File]::AppendAllText($postgresConfig, [Environment]::NewLine + "listen_addresses = '127.0.0.1'" + [Environment]::NewLine + "port = 5432" + [Environment]::NewLine + "password_encryption = 'scram-sha-256'" + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
        [IO.File]::AppendAllText($pgHbaConfig, [Environment]::NewLine + "host all all 127.0.0.1/32 scram-sha-256" + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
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

    Copy-Item -LiteralPath $winSwSource -Destination $postgresWrapper -Force
    Copy-Item -LiteralPath $winSwSource -Destination $apiWrapper -Force
    New-ClinicWinSwConfig -Path $postgresXml -ServiceId "SaadatClinicPostgreSQL" -ServiceName "Saadat Clinic PostgreSQL" -Executable $postgresExecutable -WorkingDirectory $postgresBin -LogPath $logsRoot -StartArguments ('-D "' + $postgresData + '"') -StopExecutable (Join-Path $postgresBin "pg_ctl.exe") -StopArguments ('-D "' + $postgresData + '" -m fast stop')
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "install"
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "start"
    Wait-ClinicTcpPort -HostName "127.0.0.1" -Port 5432 -TimeoutSeconds 90

    $env:PGPASSWORD = $postgresPassword
    try {
        $psql = Join-Path $postgresBin "psql.exe"
        $roleState = (& $psql -h "127.0.0.1" -p "5432" -U "postgres" -d "postgres" -t -A -c "SELECT 1 FROM pg_roles WHERE rolname = 'dr_saadat';" | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect the application database role."
        }
        if ($roleState -eq "1") {
            $roleSql = "ALTER ROLE dr_saadat WITH LOGIN PASSWORD '$applicationPassword';"
        } else {
            $roleSql = "CREATE ROLE dr_saadat LOGIN PASSWORD '$applicationPassword';"
        }
        $null = New-Item -ItemType Directory -Path $adminSecretsRoot -Force
        Set-ClinicAdminSecretAcl -Path $adminSecretsRoot -Directory
        [IO.File]::WriteAllText($databaseProvisioningFile, $roleSql, [Text.UTF8Encoding]::new($false))
        Set-ClinicAdminSecretAcl -Path $databaseProvisioningFile
        Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
            "-h", "127.0.0.1", "-p", "5432", "-U", "postgres", "-d", "postgres",
            "-v", "ON_ERROR_STOP=1", "-f", $databaseProvisioningFile
        ) -FailureMessage "Creating/updating the application database role failed"
        Remove-Item -LiteralPath $databaseProvisioningFile -Force

        $databaseState = (& $psql -h "127.0.0.1" -p "5432" -U "postgres" -d "postgres" -t -A -c "SELECT 1 FROM pg_database WHERE datname = 'dr_saadat';" | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect the application database."
        }
        if ($databaseState -ne "1") {
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", "5432", "-U", "postgres", "-d", "postgres",
                "-v", "ON_ERROR_STOP=1", "-c", "CREATE DATABASE dr_saadat OWNER dr_saadat ENCODING 'UTF8';"
            ) -FailureMessage "Creating the application database failed"
        } else {
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", "5432", "-U", "postgres", "-d", "postgres",
                "-v", "ON_ERROR_STOP=1", "-c", "ALTER DATABASE dr_saadat OWNER TO dr_saadat;"
            ) -FailureMessage "Verifying application database ownership failed"
        }
    } finally {
        Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $databaseProvisioningFile -Force -ErrorAction SilentlyContinue
    }

    foreach ($entry in $serviceEnvironment.GetEnumerator()) {
        [Environment]::SetEnvironmentVariable($entry.Key, [string]$entry.Value, "Process")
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
    Write-Host "[7/8] Applying Django database migrations."
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
        $managePath, "migrate", "--noinput"
    ) -FailureMessage "Applying database migrations failed"

    $profileState = & $venvPython $managePath shell -c "from dr_saadat.apps.clinic.models import ClinicProfile; print('CLINIC_PROFILE_EXISTS=' + str(ClinicProfile.objects.exists()).lower())"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect existing clinic provisioning state."
    }
    if ($profileState -notcontains "CLINIC_PROFILE_EXISTS=True") {
        if ([string]::IsNullOrWhiteSpace($ClinicName)) {
            throw "Clinic profile is missing; rerun Host installation with -ClinicName to complete provisioning."
        }
        Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
            $managePath, "provision_installation", "--name", $ClinicName,
            "--responsible-doctor-name", $ResponsibleDoctorName, "--address", $ClinicAddress,
            "--phone-number", $ClinicPhoneNumber, "--timezone", $Timezone
        ) -FailureMessage "Creating the clinic installation profile failed"
    }

    $envXml = ('<env name="DR_SAADAT_SECRETS_FILE" value="{0}" /><env name="PYTHONDONTWRITEBYTECODE" value="1" />' -f [System.Security.SecurityElement]::Escape($secretFile))
    New-ClinicWinSwConfig -Path $apiXml -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API" -Executable $venvPython -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory $backendRoot -LogPath $logsRoot -EnvironmentXml $envXml -DependenciesXml "<depend>SaadatClinicPostgreSQL</depend>"
    Write-Host "[8/8] Registering API service and waiting for readiness."
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "install"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "start"
    Wait-ClinicHttpReady -Uri "http://127.0.0.1:8000/api/v1/health/ready/" -TimeoutSeconds 90

    Write-Host "Host runtime installed. Clinic data and machine-protected configuration are stored under $dataRootFull."
    Write-Host "Verify readiness with: Invoke-WebRequest http://127.0.0.1:8000/api/v1/health/ready/"
} catch {
    Write-Error "Host installation failed. Clinic data and protected recovery credentials are intentionally retained: $_"
    throw
} finally {
    Remove-Item -LiteralPath $postgresPasswordFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $databaseProvisioningFile -Force -ErrorAction SilentlyContinue
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $oldEnvironment[$name], "Process")
    }
    $postgresPassword = $null
    $applicationPassword = $null
    $djangoSecret = $null
    $serviceEnvironment = $null
}
) {
                return [pscustomobject]@{
                    Root = $null
                    Executable = $null
                    Version = $null
                    BundleRegistered = $true
                }
            }
        }
    }
    return $null
}

function Ensure-ClinicVisualCppRuntime {
    param([Parameter(Mandatory)][string]$InstallerPath)
    $requiredVersion = [version]"14.52.37029.0"
    $registryPath = "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"
    $runtime = Get-ItemProperty -LiteralPath $registryPath -ErrorAction SilentlyContinue
    $installedVersion = [version]"0.0.0.0"
    if ($runtime -and $runtime.Installed -eq 1) {
        $installedVersion = [version]::new([int]$runtime.Major, [int]$runtime.Minor, [int]$runtime.Bld, [int]$runtime.Rbld)
    }
    if ($installedVersion -ge $requiredVersion) {
        Write-Host "Microsoft Visual C++ x64 runtime $installedVersion is already installed."
        return
    }

    $fileVersion = (Get-Item -LiteralPath $InstallerPath).VersionInfo.FileVersion
    if ($fileVersion -ne "14.52.37029.0") {
        throw "The bundled Visual C++ Redistributable must be version 14.52.37029.0; found '$fileVersion'."
    }

    Write-Host "Installing the offline Microsoft Visual C++ x64 runtime."
    & $InstallerPath /install /quiet /norestart
    $exitCode = $LASTEXITCODE
    if ($exitCode -eq 3010) {
        throw "Visual C++ runtime installation requires a Windows restart. Restart Windows, then rerun the clinic installer."
    }
    if ($exitCode -ne 0 -and $exitCode -ne 1638) {
        throw "Installing the offline Visual C++ runtime failed (exit code $exitCode)."
    }

    $runtime = Get-ItemProperty -LiteralPath $registryPath -ErrorAction SilentlyContinue
    if ($runtime -and $runtime.Installed -eq 1) {
        $installedVersion = [version]::new([int]$runtime.Major, [int]$runtime.Minor, [int]$runtime.Bld, [int]$runtime.Rbld)
    }
    if ($installedVersion -lt $requiredVersion) {
        throw "The required Visual C++ x64 runtime was not installed successfully."
    }
}

Assert-ClinicWindowsHost -SkipAdministratorCheck:$ValidateOnly
Assert-ClinicInstallPaths -InstallRoot $InstallRoot -DataRoot $DataRoot

$installRootFull = [IO.Path]::GetFullPath($InstallRoot)
$dataRootFull = [IO.Path]::GetFullPath($DataRoot)
$configRoot = Join-Path $dataRootFull "config"
$secretsRoot = Join-Path $dataRootFull "secrets"
$adminSecretsRoot = Join-Path $dataRootFull "admin-secrets"
$logsRoot = Join-Path $dataRootFull "logs"
$documentsRoot = Join-Path $dataRootFull "documents"
$backupsRoot = Join-Path $dataRootFull "backups"
$postgresData = Join-Path $dataRootFull "postgresql"
$clientConfigPath = Join-Path $configRoot "client.json"
$secretFile = Join-Path $secretsRoot "api-service.dpapi"
$adminSecretFile = Join-Path $adminSecretsRoot "postgres-admin.dpapi"

$isUpgrade = $Role -eq "Auto"

if ($Role -eq "Auto") {
    if (-not (Test-Path -LiteralPath $clientConfigPath -PathType Leaf)) {
        throw "Cannot upgrade because the previous Host/Client role configuration is missing."
    }
    $previousConfig = Read-ClinicRuntimeConfig -Path $clientConfigPath
    $previousConfigProperties = @($previousConfig.PSObject.Properties.Name)
    if ($previousConfigProperties -notcontains "mode") {
        throw "The previous installation role configuration is invalid; refusing to guess."
    }
    if ($previousConfig.mode -eq "host") {
        $Role = "Host"
        if ($previousConfigProperties -contains "clinicName" -and [string]::IsNullOrWhiteSpace($ClinicName)) { $ClinicName = [string]$previousConfig.clinicName }
        if ($previousConfigProperties -contains "responsibleDoctorName" -and [string]::IsNullOrWhiteSpace($ResponsibleDoctorName)) { $ResponsibleDoctorName = [string]$previousConfig.responsibleDoctorName }
        if ($previousConfigProperties -contains "clinicAddress" -and [string]::IsNullOrWhiteSpace($ClinicAddress)) { $ClinicAddress = [string]$previousConfig.clinicAddress }
        if ($previousConfigProperties -contains "clinicPhoneNumber" -and [string]::IsNullOrWhiteSpace($ClinicPhoneNumber)) { $ClinicPhoneNumber = [string]$previousConfig.clinicPhoneNumber }
        if ($previousConfigProperties -contains "timezone" -and $previousConfig.timezone) { $Timezone = [string]$previousConfig.timezone }
    } elseif ($previousConfig.mode -eq "client" -and $previousConfigProperties -contains "apiBaseUrl" -and $previousConfig.apiBaseUrl) {
        $Role = "Client"
        $ApiBaseUrl = [string]$previousConfig.apiBaseUrl
    } else {
        throw "The previous installation role configuration is invalid; refusing to guess."
    }
}

# A Client may only claim an otherwise unconfigured machine. Missing role
# metadata is not proof that Host services or persistent data are absent.
if ($Role -eq "Client") {
    $hostServiceRegistered = @("SaadatClinicApi", "SaadatClinicPostgreSQL") |
        Where-Object { Get-Service -Name $_ -ErrorAction SilentlyContinue }
    $hostArtifactsExist = ($hostServiceRegistered.Count -gt 0) -or
        (Test-Path -LiteralPath (Join-Path $postgresData "PG_VERSION") -PathType Leaf) -or
        (Test-Path -LiteralPath $secretFile -PathType Leaf) -or
        (Test-Path -LiteralPath $adminSecretFile -PathType Leaf)
    if ($hostArtifactsExist) {
        throw "Host runtime or persistent data already exists on this machine. Refusing to configure Client mode over shared Host resources."
    }
}

# Host mode must not replace an existing Client identity or an unreadable role
# marker. A deliberate migration requires explicit removal first.
if ($Role -eq "Host" -and (Test-Path -LiteralPath $clientConfigPath -PathType Leaf)) {
    $existingRoleConfig = Read-ClinicRuntimeConfig -Path $clientConfigPath
    if ($existingRoleConfig.mode -ne "host") {
        throw "A non-Host installation already owns this machine configuration. Uninstall or migrate it explicitly before configuring Host mode."
    }
}

$bundleFull = [IO.Path]::GetFullPath($BundleRoot)
$bundleVerifier = Join-Path $PSScriptRoot "Test-OfflinePrerequisiteBundle.ps1"
if (-not (Test-Path -LiteralPath $bundleVerifier -PathType Leaf)) {
    throw "Offline prerequisite verifier is missing from the installation media."
}
& $bundleVerifier -BundleRoot $bundleFull
Write-Host "[1/8] Offline prerequisite bundle verified."
$vcRuntimeInstaller = Join-Path $bundleFull "vc_redist.x64.exe"

if ($Role -eq "Client") {
    $validatedApiOrigin = Assert-ClinicClientApiOrigin -Value $ApiBaseUrl
    if (Test-Path -LiteralPath $clientConfigPath -PathType Leaf) {
        $existingClientConfig = Read-ClinicRuntimeConfig -Path $clientConfigPath
        if ($existingClientConfig.mode -ne "client") {
            throw "A non-Client installation already owns this machine configuration. Uninstall or migrate it explicitly before configuring Client mode."
        }
    }
    if ($ValidateOnly) {
        Write-Host "VALID: Windows 11 x64 target, offline bundle, and Client HTTPS origin."
        Write-Host "PLAN: write a non-secret Client API configuration; no Host services or database will be installed."
        return
    }
    if (-not $PSCmdlet.ShouldProcess($clientConfigPath, "Write Client API configuration")) {
        return
    }
    Ensure-ClinicVisualCppRuntime -InstallerPath $vcRuntimeInstaller
    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $clientConfig = [ordered]@{ mode = "client"; apiBaseUrl = $validatedApiOrigin }
    [IO.File]::WriteAllText($clientConfigPath, ($clientConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Client configuration directory ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Client configuration file ACL." }
    Write-Host "Client configuration installed. No database or backend service was installed."
    return
}

if (([string]$ClinicName).Length -gt 200 -or ([string]$ResponsibleDoctorName).Length -gt 200 -or ([string]$ClinicAddress).Length -gt 500 -or ([string]$ClinicPhoneNumber).Length -gt 40) {
    throw "Clinic profile values exceed their supported maximum lengths."
}

$vcRuntimeInstaller = Join-Path $bundleFull "vc_redist.x64.exe"
$pythonInstaller = Join-Path $bundleFull "python-3.14.10-amd64.exe"
$postgresArchive = Join-Path $bundleFull "postgresql-18.7-1-windows-x64-binaries.zip"
$winSwSource = Join-Path $bundleFull "WinSW-x64.exe"
$wheelhouse = Join-Path $bundleFull "wheelhouse"
$pythonRoot = Join-Path $installRootFull "runtime\python"
$postgresRoot = Join-Path $installRootFull "runtime\postgresql"
$serviceRoot = Join-Path $installRootFull "services"
$backendRoot = Join-Path $installRootFull "backend"
$pythonExe = Join-Path $pythonRoot "python.exe"
$venvPython = Join-Path $backendRoot "venv\Scripts\python.exe"
$postgresWrapper = Join-Path $serviceRoot "SaadatClinicPostgreSQL.exe"
$apiWrapper = Join-Path $serviceRoot "SaadatClinicApi.exe"
$postgresXml = Join-Path $serviceRoot "SaadatClinicPostgreSQL.xml"
$apiXml = Join-Path $serviceRoot "SaadatClinicApi.xml"
$postgresPasswordFile = Join-Path $secretsRoot "postgresql-superuser.tmp"
$databaseProvisioningFile = Join-Path $adminSecretsRoot "database-provisioning.sql"
$serviceNames = @("SaadatClinicPostgreSQL", "SaadatClinicApi")
if (Test-Path -LiteralPath $postgresData -PathType Leaf) {
    throw "PostgreSQL data path exists as a file; refusing to overwrite it."
}
$partialPostgresData = (Test-Path -LiteralPath $postgresData -PathType Container) -and
    -not (Test-Path -LiteralPath (Join-Path $postgresData "PG_VERSION") -PathType Leaf)
$existingHostData = Test-Path -LiteralPath (Join-Path $postgresData "PG_VERSION") -PathType Leaf
$adminSecretExists = Test-Path -LiteralPath $adminSecretFile -PathType Leaf
$apiSecretExists = Test-Path -LiteralPath $secretFile -PathType Leaf

if (-not $existingHostData -and [string]::IsNullOrWhiteSpace($ClinicName)) {
    throw "First-time Host installation requires -ClinicName."
}
if (($existingHostData -or $apiSecretExists) -and -not $adminSecretExists) {
    throw "PostgreSQL data or API configuration exists without the protected administrator recovery secret. Refusing to reset database credentials."
}
if (-not $isUpgrade) {
    foreach ($serviceName in $serviceNames) {
        if (Get-Service -Name $serviceName -ErrorAction SilentlyContinue) {
            throw "Service '$serviceName' is already registered. Use the existing installation upgrade workflow or remove the runtime before a fresh installation."
        }
    }
}
# During an in-place Host upgrade, the existing PostgreSQL service is
# expected to own loopback port 5432. Keep the conflict check for fresh
# installs and upgrades where that service is not currently running.
$registeredPostgresService = Get-Service -Name "SaadatClinicPostgreSQL" -ErrorAction SilentlyContinue
$existingPostgresServiceIsRunning = $isUpgrade -and $registeredPostgresService -and
    $registeredPostgresService.Status -ne "Stopped"
if (-not $existingPostgresServiceIsRunning) {
    $portProbe = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 5432)
    try {
        $portProbe.Start()
    } catch {
        throw "TCP port 5432 on loopback is already in use; stop the conflicting service before installing the Host."
    } finally {
        $portProbe.Stop()
    }
}

if ($ValidateOnly) {
    Write-Host "VALID: Windows 11 x64 target; offline manifest and bundled file hashes are valid."
    Write-Host "PLAN: install private Python/PostgreSQL runtimes, loopback-only PostgreSQL, backend wheelhouse, clinic profile, and API service."
    Write-Host "PERSISTENT DATA: $dataRootFull (retained by normal uninstall)."
    return
}
if (-not $PSCmdlet.ShouldProcess($installRootFull, "Install offline Saadat Clinic Host runtime")) {
    return
}

Write-Host "[2/8] Checking Microsoft Visual C++ runtime."
Ensure-ClinicVisualCppRuntime -InstallerPath $vcRuntimeInstaller
Write-Host "[2/8] Visual C++ runtime is ready."

$environmentNames = @(
    "DJANGO_SECRET_KEY", "DATABASE_URL", "DJANGO_DEBUG", "DJANGO_ALLOWED_HOSTS",
    "DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES", "DJANGO_SECURE_SSL_REDIRECT",
    "DJANGO_SECURE_HSTS_SECONDS", "DOCUMENT_STORAGE_ROOT", "DJANGO_SETTINGS_MODULE", "PGPASSWORD"
)
$oldEnvironment = @{}
foreach ($name in $environmentNames) {
    $oldEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}
$postgresPassword = $null
$applicationPassword = $null
$djangoSecret = $null
$serviceEnvironment = $null

try {
    if ($isUpgrade) {
        # Do not stop services during validation or WhatIf. At this point the
        # bundle is verified, ShouldProcess has approved, and the VC runtime
        # prerequisite has been checked/installed.
        foreach ($serviceName in @("SaadatClinicApi", "SaadatClinicPostgreSQL")) {
            $registeredService = Get-Service -Name $serviceName -ErrorAction SilentlyContinue
            if (-not $registeredService) { continue }

            $wrapperPath = Join-Path $serviceRoot ($serviceName + ".exe")
            if (-not (Test-Path -LiteralPath $wrapperPath -PathType Leaf)) {
                throw "Cannot safely upgrade registered service '$serviceName': its WinSW wrapper is missing."
            }
            if ($registeredService.Status -ne "Stopped") {
                Invoke-ClinicService -WrapperPath $wrapperPath -Action "stop"
            }
            Invoke-ClinicService -WrapperPath $wrapperPath -Action "uninstall"

            for ($attempt = 0; $attempt -lt 30; $attempt++) {
                if (-not (Get-Service -Name $serviceName -ErrorAction SilentlyContinue)) { break }
                Start-Sleep -Seconds 1
            }
            if (Get-Service -Name $serviceName -ErrorAction SilentlyContinue) {
                throw "Service '$serviceName' remains registered; refusing to overwrite its runtime files."
            }
        }
    }

    if ($partialPostgresData) {
        $partialDataPath = "$postgresData.incomplete-$([Guid]::NewGuid().ToString('N'))"
        Move-Item -LiteralPath $postgresData -Destination $partialDataPath
        Set-ClinicRestrictedAcl -Path $partialDataPath -Directory
        Write-Warning "An incomplete PostgreSQL initialization was preserved at $partialDataPath before retry."
    }
    foreach ($path in @($installRootFull, $dataRootFull, $logsRoot, $documentsRoot, $backupsRoot, $serviceRoot, $backendRoot)) {
        if (-not (Test-Path -LiteralPath $path)) {
            $null = New-Item -ItemType Directory -Path $path -Force
        }
    }

    Set-ClinicRuntimeReadAcl -Path $installRootFull

    if ($adminSecretExists) {
        $postgresPassword = Read-ClinicAdminSecret -Path $adminSecretFile
    } else {
        $postgresPassword = New-ClinicRandomSecret -ByteCount 48
        Write-ClinicAdminSecret -Path $adminSecretFile -Password $postgresPassword
    }

    if ($apiSecretExists) {
        $serviceEnvironment = Read-ClinicApiEnvironment -Path $secretFile
        $applicationPassword = Assert-ClinicApiEnvironment -Environment $serviceEnvironment -DocumentsRoot $documentsRoot
        $djangoSecret = $serviceEnvironment.DJANGO_SECRET_KEY
    } else {
        $applicationPassword = New-ClinicRandomSecret -ByteCount 48
        $djangoSecret = New-ClinicRandomSecret -ByteCount 64
        $databaseUrl = "postgresql://dr_saadat:$applicationPassword@127.0.0.1:5432/dr_saadat"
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

    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $hostConfig = [ordered]@{ mode = "host"; apiBaseUrl = "http://127.0.0.1:8000"; clinicName = $ClinicName; responsibleDoctorName = $ResponsibleDoctorName; clinicAddress = $ClinicAddress; clinicPhoneNumber = $ClinicPhoneNumber; timezone = $Timezone }
    [IO.File]::WriteAllText($clientConfigPath, ($hostConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" "*S-1-5-19:(OI)(CI)(M)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host configuration directory ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" "*S-1-5-19:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host configuration file ACL." }

    Write-Host "[3/8] Preparing private Python runtime."
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        $registeredPython = Get-ClinicRegisteredPythonInstall
        if ($registeredPython) {
            if ([string]::IsNullOrWhiteSpace($registeredPython.Root) -or $registeredPython.Version -ne "3.14.10") {
                throw "A registered CPython 3.14 installer/runtime was found, but an exact 3.14.10 install path could not be verified. Python setup may enter maintenance mode and cannot change its install directory; refusing to modify or uninstall the existing Python installation."
            }
            $sourceRoot = [IO.Path]::GetFullPath($registeredPython.Root).TrimEnd([IO.Path]::DirectorySeparatorChar)
            $targetRoot = [IO.Path]::GetFullPath($pythonRoot).TrimEnd([IO.Path]::DirectorySeparatorChar)
            if (-not [string]::Equals($sourceRoot, $targetRoot, [StringComparison]::OrdinalIgnoreCase)) {
                Write-Host "Found registered CPython 3.14.10; copying it into the clinic-private runtime directory."
                $null = New-Item -ItemType Directory -Path $targetRoot -Force
                foreach ($item in Get-ChildItem -LiteralPath $sourceRoot -Force) {
                    Copy-Item -LiteralPath $item.FullName -Destination $targetRoot -Recurse -Force
                }
                Set-ClinicRuntimeReadAcl -Path $targetRoot
            }
        } else {
            Write-Host "Installing private CPython 3.14.10."
            Invoke-ClinicNativeCommand -FilePath $pythonInstaller -ArgumentList @(
                "/quiet", "InstallAllUsers=1", "TargetDir=$pythonRoot", "PrependPath=0",
                "Include_launcher=0", "Include_test=0", "Include_pip=1", "Shortcuts=0"
            ) -FailureMessage "Python installation failed"
        }
    }
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        throw "Private Python runtime was not installed at the expected path."
    }
    $installedPythonVersion = & $pythonExe -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
    if ($LASTEXITCODE -ne 0 -or $installedPythonVersion.Trim() -ne "3.14.10") {
        throw "Private Python runtime must be exactly 3.14.10; found '$($installedPythonVersion.Trim())'."
    }

    Write-Host "[4/8] Preparing private PostgreSQL 18.7 runtime."
    $null = New-Item -ItemType Directory -Path $postgresRoot -Force
    $pgCtl = Get-ChildItem -LiteralPath $postgresRoot -Filter "pg_ctl.exe" -File -Recurse | Select-Object -First 1
    if (-not $pgCtl) {
        Expand-Archive -LiteralPath $postgresArchive -DestinationPath $postgresRoot -Force
        $pgCtl = Get-ChildItem -LiteralPath $postgresRoot -Filter "pg_ctl.exe" -File -Recurse | Select-Object -First 1
    }
    if (-not $pgCtl) {
        throw "PostgreSQL archive does not contain pg_ctl.exe."
    }
    $postgresBin = $pgCtl.Directory.FullName
    foreach ($binary in @("initdb.exe", "postgres.exe", "psql.exe")) {
        if (-not (Test-Path -LiteralPath (Join-Path $postgresBin $binary))) {
            throw "PostgreSQL runtime is missing $binary."
        }
    }
    $postgresVersion = & (Join-Path $postgresBin "postgres.exe") --version
    if ($LASTEXITCODE -ne 0 -or $postgresVersion -notmatch 'PostgreSQL\) 18\.7') {
        throw "Private PostgreSQL runtime must be version 18.7."
    }

    Write-Host "[5/8] Creating the backend virtual environment and installing offline wheels."
    Invoke-ClinicNativeCommand -FilePath $pythonExe -ArgumentList @(
        "-m", "venv", "--clear", (Join-Path $backendRoot "venv")
    ) -FailureMessage "Creating the backend virtual environment failed"
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
        "-m", "pip", "install", "--no-index", "--find-links", $wheelhouse, "--upgrade", "dr-saadat-backend"
    ) -FailureMessage "Offline backend wheel installation failed"

    if (-not $existingHostData) {
        Write-Host "[6/8] Initializing PostgreSQL with loopback-only network access."
        $null = New-Item -ItemType Directory -Path $secretsRoot -Force
        Set-ClinicSecretReadAcl -Path $secretsRoot -Directory
        $null = New-Item -ItemType Directory -Path $postgresData -Force
        Set-ClinicRestrictedAcl -Path $postgresData -Directory
        [IO.File]::WriteAllText($postgresPasswordFile, $postgresPassword, [Text.UTF8Encoding]::new($false))
        Set-ClinicAdminSecretAcl -Path $postgresPasswordFile
        Invoke-ClinicNativeCommand -FilePath (Join-Path $postgresBin "initdb.exe") -ArgumentList @(
            "-D", $postgresData, "-U", "postgres", "--auth=scram-sha-256",
            "--pwfile=$postgresPasswordFile", "--encoding=UTF8"
        ) -FailureMessage "PostgreSQL database initialization failed"
        Remove-Item -LiteralPath $postgresPasswordFile -Force
        $postgresConfig = Join-Path $postgresData "postgresql.conf"
        $pgHbaConfig = Join-Path $postgresData "pg_hba.conf"
        [IO.File]::AppendAllText($postgresConfig, [Environment]::NewLine + "listen_addresses = '127.0.0.1'" + [Environment]::NewLine + "port = 5432" + [Environment]::NewLine + "password_encryption = 'scram-sha-256'" + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
        [IO.File]::AppendAllText($pgHbaConfig, [Environment]::NewLine + "host all all 127.0.0.1/32 scram-sha-256" + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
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

    Copy-Item -LiteralPath $winSwSource -Destination $postgresWrapper -Force
    Copy-Item -LiteralPath $winSwSource -Destination $apiWrapper -Force
    New-ClinicWinSwConfig -Path $postgresXml -ServiceId "SaadatClinicPostgreSQL" -ServiceName "Saadat Clinic PostgreSQL" -Executable $postgresExecutable -WorkingDirectory $postgresBin -LogPath $logsRoot -StartArguments ('-D "' + $postgresData + '"') -StopExecutable (Join-Path $postgresBin "pg_ctl.exe") -StopArguments ('-D "' + $postgresData + '" -m fast stop')
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "install"
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "start"
    Wait-ClinicTcpPort -HostName "127.0.0.1" -Port 5432 -TimeoutSeconds 90

    $env:PGPASSWORD = $postgresPassword
    try {
        $psql = Join-Path $postgresBin "psql.exe"
        $roleState = (& $psql -h "127.0.0.1" -p "5432" -U "postgres" -d "postgres" -t -A -c "SELECT 1 FROM pg_roles WHERE rolname = 'dr_saadat';" | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect the application database role."
        }
        if ($roleState -eq "1") {
            $roleSql = "ALTER ROLE dr_saadat WITH LOGIN PASSWORD '$applicationPassword';"
        } else {
            $roleSql = "CREATE ROLE dr_saadat LOGIN PASSWORD '$applicationPassword';"
        }
        $null = New-Item -ItemType Directory -Path $adminSecretsRoot -Force
        Set-ClinicAdminSecretAcl -Path $adminSecretsRoot -Directory
        [IO.File]::WriteAllText($databaseProvisioningFile, $roleSql, [Text.UTF8Encoding]::new($false))
        Set-ClinicAdminSecretAcl -Path $databaseProvisioningFile
        Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
            "-h", "127.0.0.1", "-p", "5432", "-U", "postgres", "-d", "postgres",
            "-v", "ON_ERROR_STOP=1", "-f", $databaseProvisioningFile
        ) -FailureMessage "Creating/updating the application database role failed"
        Remove-Item -LiteralPath $databaseProvisioningFile -Force

        $databaseState = (& $psql -h "127.0.0.1" -p "5432" -U "postgres" -d "postgres" -t -A -c "SELECT 1 FROM pg_database WHERE datname = 'dr_saadat';" | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect the application database."
        }
        if ($databaseState -ne "1") {
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", "5432", "-U", "postgres", "-d", "postgres",
                "-v", "ON_ERROR_STOP=1", "-c", "CREATE DATABASE dr_saadat OWNER dr_saadat ENCODING 'UTF8';"
            ) -FailureMessage "Creating the application database failed"
        } else {
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", "5432", "-U", "postgres", "-d", "postgres",
                "-v", "ON_ERROR_STOP=1", "-c", "ALTER DATABASE dr_saadat OWNER TO dr_saadat;"
            ) -FailureMessage "Verifying application database ownership failed"
        }
    } finally {
        Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
        Remove-Item -LiteralPath $databaseProvisioningFile -Force -ErrorAction SilentlyContinue
    }

    foreach ($entry in $serviceEnvironment.GetEnumerator()) {
        [Environment]::SetEnvironmentVariable($entry.Key, [string]$entry.Value, "Process")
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
    Write-Host "[7/8] Applying Django database migrations."
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
        $managePath, "migrate", "--noinput"
    ) -FailureMessage "Applying database migrations failed"

    $profileState = & $venvPython $managePath shell -c "from dr_saadat.apps.clinic.models import ClinicProfile; print('CLINIC_PROFILE_EXISTS=' + str(ClinicProfile.objects.exists()).lower())"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect existing clinic provisioning state."
    }
    if ($profileState -notcontains "CLINIC_PROFILE_EXISTS=True") {
        if ([string]::IsNullOrWhiteSpace($ClinicName)) {
            throw "Clinic profile is missing; rerun Host installation with -ClinicName to complete provisioning."
        }
        Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
            $managePath, "provision_installation", "--name", $ClinicName,
            "--responsible-doctor-name", $ResponsibleDoctorName, "--address", $ClinicAddress,
            "--phone-number", $ClinicPhoneNumber, "--timezone", $Timezone
        ) -FailureMessage "Creating the clinic installation profile failed"
    }

    $envXml = ('<env name="DR_SAADAT_SECRETS_FILE" value="{0}" /><env name="PYTHONDONTWRITEBYTECODE" value="1" />' -f [System.Security.SecurityElement]::Escape($secretFile))
    New-ClinicWinSwConfig -Path $apiXml -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API" -Executable $venvPython -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory $backendRoot -LogPath $logsRoot -EnvironmentXml $envXml -DependenciesXml "<depend>SaadatClinicPostgreSQL</depend>"
    Write-Host "[8/8] Registering API service and waiting for readiness."
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "install"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "start"
    Wait-ClinicHttpReady -Uri "http://127.0.0.1:8000/api/v1/health/ready/" -TimeoutSeconds 90

    Write-Host "Host runtime installed. Clinic data and machine-protected configuration are stored under $dataRootFull."
    Write-Host "Verify readiness with: Invoke-WebRequest http://127.0.0.1:8000/api/v1/health/ready/"
} catch {
    Write-Error "Host installation failed. Clinic data and protected recovery credentials are intentionally retained: $_"
    throw
} finally {
    Remove-Item -LiteralPath $postgresPasswordFile -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath $databaseProvisioningFile -Force -ErrorAction SilentlyContinue
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
    foreach ($name in $environmentNames) {
        [Environment]::SetEnvironmentVariable($name, $oldEnvironment[$name], "Process")
    }
    $postgresPassword = $null
    $applicationPassword = $null
    $djangoSecret = $null
    $serviceEnvironment = $null
}
