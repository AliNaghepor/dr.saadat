[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory)][ValidateSet("Host", "Client", "Auto")][string]$Role,
    [string]$ApiBaseUrl,
    [string]$ClinicName,
    [string]$ResponsibleDoctorName = "",
    [string]$ClinicAddress = "",
    [string]$ClinicPhoneNumber = "",
    [string]$Timezone = "Asia/Tehran",
    [string]$InstallRoot = "",
    [string]$DataRoot = "$env:ProgramData\SaadatClinic",
    [string]$BundleRoot = "",
    [switch]$ValidateOnly
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

# Script automatic variables are not reliably populated while parameter defaults
# are being evaluated by Windows PowerShell 5.1. Resolve the default only after
# the param block, when the script root is available.
if ([string]::IsNullOrWhiteSpace($BundleRoot)) {
    $BundleRoot = Join-Path $PSScriptRoot "..\..\artifacts\offline"
}

Import-Module (Join-Path $PSScriptRoot "ClinicRuntime.Common.psm1") -Force
if ([string]::IsNullOrWhiteSpace($InstallRoot)) {
    $InstallRoot = Join-Path (Get-ClinicProgramFilesRoot) "SaadatClinic"
}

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

function Set-ClinicPostgresRuntimeReadAcl {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        throw "Cannot grant PostgreSQL runtime access on a missing directory: $Path"
    }
    # initdb re-executes itself with a restricted token that drops Administrators.
    # Keep PostgreSQL binaries readable/executable by the remaining Users group.
    & icacls.exe $Path /grant '*S-1-5-32-545:(OI)(CI)(RX)' /C
    if ($LASTEXITCODE -ne 0) {
        throw "Could not grant the restricted PostgreSQL bootstrap token read/execute access to $Path."
    }
}

function Invoke-ClinicService {
    param([Parameter(Mandatory)][string]$WrapperPath, [Parameter(Mandatory)][string]$Action)
    & $WrapperPath $Action
    if ($LASTEXITCODE -ne 0) {
        throw "WinSW action '$Action' failed for '$WrapperPath' (exit code $LASTEXITCODE)."
    }
}

function Invoke-ClinicPostgresInitDb {
    param(
        [Parameter(Mandatory)][string]$Executable,
        [Parameter(Mandatory)][string]$DataDirectory,
        [Parameter(Mandatory)][string]$PasswordFile
    )

    # PostgreSQL refuses initdb when the caller belongs to the local
    # Administrators group. Run the one-time bootstrap as the same
    # unprivileged identity used by the installed database service.
    $taskName = "SaadatClinic-PostgresInit-" + [Guid]::NewGuid().ToString("N")
    $arguments = '-D "' + $DataDirectory + '" -U "postgres" --auth=scram-sha-256 --pwfile="' + $PasswordFile + '" --encoding=UTF8'
    $action = New-ScheduledTaskAction -Execute $Executable -Argument $arguments -WorkingDirectory (Split-Path -Parent $Executable)
    $principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\LOCAL SERVICE" -LogonType ServiceAccount -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 10) -StartWhenAvailable
    $task = New-ScheduledTask -Action $action -Principal $principal -Settings $settings
    $startedAt = [DateTime]::Now

    try {
        Register-ScheduledTask -TaskName $taskName -InputObject $task -Force | Out-Null
        Start-ScheduledTask -TaskName $taskName

        $deadline = [DateTime]::Now.AddMinutes(10)
        do {
            Start-Sleep -Seconds 1
            $taskState = Get-ScheduledTask -TaskName $taskName -ErrorAction Stop
            $taskInfo = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction Stop
            if ($taskInfo.LastRunTime -gt $startedAt.AddSeconds(-2) -and $taskState.State -ne "Running") {
                if ($taskInfo.LastTaskResult -ne 0) {
                    throw "PostgreSQL initialization under LocalService failed (task result $($taskInfo.LastTaskResult))."
                }
                return
            }
        } while ([DateTime]::Now -lt $deadline)

        throw "Timed out waiting for PostgreSQL initialization under LocalService."
    } finally {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
    }
}

function Get-ClinicPostgresConfigValue {
    param(
        [Parameter(Mandatory)][string]$Executable,
        [Parameter(Mandatory)][string]$DataDirectory,
        [Parameter(Mandatory)][ValidateSet("listen_addresses", "port")][string]$Setting
    )

    # postgres.exe -C starts PostgreSQL code and, like the server itself,
    # refuses to run from an elevated Administrators token. Query settings
    # under the unprivileged LocalService identity used by the database service.
    $taskName = "SaadatClinic-PostgresConfig-" + [Guid]::NewGuid().ToString("N")
    $diagnosticId = [Guid]::NewGuid().ToString("N")
    $outputFile = Join-Path $DataDirectory ("postgres-config-" + $diagnosticId + ".out")
    $errorFile = Join-Path $DataDirectory ("postgres-config-" + $diagnosticId + ".err")
    $exitFile = Join-Path $DataDirectory ("postgres-config-" + $diagnosticId + ".exit")
    $escapedExecutable = $Executable.Replace("'", "''")
    $escapedDataDirectory = $DataDirectory.Replace("'", "''")
    $escapedOutputFile = $outputFile.Replace("'", "''")
    $escapedErrorFile = $errorFile.Replace("'", "''")
    $escapedExitFile = $exitFile.Replace("'", "''")
    # Keep native stdout/stderr separate; avoid merging native error records
    # into the PowerShell success pipeline under Windows PowerShell 5.1.
    $command = '& ''{0}'' -D ''{1}'' -C ''{2}'' 1> ''{3}'' 2> ''{4}''; $exitCode = $LASTEXITCODE; [IO.File]::WriteAllText(''{5}'', [string]$exitCode); exit $exitCode' -f $escapedExecutable, $escapedDataDirectory, $Setting, $escapedOutputFile, $escapedErrorFile, $escapedExitFile
    $encodedCommand = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($command))
    $powerShell = Join-Path $PSHOME "powershell.exe"
    $action = New-ScheduledTaskAction -Execute $powerShell -Argument "-NoProfile -NonInteractive -ExecutionPolicy Bypass -EncodedCommand $encodedCommand"
    $principal = New-ScheduledTaskPrincipal -UserId "NT AUTHORITY\LOCAL SERVICE" -LogonType ServiceAccount -RunLevel Limited
    $settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 2) -StartWhenAvailable
    $task = New-ScheduledTask -Action $action -Principal $principal -Settings $settings

    try {
        Register-ScheduledTask -TaskName $taskName -InputObject $task -Force | Out-Null
        Start-ScheduledTask -TaskName $taskName
        $deadline = [DateTime]::Now.AddMinutes(2)
        do {
            Start-Sleep -Seconds 1
            if (Test-Path -LiteralPath $exitFile -PathType Leaf) {
                $exitCodeText = [IO.File]::ReadAllText($exitFile).Trim()
                $exitCode = 1
                if (-not [int]::TryParse($exitCodeText, [ref]$exitCode)) {
                    throw "PostgreSQL configuration query '$Setting' returned an invalid exit status."
                }
                if ($exitCode -ne 0) {
                    $detail = if (Test-Path -LiteralPath $errorFile -PathType Leaf) { [IO.File]::ReadAllText($errorFile).Trim() } else { "No error output was captured." }
                    throw "PostgreSQL configuration query '$Setting' under LocalService failed (exit code $exitCode): $detail"
                }
                if (-not (Test-Path -LiteralPath $outputFile -PathType Leaf)) {
                    throw "PostgreSQL configuration query '$Setting' produced no standard output under LocalService."
                }
                return [IO.File]::ReadAllText($outputFile).Trim()
            }

            $taskState = Get-ScheduledTask -TaskName $taskName -ErrorAction Stop
            $taskInfo = Get-ScheduledTaskInfo -TaskName $taskName -ErrorAction Stop
            if ($taskInfo.LastRunTime -gt [DateTime]::MinValue -and $taskState.State -ne "Running") {
                $detail = if (Test-Path -LiteralPath $errorFile -PathType Leaf) { [IO.File]::ReadAllText($errorFile).Trim() } else { "The task ended without writing its exit status." }
                throw "PostgreSQL configuration task ended without a result marker (task result $($taskInfo.LastTaskResult)): $detail"
            }
        } while ([DateTime]::Now -lt $deadline)
        throw "Timed out waiting for PostgreSQL configuration query '$Setting' under LocalService."
    } finally {
        Unregister-ScheduledTask -TaskName $taskName -Confirm:$false -ErrorAction SilentlyContinue
        foreach ($temporaryFile in @($outputFile, $errorFile, $exitFile)) {
            Remove-Item -LiteralPath $temporaryFile -Force -ErrorAction SilentlyContinue
        }
    }
}

function Set-ClinicPostgresNetworkConfig {
    param([Parameter(Mandatory)][string]$Path, [Parameter(Mandatory)][ValidateRange(1, 65535)][int]$Port)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "PostgreSQL configuration file is missing: $Path"
    }

    $originalContent = [IO.File]::ReadAllText($Path)
    $managedBlockPattern = '(?ms)^# BEGIN SAADAT CLINIC MANAGED NETWORK SETTINGS\r?\n.*?^# END SAADAT CLINIC MANAGED NETWORK SETTINGS(?:\r?\n|$)'
    $updatedContent = [regex]::Replace($originalContent, $managedBlockPattern, '').TrimEnd()
    $managedBlock = @"
# BEGIN SAADAT CLINIC MANAGED NETWORK SETTINGS
listen_addresses = '127.0.0.1'
port = $Port
password_encryption = 'scram-sha-256'
# END SAADAT CLINIC MANAGED NETWORK SETTINGS
"@
    $updatedContent = $updatedContent + [Environment]::NewLine + $managedBlock + [Environment]::NewLine

    if ($updatedContent -cne $originalContent) {
        $backupPath = $Path + ".pre-saadat-network-" + [Guid]::NewGuid().ToString("N") + ".bak"
        Copy-Item -LiteralPath $Path -Destination $backupPath
        [IO.File]::WriteAllText($Path, $updatedContent, [Text.UTF8Encoding]::new($false))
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

function Set-ClinicPostgresDataBootstrapAcl {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Container)) {
        throw "Cannot grant PostgreSQL bootstrap access to a missing data directory."
    }

    # The one-time initdb task runs as LocalService, which already receives
    # Full Control from the restricted data ACL. Keep temporary installer access
    # as well so elevated setup can recover the directory if bootstrap fails.
    $installingUserSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if ([string]::IsNullOrWhiteSpace($installingUserSid)) {
        throw "Could not determine the installing account SID for PostgreSQL data-directory bootstrap."
    }
    & icacls.exe $Path /grant "*$($installingUserSid):(OI)(CI)(F)" /C
    if ($LASTEXITCODE -ne 0) {
        throw "Could not grant the installing account temporary PostgreSQL data-directory access."
    }
}

function Set-ClinicPostgresPasswordDirectoryBootstrapAcl {
    param([Parameter(Mandatory)][string]$DirectoryPath)
    if (-not (Test-Path -LiteralPath $DirectoryPath -PathType Container)) {
        throw "Cannot grant PostgreSQL bootstrap access to a missing password directory."
    }

    # Set-ClinicSecretReadAcl removes inherited installer permissions. Restore
    # traversal only for the current installer SID before creating the temp file.
    $installingUserSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if ([string]::IsNullOrWhiteSpace($installingUserSid)) {
        throw "Could not determine the installing account SID for PostgreSQL bootstrap."
    }
    & icacls.exe $DirectoryPath /grant "*$($installingUserSid):(M)" /C
    if ($LASTEXITCODE -ne 0) {
        throw "Could not grant the installing account traversal access to the PostgreSQL password directory."
    }

    # Remove only stale plaintext bootstrap files left by interrupted installer runs.
    $stalePasswordFiles = @(Get-ChildItem -LiteralPath $DirectoryPath -Filter "postgresql-superuser-*.tmp" -File -ErrorAction Stop)
    foreach ($stalePasswordFile in $stalePasswordFiles) {
        # A previous installer run may have left this plaintext file with an
        # owner/DACL that still blocks deletion after a simple DELETE grant.
        # Take ownership as the elevated installer, grant full control, then delete.
        & icacls.exe $stalePasswordFile.FullName /setowner "*$installingUserSid" /C
        if ($LASTEXITCODE -ne 0) {
            throw "Could not take ownership of a stale PostgreSQL bootstrap password file."
        }
        & icacls.exe $stalePasswordFile.FullName /grant:r "*$($installingUserSid):(F)" /C
        if ($LASTEXITCODE -ne 0) {
            throw "Could not grant cleanup access to a stale PostgreSQL bootstrap password file."
        }
        Remove-Item -LiteralPath $stalePasswordFile.FullName -Force -ErrorAction Stop
    }
}

function Set-ClinicPostgresPasswordFileAcl {
    param(
        [Parameter(Mandatory)][string]$DirectoryPath,
        [Parameter(Mandatory)][string]$FilePath
    )
    if (-not (Test-Path -LiteralPath $DirectoryPath -PathType Container) -or
        -not (Test-Path -LiteralPath $FilePath -PathType Leaf)) {
        throw "Cannot grant PostgreSQL bootstrap access to a missing password-file path."
    }

    # initdb runs as LocalService through Task Scheduler, not as the elevated
    # installer. Grant LocalService read access to the bootstrap password and
    # retain installer Full Control for deterministic cleanup. Both grants are
    # temporary; the secrets directory ACL is restored immediately afterward.
    $installingUserSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    if ([string]::IsNullOrWhiteSpace($installingUserSid)) {
        throw "Could not determine the installing account SID for PostgreSQL bootstrap."
    }
    & icacls.exe $DirectoryPath /grant "*$($installingUserSid):(RX)" /C
    if ($LASTEXITCODE -ne 0) {
        throw "Could not grant the installing account traversal access to the PostgreSQL password directory."
    }
    & icacls.exe $FilePath /grant:r "*S-1-5-19:(R)" "*$($installingUserSid):(F)" /C
    if ($LASTEXITCODE -ne 0) {
        throw "Could not grant LocalService read access and installer cleanup access to the temporary PostgreSQL password file."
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
    }}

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

function Assert-ClinicLicenseBase64Key {
    param([Parameter(Mandatory)][string]$Value)
    try { $bytes = [Convert]::FromBase64String($Value) }
    catch { throw "Invalid license key encoding." }
    if ($bytes.Length -ne 32 -or [Convert]::ToBase64String($bytes) -cne $Value) {
        throw "Invalid license key length or encoding."
    }
    [Array]::Clear($bytes, 0, $bytes.Length)
}

function New-ClinicLicenseSecret {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
        return [Convert]::ToBase64String($bytes)
    } finally {
        $rng.Dispose()
        [Array]::Clear($bytes, 0, $bytes.Length)
    }
}

function Read-ClinicReleaseLicensePolicy {
    param([Parameter(Mandatory)][string]$Path)
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "The vendor public-key and clock policy file is missing from the release."
    }
    if ((Get-Item -LiteralPath $Path).Length -gt 16384) {
        throw "License release policy exceeds the maximum size."
    }
    $policy = Get-Content -LiteralPath $Path -Raw -Encoding UTF8 | ConvertFrom-Json
    $names = @($policy.PSObject.Properties.Name)
    if ($names.Count -ne 2 -or $names -cnotcontains "public_keys" -or
        $names -cnotcontains "clock_tolerance_seconds") {
        throw "License policy requires public_keys and explicit clock_tolerance_seconds only."
    }
    if ($policy.public_keys -isnot [PSCustomObject] -or
        @($policy.public_keys.PSObject.Properties).Count -lt 1) {
        throw "No vendor public keys are configured."
    }
    foreach ($entry in $policy.public_keys.PSObject.Properties) {
        if ($entry.Name -cnotmatch '^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}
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
    $databaseUrlMatch = [regex]::Match([string]$Environment.DATABASE_URL, '^postgresql://dr_saadat:(?<password>[A-Za-z0-9_-]+)@127\.0\.0\.1:(?<port>[0-9]{1,5})/dr_saadat$')
    if (-not $databaseUrlMatch.Success) {
        throw "Protected database URL must use the local PostgreSQL role and loopback endpoint."
    }
    $databasePort = [int]$databaseUrlMatch.Groups["port"].Value
    if ($databasePort -lt 1 -or $databasePort -gt 65535 -or
        [string]::IsNullOrWhiteSpace($Environment.DJANGO_SECRET_KEY) -or
        $Environment.DJANGO_DEBUG -ne "false" -or
        $Environment.DJANGO_ALLOWED_HOSTS -ne "127.0.0.1,localhost" -or
        $Environment.DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES -ne "true" -or
        $Environment.DJANGO_SECURE_SSL_REDIRECT -ne "false" -or
        $Environment.DJANGO_SECURE_HSTS_SECONDS -ne "0" -or
        $Environment.DJANGO_SETTINGS_MODULE -ne "dr_saadat.config.settings" -or
        -not [string]::Equals([string]$Environment.DOCUMENT_STORAGE_ROOT, $DocumentsRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Protected Host environment does not satisfy the loopback-only production security contract."
    }
    return $databaseUrlMatch.Groups["password"].Value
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
    # Start-Process returns the child exit code explicitly. Do not rely on
    # $LASTEXITCODE here: this function can run before any native command has
    # initialized that automatic variable in a StrictMode PowerShell 5.1 host.
    $visualCppProcess = Start-Process `
        -FilePath $InstallerPath `
        -ArgumentList @("/install", "/quiet", "/norestart") `
        -Wait `
        -PassThru `
        -WindowStyle Hidden `
        -ErrorAction Stop
    if ($null -eq $visualCppProcess) {
        throw "The Visual C++ Redistributable process did not return an exit status."
    }
    $exitCode = [int]$visualCppProcess.ExitCode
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

# Re-running setup in Host mode on a machine that already belongs to this
# installation is a repair/upgrade operation, not a second fresh install.
# Recover the saved clinic profile and enter the same guarded service migration
# path used by installer-driven application upgrades.
if ($Role -eq "Host" -and (Test-Path -LiteralPath $clientConfigPath -PathType Leaf)) {
    $existingHostConfig = Read-ClinicRuntimeConfig -Path $clientConfigPath
    if ($existingHostConfig.mode -eq "host") {
        $existingHostProperties = @($existingHostConfig.PSObject.Properties.Name)
        if ($existingHostProperties -contains "clinicName") { $ClinicName = [string]$existingHostConfig.clinicName }
        if ($existingHostProperties -contains "responsibleDoctorName") { $ResponsibleDoctorName = [string]$existingHostConfig.responsibleDoctorName }
        if ($existingHostProperties -contains "clinicAddress") { $ClinicAddress = [string]$existingHostConfig.clinicAddress }
        if ($existingHostProperties -contains "clinicPhoneNumber") { $ClinicPhoneNumber = [string]$existingHostConfig.clinicPhoneNumber }
        if ($existingHostProperties -contains "timezone" -and $existingHostConfig.timezone) { $Timezone = [string]$existingHostConfig.timezone }
        $Role = "Auto"
    } else {
        throw "A non-Host installation already owns this machine configuration. Uninstall or migrate it explicitly before configuring Host mode."
    }
}

$isUpgrade = $Role -eq "Auto"
$existingApiPort = 8000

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
        $previousApiUri = $null
        if (-not [Uri]::TryCreate([string]$previousConfig.apiBaseUrl, [UriKind]::Absolute, [ref]$previousApiUri) -or
            $previousApiUri.Scheme -ne "http" -or
            $previousApiUri.Host -notin @("127.0.0.1", "localhost")) {
            throw "The previous Host API address is invalid; refusing to guess its runtime port."
        }
        $existingApiPort = [int]$previousApiUri.Port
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
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Client configuration file ACL." }    Write-Host "Client configuration installed. No database or backend service was installed."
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
$postgresPasswordFile = Join-Path $secretsRoot ("postgresql-superuser-" + [Guid]::NewGuid().ToString("N") + ".tmp")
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
$licensePolicy = Read-ClinicReleaseLicensePolicy -Path (Join-Path $bundleFull "license-policy.json")
# Do not invent fresh credentials for a previously installed Host. Check before
# stopping services, migrating the database, or replacing its configuration.
if ($existingHostData -and -not $apiSecretExists) {
    throw "Existing Host has no protected API configuration; explicit recovery is required."
}
if ($apiSecretExists) {
    $preservedLicenseEnvironment = Read-ClinicApiEnvironment -Path $secretFile
    Assert-ClinicExistingLicenseEnvironment -Environment $preservedLicenseEnvironment -Policy $licensePolicy
    $preservedLicenseEnvironment = $null
}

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
# Host service ports are selected after an approved upgrade has stopped its own services.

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
    "DJANGO_SECURE_HSTS_SECONDS", "DOCUMENT_STORAGE_ROOT", "DJANGO_SETTINGS_MODULE", "PGPASSWORD",
    "DR_SAADAT_API_PORT", "DR_SAADAT_RUNTIME_INSTANCE_ID",
    "DR_LICENSE_PUBLIC_KEYS", "DR_LICENSE_CLOCK_TOLERANCE_SECONDS", "DR_LICENSE_STATE_KEY",
    "DR_LICENSE_ACTIVATION_TOKEN", "DR_INITIAL_SETUP_TOKEN"
)
$oldEnvironment = @{}
foreach ($name in $environmentNames) {
    $oldEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}
$postgresPassword = $null
$applicationPassword = $null
$djangoSecret = $null
$serviceEnvironment = $null
$postgresPort = 5432
$apiPort = $existingApiPort
$runtimeInstanceId = $null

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
        Assert-ClinicExistingLicenseEnvironment -Environment $serviceEnvironment -Policy $licensePolicy
        $applicationPassword = Assert-ClinicApiEnvironment -Environment $serviceEnvironment -DocumentsRoot $documentsRoot
        $djangoSecret = $serviceEnvironment.DJANGO_SECRET_KEY
        $existingDatabaseUrlMatch = [regex]::Match([string]$serviceEnvironment.DATABASE_URL, '^postgresql://dr_saadat:[A-Za-z0-9_-]+@127\.0\.0\.1:(?<port>[0-9]{1,5})/dr_saadat$')
        if (-not $existingDatabaseUrlMatch.Success) {
            throw "Protected PostgreSQL connection port is invalid; refusing to change existing database configuration."
        }
        $postgresPort = [int]$existingDatabaseUrlMatch.Groups["port"].Value
        if ($postgresPort -lt 1 -or $postgresPort -gt 65535) {
            throw "Protected PostgreSQL connection port is outside the valid TCP range."
        }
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
            DR_LICENSE_PUBLIC_KEYS = $licensePolicy.PublicKeys
            DR_LICENSE_CLOCK_TOLERANCE_SECONDS = $licensePolicy.ClockTolerance
            DR_LICENSE_STATE_KEY = (New-ClinicLicenseSecret)
            DR_LICENSE_ACTIVATION_TOKEN = (New-ClinicLicenseSecret)
            DR_INITIAL_SETUP_TOKEN = (New-ClinicLicenseSecret)
        }
    }

    if ($isUpgrade) {
        if (-not (Test-ClinicLoopbackPortAvailable -Port $apiPort)) {
            Write-Warning "Previous Host API port $apiPort is occupied by another process; selecting a free loopback port."
            $apiPort = Get-ClinicAvailableLoopbackPort
        }
        if (-not (Test-ClinicLoopbackPortAvailable -Port $postgresPort)) {
            Write-Warning "Previous Host PostgreSQL port $postgresPort is occupied by another process; selecting a free loopback port."
            $postgresPort = Get-ClinicAvailableLoopbackPort
        }
    } else {
        $apiPort = Get-ClinicAvailableLoopbackPort
        $postgresPort = Get-ClinicAvailableLoopbackPort
    }

    while ($postgresPort -eq $apiPort) {
        $postgresPort = Get-ClinicAvailableLoopbackPort
    }

    # Rebuild the validated local URL from captured components; do not use
    # regex replacement tokens when inserting the dynamically selected port.
    $databaseUrlForPort = [regex]::Match(
        [string]$serviceEnvironment.DATABASE_URL,
        '^(?<prefix>postgresql://dr_saadat:[A-Za-z0-9_-]+@127\.0\.0\.1:)(?<port>[0-9]{1,5})(?<suffix>/dr_saadat)\z'
    )
    if (-not $databaseUrlForPort.Success) {
        throw "Protected PostgreSQL connection URL is invalid; refusing to rewrite its port."
    }
    $serviceEnvironment.DATABASE_URL = $databaseUrlForPort.Groups["prefix"].Value +
        $postgresPort.ToString([Globalization.CultureInfo]::InvariantCulture) +
        $databaseUrlForPort.Groups["suffix"].Value
    $serviceEnvironment.DR_SAADAT_API_PORT = [string]$apiPort
    $runtimeInstanceId = [Guid]::NewGuid().ToString()
    $serviceEnvironment.DR_SAADAT_RUNTIME_INSTANCE_ID = $runtimeInstanceId
    Write-ClinicProtectedEnvironment -Path $secretFile -Environment $serviceEnvironment

    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $hostConfig = [ordered]@{ mode = "host"; apiBaseUrl = ("http://127.0.0.1:" + $apiPort); clinicName = $ClinicName; responsibleDoctorName = $ResponsibleDoctorName; clinicAddress = $ClinicAddress; clinicPhoneNumber = $ClinicPhoneNumber; timezone = $Timezone }
    [IO.File]::WriteAllText($clientConfigPath, ($hostConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" "*S-1-5-19:(OI)(CI)(M)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host configuration directory ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" "*S-1-5-19:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host configuration file ACL." }

    Write-Host "[3/8] Preparing private Python runtime."
    $pythonInstallerLog = Join-Path $logsRoot "python-installer.log"
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        $registeredPython = Get-ClinicRegisteredPythonInstall
        $registeredPythonIsTargetRoot = $false
        if ($registeredPython -and -not [string]::IsNullOrWhiteSpace($registeredPython.Root)) {
            $registeredPythonIsTargetRoot = [string]::Equals(
                [IO.Path]::GetFullPath($registeredPython.Root).TrimEnd([IO.Path]::DirectorySeparatorChar),
                [IO.Path]::GetFullPath($pythonRoot).TrimEnd([IO.Path]::DirectorySeparatorChar),
                [StringComparison]::OrdinalIgnoreCase
            )
        }

        # Preserve a partial directory from an interrupted installation before
        # creating a new private runtime. Never move a registered runtime in place.
        if ((Test-Path -LiteralPath $pythonRoot -PathType Container) -and -not $registeredPythonIsTargetRoot) {
            $incompletePythonRoot = "$pythonRoot.incomplete-$([Guid]::NewGuid().ToString('N'))"
            Move-Item -LiteralPath $pythonRoot -Destination $incompletePythonRoot
            Write-Warning "An incomplete private Python directory was preserved at $incompletePythonRoot."
        }

        if ($registeredPython) {
            if ([string]::IsNullOrWhiteSpace($registeredPython.Root) -or
                -not (Test-ClinicPythonRuntimeVersion -Version $registeredPython.Version)) {
                throw "A registered CPython 3.14 runtime was found, but its executable/version could not be verified. The installer will not modify or uninstall an existing system Python."
            }

            $sourceRoot = [IO.Path]::GetFullPath($registeredPython.Root).TrimEnd([IO.Path]::DirectorySeparatorChar)
            $targetRoot = [IO.Path]::GetFullPath($pythonRoot).TrimEnd([IO.Path]::DirectorySeparatorChar)
            if (-not [string]::Equals($sourceRoot, $targetRoot, [StringComparison]::OrdinalIgnoreCase)) {
                Write-Host "Found registered CPython $($registeredPython.Version); copying it into the clinic-private runtime directory without changing the existing system installation."
                $null = New-Item -ItemType Directory -Path $targetRoot -Force
                foreach ($item in Get-ChildItem -LiteralPath $sourceRoot -Force) {
                    Copy-Item -LiteralPath $item.FullName -Destination $targetRoot -Recurse -Force
                }
                Set-ClinicRuntimeReadAcl -Path $targetRoot
            }
        } else {
            $null = New-Item -ItemType Directory -Path $logsRoot -Force
            $pythonInstallerArguments = @(
                "/quiet",
                "InstallAllUsers=1",
                ('TargetDir="{0}"' -f $pythonRoot),
                "PrependPath=0",
                "Include_launcher=0",
                "Include_test=0",
                "Include_pip=1",
                "Shortcuts=0",
                "/log",
                ('"{0}"' -f $pythonInstallerLog)
            )
            Write-Host "Installing private CPython 3.14.10 into '$pythonRoot'."
            Write-Host "Python installer diagnostics: $pythonInstallerLog"
            $pythonProcess = Start-Process -FilePath $pythonInstaller -ArgumentList $pythonInstallerArguments -Wait -PassThru -WindowStyle Hidden -ErrorAction Stop
            if ($null -eq $pythonProcess) {
                throw "Python installer did not return a process result. Inspect $pythonInstallerLog."
            }
            $pythonExitCode = [int]$pythonProcess.ExitCode
            if ($pythonExitCode -eq 3010) {
                throw "Python 3.14.10 installation requires a Windows restart. Restart Windows, then rerun the clinic installer. Diagnostics: $pythonInstallerLog"
            }
            if ($pythonExitCode -ne 0) {
                throw "Python 3.14.10 installation failed with exit code $pythonExitCode. Diagnostics: $pythonInstallerLog"
            }
        }
    }
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        $pythonLogHint = if (Test-Path -LiteralPath $pythonInstallerLog -PathType Leaf) { $pythonInstallerLog } else { "no Python installer log was created" }
        throw "Private Python runtime was not installed at the expected path '$pythonExe'; $pythonLogHint."
    }
    $installedPythonVersionOutput = & $pythonExe -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
    if ($LASTEXITCODE -ne 0) {
        throw "Private Python runtime failed its startup check. Inspect $pythonInstallerLog if available."
    }
    $installedPythonVersion = ([string]$installedPythonVersionOutput).Trim()
    if (-not (Test-ClinicPythonRuntimeVersion -Version $installedPythonVersion)) {
        throw "Private Python runtime must use the supported CPython 3.14 ABI; found '$installedPythonVersion'."
    }
    $pythonModuleSmokeTest = & $pythonExe -c "import ensurepip, ssl, sqlite3, venv; print('PYTHON_MODULES_READY')"
    if ($LASTEXITCODE -ne 0 -or $pythonModuleSmokeTest -notcontains "PYTHON_MODULES_READY") {
        throw "Private Python runtime is incomplete: required ensurepip, ssl, sqlite3, or venv modules are unavailable."
    }
    $pythonPipSmokeTest = & $pythonExe -m pip --version 2>&1
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace(($pythonPipSmokeTest | Out-String).Trim())) {
        throw "Private Python runtime cannot start pip; inspect $pythonInstallerLog and repair or remove the incomplete runtime before retrying."
    }
    Write-Host "Private CPython runtime verified: $installedPythonVersion; standard modules and pip are ready."
    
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
    Set-ClinicPostgresRuntimeReadAcl -Path (Split-Path -Parent $postgresBin)
    $postgresVersionExecutable = Join-Path $postgresBin "postgres.exe"
    $postgresVersion = & $postgresVersionExecutable "--version"
    if ($LASTEXITCODE -ne 0 -or $postgresVersion -notmatch 'PostgreSQL\) 18\.7') {
        throw "Private PostgreSQL runtime must be version 18.7."
    }

    Write-Host "[5/8] Creating the backend virtual environment and installing offline wheels."
    Invoke-ClinicNativeCommand -FilePath $pythonExe -ArgumentList @(
        "-m", "venv", "--clear", (Join-Path $backendRoot "venv")
    ) -FailureMessage "Creating the backend virtual environment failed"
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
        "-m", "pip", "install", "--no-index", "--find-links", $wheelhouse, "--upgrade", "dr-saadat-backend==0.1.1"
    ) -FailureMessage "Offline backend wheel installation failed"

    $null = New-Item -ItemType Directory -Path $secretsRoot -Force
    Set-ClinicSecretReadAcl -Path $secretsRoot -Directory
    Set-ClinicPostgresPasswordDirectoryBootstrapAcl -DirectoryPath $secretsRoot

    if (-not $existingHostData) {
        Write-Host "[6/8] Initializing PostgreSQL with loopback-only network access."
        $null = New-Item -ItemType Directory -Path $postgresData -Force
        Set-ClinicRestrictedAcl -Path $postgresData -Directory
        Set-ClinicPostgresDataBootstrapAcl -Path $postgresData
        [IO.File]::WriteAllText($postgresPasswordFile, $postgresPassword, [Text.UTF8Encoding]::new($false))
        Set-ClinicPostgresPasswordFileAcl -DirectoryPath $secretsRoot -FilePath $postgresPasswordFile
        try {
            Invoke-ClinicPostgresInitDb -Executable (Join-Path $postgresBin "initdb.exe") -DataDirectory $postgresData -PasswordFile $postgresPasswordFile
        } finally {
            # Remove the plaintext bootstrap credential and restore both restricted            # ACLs even when initdb exits unsuccessfully.
            try {
                if (Test-Path -LiteralPath $postgresPasswordFile -PathType Leaf) {
                    Remove-Item -LiteralPath $postgresPasswordFile -Force
                }
            } finally {
                try {
                    Set-ClinicSecretReadAcl -Path $secretsRoot -Directory
                } finally {
                    Set-ClinicRestrictedAcl -Path $postgresData -Directory
                }
            }
        }
        $pgHbaConfig = Join-Path $postgresData "pg_hba.conf"
        [IO.File]::AppendAllText($pgHbaConfig, [Environment]::NewLine + "host all all 127.0.0.1/32 scram-sha-256" + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    }

    # Apply the managed loopback-only settings to both fresh and recovered
    # clusters. A previous interrupted install may already have PG_VERSION
    # while still retaining initdb's unsafe default listen_addresses = '*'.
    $postgresConfig = Join-Path $postgresData "postgresql.conf"
    Set-ClinicPostgresNetworkConfig -Path $postgresConfig -Port $postgresPort

    Set-ClinicRestrictedAcl -Path $postgresData -Directory
    Set-ClinicRestrictedAcl -Path $documentsRoot -Directory
    Set-ClinicRestrictedAcl -Path $logsRoot -Directory
    Set-ClinicRestrictedAcl -Path $backupsRoot -Directory

    $postgresExecutable = Join-Path $postgresBin "postgres.exe"
    $effectiveListenAddresses = Get-ClinicPostgresConfigValue -Executable $postgresExecutable -DataDirectory $postgresData -Setting "listen_addresses"
    if ($LASTEXITCODE -ne 0 -or $effectiveListenAddresses -ne "127.0.0.1") {
        throw "PostgreSQL effective listen_addresses must be exactly 127.0.0.1; refusing to expose the database."
    }
    $effectivePostgresPort = Get-ClinicPostgresConfigValue -Executable $postgresExecutable -DataDirectory $postgresData -Setting "port"
    if ($LASTEXITCODE -ne 0 -or $effectivePostgresPort -ne [string]$postgresPort) {
        throw "PostgreSQL effective port must match the protected runtime configuration; refusing to register the service."
    }

    Copy-Item -LiteralPath $winSwSource -Destination $postgresWrapper -Force
    Copy-Item -LiteralPath $winSwSource -Destination $apiWrapper -Force
    New-ClinicWinSwConfig -Path $postgresXml -ServiceId "SaadatClinicPostgreSQL" -ServiceName "Saadat Clinic PostgreSQL" -Executable $postgresExecutable -WorkingDirectory $postgresBin -LogPath $logsRoot -StartArguments ('-D "' + $postgresData + '"') -StopExecutable (Join-Path $postgresBin "pg_ctl.exe") -StopArguments ('-D "' + $postgresData + '" -m fast stop')
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "install"
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "start"
    Wait-ClinicTcpPort -HostName "127.0.0.1" -Port $postgresPort -TimeoutSeconds 90

    $env:PGPASSWORD = $postgresPassword
    try {
        $psql = Join-Path $postgresBin "psql.exe"
        $roleState = (& $psql -h "127.0.0.1" -p ([string]$postgresPort) -U "postgres" -d "postgres" -t -A -c "SELECT 1 FROM pg_roles WHERE rolname = 'dr_saadat';" | Out-String).Trim()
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
            "-h", "127.0.0.1", "-p", [string]$postgresPort, "-U", "postgres", "-d", "postgres",
            "-v", "ON_ERROR_STOP=1", "-f", $databaseProvisioningFile
        ) -FailureMessage "Creating/updating the application database role failed"
        Remove-Item -LiteralPath $databaseProvisioningFile -Force

        $databaseState = (& $psql -h "127.0.0.1" -p ([string]$postgresPort) -U "postgres" -d "postgres" -t -A -c "SELECT 1 FROM pg_database WHERE datname = 'dr_saadat';" | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect the application database."
        }
        if ($databaseState -ne "1") {
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", [string]$postgresPort, "-U", "postgres", "-d", "postgres",
                "-v", "ON_ERROR_STOP=1", "-c", "CREATE DATABASE dr_saadat OWNER dr_saadat ENCODING 'UTF8';"
            ) -FailureMessage "Creating the application database failed"
        } else {
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", [string]$postgresPort, "-U", "postgres", "-d", "postgres",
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
        # Use --option=value tokens so Windows PowerShell 5.1 preserves
        # intentionally empty optional values when invoking the Python CLI.
        $provisionArgs = @(
            $managePath, "provision_installation", ("--name=" + $ClinicName),
            ("--responsible-doctor-name=" + $ResponsibleDoctorName), ("--address=" + $ClinicAddress),
            ("--phone-number=" + $ClinicPhoneNumber), ("--timezone=" + $Timezone)
        )
        if (-not $existingHostData -and -not $isUpgrade) {
            $provisionArgs += "--enable-initial-setup"
        }
        Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList $provisionArgs -FailureMessage "Creating the clinic installation profile failed"
    }

    $envXml = ('<env name="DR_SAADAT_SECRETS_FILE" value="{0}" /><env name="PYTHONDONTWRITEBYTECODE" value="1" />' -f [System.Security.SecurityElement]::Escape($secretFile))
    New-ClinicWinSwConfig -Path $apiXml -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API" -Executable $venvPython -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory $backendRoot -LogPath $logsRoot -EnvironmentXml $envXml -DependenciesXml "<depend>SaadatClinicPostgreSQL</depend>"
    Write-Host "[8/8] Registering API service and waiting for readiness."
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "install"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "start"
    Wait-ClinicHttpReady -Uri ("http://127.0.0.1:" + $apiPort + "/api/v1/health/ready/") -ExpectedRuntimeInstanceId $runtimeInstanceId -TimeoutSeconds 90

    Write-Host "Host runtime installed. Clinic data and machine-protected configuration are stored under $dataRootFull."
    Write-Host ("Verify readiness with: Invoke-WebRequest http://127.0.0.1:" + $apiPort + "/api/v1/health/ready/")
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
 -or
            $entry.Value -isnot [string]) {
            throw "Invalid vendor public-key ID or encoding."
        }
        Assert-ClinicLicenseBase64Key -Value $entry.Value
    }
    if ($policy.clock_tolerance_seconds -isnot [int] -and
        $policy.clock_tolerance_seconds -isnot [long]) {
        throw "An integer clock tolerance must be explicitly configured by the vendor."
    }
    $tolerance = [string]$policy.clock_tolerance_seconds
    if ($tolerance -notmatch '^[0-9]{1,9}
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
    $databaseUrlMatch = [regex]::Match([string]$Environment.DATABASE_URL, '^postgresql://dr_saadat:(?<password>[A-Za-z0-9_-]+)@127\.0\.0\.1:(?<port>[0-9]{1,5})/dr_saadat$')
    if (-not $databaseUrlMatch.Success) {
        throw "Protected database URL must use the local PostgreSQL role and loopback endpoint."
    }
    $databasePort = [int]$databaseUrlMatch.Groups["port"].Value
    if ($databasePort -lt 1 -or $databasePort -gt 65535 -or
        [string]::IsNullOrWhiteSpace($Environment.DJANGO_SECRET_KEY) -or
        $Environment.DJANGO_DEBUG -ne "false" -or
        $Environment.DJANGO_ALLOWED_HOSTS -ne "127.0.0.1,localhost" -or
        $Environment.DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES -ne "true" -or
        $Environment.DJANGO_SECURE_SSL_REDIRECT -ne "false" -or
        $Environment.DJANGO_SECURE_HSTS_SECONDS -ne "0" -or
        $Environment.DJANGO_SETTINGS_MODULE -ne "dr_saadat.config.settings" -or
        -not [string]::Equals([string]$Environment.DOCUMENT_STORAGE_ROOT, $DocumentsRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Protected Host environment does not satisfy the loopback-only production security contract."
    }
    return $databaseUrlMatch.Groups["password"].Value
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
    # Start-Process returns the child exit code explicitly. Do not rely on
    # $LASTEXITCODE here: this function can run before any native command has
    # initialized that automatic variable in a StrictMode PowerShell 5.1 host.
    $visualCppProcess = Start-Process `
        -FilePath $InstallerPath `
        -ArgumentList @("/install", "/quiet", "/norestart") `
        -Wait `
        -PassThru `
        -WindowStyle Hidden `
        -ErrorAction Stop
    if ($null -eq $visualCppProcess) {
        throw "The Visual C++ Redistributable process did not return an exit status."
    }
    $exitCode = [int]$visualCppProcess.ExitCode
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

# Re-running setup in Host mode on a machine that already belongs to this
# installation is a repair/upgrade operation, not a second fresh install.
# Recover the saved clinic profile and enter the same guarded service migration
# path used by installer-driven application upgrades.
if ($Role -eq "Host" -and (Test-Path -LiteralPath $clientConfigPath -PathType Leaf)) {
    $existingHostConfig = Read-ClinicRuntimeConfig -Path $clientConfigPath
    if ($existingHostConfig.mode -eq "host") {
        $existingHostProperties = @($existingHostConfig.PSObject.Properties.Name)
        if ($existingHostProperties -contains "clinicName") { $ClinicName = [string]$existingHostConfig.clinicName }
        if ($existingHostProperties -contains "responsibleDoctorName") { $ResponsibleDoctorName = [string]$existingHostConfig.responsibleDoctorName }
        if ($existingHostProperties -contains "clinicAddress") { $ClinicAddress = [string]$existingHostConfig.clinicAddress }
        if ($existingHostProperties -contains "clinicPhoneNumber") { $ClinicPhoneNumber = [string]$existingHostConfig.clinicPhoneNumber }
        if ($existingHostProperties -contains "timezone" -and $existingHostConfig.timezone) { $Timezone = [string]$existingHostConfig.timezone }
        $Role = "Auto"
    } else {
        throw "A non-Host installation already owns this machine configuration. Uninstall or migrate it explicitly before configuring Host mode."
    }
}

$isUpgrade = $Role -eq "Auto"
$existingApiPort = 8000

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
        $previousApiUri = $null
        if (-not [Uri]::TryCreate([string]$previousConfig.apiBaseUrl, [UriKind]::Absolute, [ref]$previousApiUri) -or
            $previousApiUri.Scheme -ne "http" -or
            $previousApiUri.Host -notin @("127.0.0.1", "localhost")) {
            throw "The previous Host API address is invalid; refusing to guess its runtime port."
        }
        $existingApiPort = [int]$previousApiUri.Port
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
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Client configuration file ACL." }    Write-Host "Client configuration installed. No database or backend service was installed."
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
$postgresPasswordFile = Join-Path $secretsRoot ("postgresql-superuser-" + [Guid]::NewGuid().ToString("N") + ".tmp")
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
# Host service ports are selected after an approved upgrade has stopped its own services.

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
    "DJANGO_SECURE_HSTS_SECONDS", "DOCUMENT_STORAGE_ROOT", "DJANGO_SETTINGS_MODULE", "PGPASSWORD",
    "DR_SAADAT_API_PORT", "DR_SAADAT_RUNTIME_INSTANCE_ID"
)
$oldEnvironment = @{}
foreach ($name in $environmentNames) {
    $oldEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}
$postgresPassword = $null
$applicationPassword = $null
$djangoSecret = $null
$serviceEnvironment = $null
$postgresPort = 5432
$apiPort = $existingApiPort
$runtimeInstanceId = $null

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
        $existingDatabaseUrlMatch = [regex]::Match([string]$serviceEnvironment.DATABASE_URL, '^postgresql://dr_saadat:[A-Za-z0-9_-]+@127\.0\.0\.1:(?<port>[0-9]{1,5})/dr_saadat$')
        if (-not $existingDatabaseUrlMatch.Success) {
            throw "Protected PostgreSQL connection port is invalid; refusing to change existing database configuration."
        }
        $postgresPort = [int]$existingDatabaseUrlMatch.Groups["port"].Value
        if ($postgresPort -lt 1 -or $postgresPort -gt 65535) {
            throw "Protected PostgreSQL connection port is outside the valid TCP range."
        }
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
    }

    if ($isUpgrade) {
        if (-not (Test-ClinicLoopbackPortAvailable -Port $apiPort)) {
            Write-Warning "Previous Host API port $apiPort is occupied by another process; selecting a free loopback port."
            $apiPort = Get-ClinicAvailableLoopbackPort
        }
        if (-not (Test-ClinicLoopbackPortAvailable -Port $postgresPort)) {
            Write-Warning "Previous Host PostgreSQL port $postgresPort is occupied by another process; selecting a free loopback port."
            $postgresPort = Get-ClinicAvailableLoopbackPort
        }
    } else {
        $apiPort = Get-ClinicAvailableLoopbackPort
        $postgresPort = Get-ClinicAvailableLoopbackPort
    }

    while ($postgresPort -eq $apiPort) {
        $postgresPort = Get-ClinicAvailableLoopbackPort
    }

    # Rebuild the validated local URL from captured components; do not use
    # regex replacement tokens when inserting the dynamically selected port.
    $databaseUrlForPort = [regex]::Match(
        [string]$serviceEnvironment.DATABASE_URL,
        '^(?<prefix>postgresql://dr_saadat:[A-Za-z0-9_-]+@127\.0\.0\.1:)(?<port>[0-9]{1,5})(?<suffix>/dr_saadat)\z'
    )
    if (-not $databaseUrlForPort.Success) {
        throw "Protected PostgreSQL connection URL is invalid; refusing to rewrite its port."
    }
    $serviceEnvironment.DATABASE_URL = $databaseUrlForPort.Groups["prefix"].Value +
        $postgresPort.ToString([Globalization.CultureInfo]::InvariantCulture) +
        $databaseUrlForPort.Groups["suffix"].Value
    $serviceEnvironment.DR_SAADAT_API_PORT = [string]$apiPort
    $runtimeInstanceId = [Guid]::NewGuid().ToString()
    $serviceEnvironment.DR_SAADAT_RUNTIME_INSTANCE_ID = $runtimeInstanceId
    Write-ClinicProtectedEnvironment -Path $secretFile -Environment $serviceEnvironment

    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $hostConfig = [ordered]@{ mode = "host"; apiBaseUrl = ("http://127.0.0.1:" + $apiPort); clinicName = $ClinicName; responsibleDoctorName = $ResponsibleDoctorName; clinicAddress = $ClinicAddress; clinicPhoneNumber = $ClinicPhoneNumber; timezone = $Timezone }
    [IO.File]::WriteAllText($clientConfigPath, ($hostConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" "*S-1-5-19:(OI)(CI)(M)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host configuration directory ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" "*S-1-5-19:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host configuration file ACL." }

    Write-Host "[3/8] Preparing private Python runtime."
    $pythonInstallerLog = Join-Path $logsRoot "python-installer.log"
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        $registeredPython = Get-ClinicRegisteredPythonInstall
        $registeredPythonIsTargetRoot = $false
        if ($registeredPython -and -not [string]::IsNullOrWhiteSpace($registeredPython.Root)) {
            $registeredPythonIsTargetRoot = [string]::Equals(
                [IO.Path]::GetFullPath($registeredPython.Root).TrimEnd([IO.Path]::DirectorySeparatorChar),
                [IO.Path]::GetFullPath($pythonRoot).TrimEnd([IO.Path]::DirectorySeparatorChar),
                [StringComparison]::OrdinalIgnoreCase
            )
        }

        # Preserve a partial directory from an interrupted installation before
        # creating a new private runtime. Never move a registered runtime in place.
        if ((Test-Path -LiteralPath $pythonRoot -PathType Container) -and -not $registeredPythonIsTargetRoot) {
            $incompletePythonRoot = "$pythonRoot.incomplete-$([Guid]::NewGuid().ToString('N'))"
            Move-Item -LiteralPath $pythonRoot -Destination $incompletePythonRoot
            Write-Warning "An incomplete private Python directory was preserved at $incompletePythonRoot."
        }

        if ($registeredPython) {
            if ([string]::IsNullOrWhiteSpace($registeredPython.Root) -or
                -not (Test-ClinicPythonRuntimeVersion -Version $registeredPython.Version)) {
                throw "A registered CPython 3.14 runtime was found, but its executable/version could not be verified. The installer will not modify or uninstall an existing system Python."
            }

            $sourceRoot = [IO.Path]::GetFullPath($registeredPython.Root).TrimEnd([IO.Path]::DirectorySeparatorChar)
            $targetRoot = [IO.Path]::GetFullPath($pythonRoot).TrimEnd([IO.Path]::DirectorySeparatorChar)
            if (-not [string]::Equals($sourceRoot, $targetRoot, [StringComparison]::OrdinalIgnoreCase)) {
                Write-Host "Found registered CPython $($registeredPython.Version); copying it into the clinic-private runtime directory without changing the existing system installation."
                $null = New-Item -ItemType Directory -Path $targetRoot -Force
                foreach ($item in Get-ChildItem -LiteralPath $sourceRoot -Force) {
                    Copy-Item -LiteralPath $item.FullName -Destination $targetRoot -Recurse -Force
                }
                Set-ClinicRuntimeReadAcl -Path $targetRoot
            }
        } else {
            $null = New-Item -ItemType Directory -Path $logsRoot -Force
            $pythonInstallerArguments = @(
                "/quiet",
                "InstallAllUsers=1",
                ('TargetDir="{0}"' -f $pythonRoot),
                "PrependPath=0",
                "Include_launcher=0",
                "Include_test=0",
                "Include_pip=1",
                "Shortcuts=0",
                "/log",
                ('"{0}"' -f $pythonInstallerLog)
            )
            Write-Host "Installing private CPython 3.14.10 into '$pythonRoot'."
            Write-Host "Python installer diagnostics: $pythonInstallerLog"
            $pythonProcess = Start-Process -FilePath $pythonInstaller -ArgumentList $pythonInstallerArguments -Wait -PassThru -WindowStyle Hidden -ErrorAction Stop
            if ($null -eq $pythonProcess) {
                throw "Python installer did not return a process result. Inspect $pythonInstallerLog."
            }
            $pythonExitCode = [int]$pythonProcess.ExitCode
            if ($pythonExitCode -eq 3010) {
                throw "Python 3.14.10 installation requires a Windows restart. Restart Windows, then rerun the clinic installer. Diagnostics: $pythonInstallerLog"
            }
            if ($pythonExitCode -ne 0) {
                throw "Python 3.14.10 installation failed with exit code $pythonExitCode. Diagnostics: $pythonInstallerLog"
            }
        }
    }
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        $pythonLogHint = if (Test-Path -LiteralPath $pythonInstallerLog -PathType Leaf) { $pythonInstallerLog } else { "no Python installer log was created" }
        throw "Private Python runtime was not installed at the expected path '$pythonExe'; $pythonLogHint."
    }
    $installedPythonVersionOutput = & $pythonExe -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
    if ($LASTEXITCODE -ne 0) {
        throw "Private Python runtime failed its startup check. Inspect $pythonInstallerLog if available."
    }
    $installedPythonVersion = ([string]$installedPythonVersionOutput).Trim()
    if (-not (Test-ClinicPythonRuntimeVersion -Version $installedPythonVersion)) {
        throw "Private Python runtime must use the supported CPython 3.14 ABI; found '$installedPythonVersion'."
    }
    $pythonModuleSmokeTest = & $pythonExe -c "import ensurepip, ssl, sqlite3, venv; print('PYTHON_MODULES_READY')"
    if ($LASTEXITCODE -ne 0 -or $pythonModuleSmokeTest -notcontains "PYTHON_MODULES_READY") {
        throw "Private Python runtime is incomplete: required ensurepip, ssl, sqlite3, or venv modules are unavailable."
    }
    $pythonPipSmokeTest = & $pythonExe -m pip --version 2>&1
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace(($pythonPipSmokeTest | Out-String).Trim())) {
        throw "Private Python runtime cannot start pip; inspect $pythonInstallerLog and repair or remove the incomplete runtime before retrying."
    }
    Write-Host "Private CPython runtime verified: $installedPythonVersion; standard modules and pip are ready."
    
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
    Set-ClinicPostgresRuntimeReadAcl -Path (Split-Path -Parent $postgresBin)
    $postgresVersionExecutable = Join-Path $postgresBin "postgres.exe"
    $postgresVersion = & $postgresVersionExecutable "--version"
    if ($LASTEXITCODE -ne 0 -or $postgresVersion -notmatch 'PostgreSQL\) 18\.7') {
        throw "Private PostgreSQL runtime must be version 18.7."
    }

    Write-Host "[5/8] Creating the backend virtual environment and installing offline wheels."
    Invoke-ClinicNativeCommand -FilePath $pythonExe -ArgumentList @(
        "-m", "venv", "--clear", (Join-Path $backendRoot "venv")
    ) -FailureMessage "Creating the backend virtual environment failed"
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
        "-m", "pip", "install", "--no-index", "--find-links", $wheelhouse, "--upgrade", "dr-saadat-backend==0.1.1"
    ) -FailureMessage "Offline backend wheel installation failed"

    $null = New-Item -ItemType Directory -Path $secretsRoot -Force
    Set-ClinicSecretReadAcl -Path $secretsRoot -Directory
    Set-ClinicPostgresPasswordDirectoryBootstrapAcl -DirectoryPath $secretsRoot

    if (-not $existingHostData) {
        Write-Host "[6/8] Initializing PostgreSQL with loopback-only network access."
        $null = New-Item -ItemType Directory -Path $postgresData -Force
        Set-ClinicRestrictedAcl -Path $postgresData -Directory
        Set-ClinicPostgresDataBootstrapAcl -Path $postgresData
        [IO.File]::WriteAllText($postgresPasswordFile, $postgresPassword, [Text.UTF8Encoding]::new($false))
        Set-ClinicPostgresPasswordFileAcl -DirectoryPath $secretsRoot -FilePath $postgresPasswordFile
        try {
            Invoke-ClinicPostgresInitDb -Executable (Join-Path $postgresBin "initdb.exe") -DataDirectory $postgresData -PasswordFile $postgresPasswordFile
        } finally {
            # Remove the plaintext bootstrap credential and restore both restricted            # ACLs even when initdb exits unsuccessfully.
            try {
                if (Test-Path -LiteralPath $postgresPasswordFile -PathType Leaf) {
                    Remove-Item -LiteralPath $postgresPasswordFile -Force
                }
            } finally {
                try {
                    Set-ClinicSecretReadAcl -Path $secretsRoot -Directory
                } finally {
                    Set-ClinicRestrictedAcl -Path $postgresData -Directory
                }
            }
        }
        $pgHbaConfig = Join-Path $postgresData "pg_hba.conf"
        [IO.File]::AppendAllText($pgHbaConfig, [Environment]::NewLine + "host all all 127.0.0.1/32 scram-sha-256" + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    }

    # Apply the managed loopback-only settings to both fresh and recovered
    # clusters. A previous interrupted install may already have PG_VERSION
    # while still retaining initdb's unsafe default listen_addresses = '*'.
    $postgresConfig = Join-Path $postgresData "postgresql.conf"
    Set-ClinicPostgresNetworkConfig -Path $postgresConfig -Port $postgresPort

    Set-ClinicRestrictedAcl -Path $postgresData -Directory
    Set-ClinicRestrictedAcl -Path $documentsRoot -Directory
    Set-ClinicRestrictedAcl -Path $logsRoot -Directory
    Set-ClinicRestrictedAcl -Path $backupsRoot -Directory

    $postgresExecutable = Join-Path $postgresBin "postgres.exe"
    $effectiveListenAddresses = Get-ClinicPostgresConfigValue -Executable $postgresExecutable -DataDirectory $postgresData -Setting "listen_addresses"
    if ($LASTEXITCODE -ne 0 -or $effectiveListenAddresses -ne "127.0.0.1") {
        throw "PostgreSQL effective listen_addresses must be exactly 127.0.0.1; refusing to expose the database."
    }
    $effectivePostgresPort = Get-ClinicPostgresConfigValue -Executable $postgresExecutable -DataDirectory $postgresData -Setting "port"
    if ($LASTEXITCODE -ne 0 -or $effectivePostgresPort -ne [string]$postgresPort) {
        throw "PostgreSQL effective port must match the protected runtime configuration; refusing to register the service."
    }

    Copy-Item -LiteralPath $winSwSource -Destination $postgresWrapper -Force
    Copy-Item -LiteralPath $winSwSource -Destination $apiWrapper -Force
    New-ClinicWinSwConfig -Path $postgresXml -ServiceId "SaadatClinicPostgreSQL" -ServiceName "Saadat Clinic PostgreSQL" -Executable $postgresExecutable -WorkingDirectory $postgresBin -LogPath $logsRoot -StartArguments ('-D "' + $postgresData + '"') -StopExecutable (Join-Path $postgresBin "pg_ctl.exe") -StopArguments ('-D "' + $postgresData + '" -m fast stop')
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "install"
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "start"
    Wait-ClinicTcpPort -HostName "127.0.0.1" -Port $postgresPort -TimeoutSeconds 90

    $env:PGPASSWORD = $postgresPassword
    try {
        $psql = Join-Path $postgresBin "psql.exe"
        $roleState = (& $psql -h "127.0.0.1" -p ([string]$postgresPort) -U "postgres" -d "postgres" -t -A -c "SELECT 1 FROM pg_roles WHERE rolname = 'dr_saadat';" | Out-String).Trim()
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
            "-h", "127.0.0.1", "-p", [string]$postgresPort, "-U", "postgres", "-d", "postgres",
            "-v", "ON_ERROR_STOP=1", "-f", $databaseProvisioningFile
        ) -FailureMessage "Creating/updating the application database role failed"
        Remove-Item -LiteralPath $databaseProvisioningFile -Force

        $databaseState = (& $psql -h "127.0.0.1" -p ([string]$postgresPort) -U "postgres" -d "postgres" -t -A -c "SELECT 1 FROM pg_database WHERE datname = 'dr_saadat';" | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect the application database."
        }
        if ($databaseState -ne "1") {
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", [string]$postgresPort, "-U", "postgres", "-d", "postgres",
                "-v", "ON_ERROR_STOP=1", "-c", "CREATE DATABASE dr_saadat OWNER dr_saadat ENCODING 'UTF8';"
            ) -FailureMessage "Creating the application database failed"
        } else {
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", [string]$postgresPort, "-U", "postgres", "-d", "postgres",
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
        # Use --option=value tokens so Windows PowerShell 5.1 preserves
        # intentionally empty optional values when invoking the Python CLI.
        Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
            $managePath, "provision_installation", ("--name=" + $ClinicName),
            ("--responsible-doctor-name=" + $ResponsibleDoctorName), ("--address=" + $ClinicAddress),
            ("--phone-number=" + $ClinicPhoneNumber), ("--timezone=" + $Timezone)
        ) -FailureMessage "Creating the clinic installation profile failed"
    }

    $envXml = ('<env name="DR_SAADAT_SECRETS_FILE" value="{0}" /><env name="PYTHONDONTWRITEBYTECODE" value="1" />' -f [System.Security.SecurityElement]::Escape($secretFile))
    New-ClinicWinSwConfig -Path $apiXml -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API" -Executable $venvPython -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory $backendRoot -LogPath $logsRoot -EnvironmentXml $envXml -DependenciesXml "<depend>SaadatClinicPostgreSQL</depend>"
    Write-Host "[8/8] Registering API service and waiting for readiness."
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "install"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "start"
    Wait-ClinicHttpReady -Uri ("http://127.0.0.1:" + $apiPort + "/api/v1/health/ready/") -ExpectedRuntimeInstanceId $runtimeInstanceId -TimeoutSeconds 90

    Write-Host "Host runtime installed. Clinic data and machine-protected configuration are stored under $dataRootFull."
    Write-Host ("Verify readiness with: Invoke-WebRequest http://127.0.0.1:" + $apiPort + "/api/v1/health/ready/")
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
) { throw "Invalid license clock tolerance." }
    return @{
        PublicKeys = ($policy.public_keys | ConvertTo-Json -Compress)
        ClockTolerance = $tolerance
    }
}

function Assert-ClinicExistingLicenseEnvironment {
    param([Parameter(Mandatory)][hashtable]$Environment, [Parameter(Mandatory)][hashtable]$Policy)
    foreach ($key in @("DR_LICENSE_STATE_KEY", "DR_LICENSE_ACTIVATION_TOKEN", "DR_INITIAL_SETUP_TOKEN")) {
        if (-not $Environment.ContainsKey($key)) {
            throw "Existing Host lacks protected license configuration; explicit migration is required."
        }
        Assert-ClinicLicenseBase64Key -Value ([string]$Environment[$key])
    }
    if ($Environment["DR_LICENSE_PUBLIC_KEYS"] -cne $Policy.PublicKeys -or
        $Environment["DR_LICENSE_CLOCK_TOLERANCE_SECONDS"] -cne $Policy.ClockTolerance) {
        throw "Existing Host license trust policy differs from this release; explicit migration is required."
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
    $databaseUrlMatch = [regex]::Match([string]$Environment.DATABASE_URL, '^postgresql://dr_saadat:(?<password>[A-Za-z0-9_-]+)@127\.0\.0\.1:(?<port>[0-9]{1,5})/dr_saadat$')
    if (-not $databaseUrlMatch.Success) {
        throw "Protected database URL must use the local PostgreSQL role and loopback endpoint."
    }
    $databasePort = [int]$databaseUrlMatch.Groups["port"].Value
    if ($databasePort -lt 1 -or $databasePort -gt 65535 -or
        [string]::IsNullOrWhiteSpace($Environment.DJANGO_SECRET_KEY) -or
        $Environment.DJANGO_DEBUG -ne "false" -or
        $Environment.DJANGO_ALLOWED_HOSTS -ne "127.0.0.1,localhost" -or
        $Environment.DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES -ne "true" -or
        $Environment.DJANGO_SECURE_SSL_REDIRECT -ne "false" -or
        $Environment.DJANGO_SECURE_HSTS_SECONDS -ne "0" -or
        $Environment.DJANGO_SETTINGS_MODULE -ne "dr_saadat.config.settings" -or
        -not [string]::Equals([string]$Environment.DOCUMENT_STORAGE_ROOT, $DocumentsRoot, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Protected Host environment does not satisfy the loopback-only production security contract."
    }
    return $databaseUrlMatch.Groups["password"].Value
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
    # Start-Process returns the child exit code explicitly. Do not rely on
    # $LASTEXITCODE here: this function can run before any native command has
    # initialized that automatic variable in a StrictMode PowerShell 5.1 host.
    $visualCppProcess = Start-Process `
        -FilePath $InstallerPath `
        -ArgumentList @("/install", "/quiet", "/norestart") `
        -Wait `
        -PassThru `
        -WindowStyle Hidden `
        -ErrorAction Stop
    if ($null -eq $visualCppProcess) {
        throw "The Visual C++ Redistributable process did not return an exit status."
    }
    $exitCode = [int]$visualCppProcess.ExitCode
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

# Re-running setup in Host mode on a machine that already belongs to this
# installation is a repair/upgrade operation, not a second fresh install.
# Recover the saved clinic profile and enter the same guarded service migration
# path used by installer-driven application upgrades.
if ($Role -eq "Host" -and (Test-Path -LiteralPath $clientConfigPath -PathType Leaf)) {
    $existingHostConfig = Read-ClinicRuntimeConfig -Path $clientConfigPath
    if ($existingHostConfig.mode -eq "host") {
        $existingHostProperties = @($existingHostConfig.PSObject.Properties.Name)
        if ($existingHostProperties -contains "clinicName") { $ClinicName = [string]$existingHostConfig.clinicName }
        if ($existingHostProperties -contains "responsibleDoctorName") { $ResponsibleDoctorName = [string]$existingHostConfig.responsibleDoctorName }
        if ($existingHostProperties -contains "clinicAddress") { $ClinicAddress = [string]$existingHostConfig.clinicAddress }
        if ($existingHostProperties -contains "clinicPhoneNumber") { $ClinicPhoneNumber = [string]$existingHostConfig.clinicPhoneNumber }
        if ($existingHostProperties -contains "timezone" -and $existingHostConfig.timezone) { $Timezone = [string]$existingHostConfig.timezone }
        $Role = "Auto"
    } else {
        throw "A non-Host installation already owns this machine configuration. Uninstall or migrate it explicitly before configuring Host mode."
    }
}

$isUpgrade = $Role -eq "Auto"
$existingApiPort = 8000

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
        $previousApiUri = $null
        if (-not [Uri]::TryCreate([string]$previousConfig.apiBaseUrl, [UriKind]::Absolute, [ref]$previousApiUri) -or
            $previousApiUri.Scheme -ne "http" -or
            $previousApiUri.Host -notin @("127.0.0.1", "localhost")) {
            throw "The previous Host API address is invalid; refusing to guess its runtime port."
        }
        $existingApiPort = [int]$previousApiUri.Port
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
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Client configuration file ACL." }    Write-Host "Client configuration installed. No database or backend service was installed."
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
$postgresPasswordFile = Join-Path $secretsRoot ("postgresql-superuser-" + [Guid]::NewGuid().ToString("N") + ".tmp")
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
# Host service ports are selected after an approved upgrade has stopped its own services.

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
    "DJANGO_SECURE_HSTS_SECONDS", "DOCUMENT_STORAGE_ROOT", "DJANGO_SETTINGS_MODULE", "PGPASSWORD",
    "DR_SAADAT_API_PORT", "DR_SAADAT_RUNTIME_INSTANCE_ID"
)
$oldEnvironment = @{}
foreach ($name in $environmentNames) {
    $oldEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, "Process")
}
$postgresPassword = $null
$applicationPassword = $null
$djangoSecret = $null
$serviceEnvironment = $null
$postgresPort = 5432
$apiPort = $existingApiPort
$runtimeInstanceId = $null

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
        $existingDatabaseUrlMatch = [regex]::Match([string]$serviceEnvironment.DATABASE_URL, '^postgresql://dr_saadat:[A-Za-z0-9_-]+@127\.0\.0\.1:(?<port>[0-9]{1,5})/dr_saadat$')
        if (-not $existingDatabaseUrlMatch.Success) {
            throw "Protected PostgreSQL connection port is invalid; refusing to change existing database configuration."
        }
        $postgresPort = [int]$existingDatabaseUrlMatch.Groups["port"].Value
        if ($postgresPort -lt 1 -or $postgresPort -gt 65535) {
            throw "Protected PostgreSQL connection port is outside the valid TCP range."
        }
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
    }

    if ($isUpgrade) {
        if (-not (Test-ClinicLoopbackPortAvailable -Port $apiPort)) {
            Write-Warning "Previous Host API port $apiPort is occupied by another process; selecting a free loopback port."
            $apiPort = Get-ClinicAvailableLoopbackPort
        }
        if (-not (Test-ClinicLoopbackPortAvailable -Port $postgresPort)) {
            Write-Warning "Previous Host PostgreSQL port $postgresPort is occupied by another process; selecting a free loopback port."
            $postgresPort = Get-ClinicAvailableLoopbackPort
        }
    } else {
        $apiPort = Get-ClinicAvailableLoopbackPort
        $postgresPort = Get-ClinicAvailableLoopbackPort
    }

    while ($postgresPort -eq $apiPort) {
        $postgresPort = Get-ClinicAvailableLoopbackPort
    }

    # Rebuild the validated local URL from captured components; do not use
    # regex replacement tokens when inserting the dynamically selected port.
    $databaseUrlForPort = [regex]::Match(
        [string]$serviceEnvironment.DATABASE_URL,
        '^(?<prefix>postgresql://dr_saadat:[A-Za-z0-9_-]+@127\.0\.0\.1:)(?<port>[0-9]{1,5})(?<suffix>/dr_saadat)\z'
    )
    if (-not $databaseUrlForPort.Success) {
        throw "Protected PostgreSQL connection URL is invalid; refusing to rewrite its port."
    }
    $serviceEnvironment.DATABASE_URL = $databaseUrlForPort.Groups["prefix"].Value +
        $postgresPort.ToString([Globalization.CultureInfo]::InvariantCulture) +
        $databaseUrlForPort.Groups["suffix"].Value
    $serviceEnvironment.DR_SAADAT_API_PORT = [string]$apiPort
    $runtimeInstanceId = [Guid]::NewGuid().ToString()
    $serviceEnvironment.DR_SAADAT_RUNTIME_INSTANCE_ID = $runtimeInstanceId
    Write-ClinicProtectedEnvironment -Path $secretFile -Environment $serviceEnvironment

    $null = New-Item -ItemType Directory -Path $configRoot -Force
    $hostConfig = [ordered]@{ mode = "host"; apiBaseUrl = ("http://127.0.0.1:" + $apiPort); clinicName = $ClinicName; responsibleDoctorName = $ResponsibleDoctorName; clinicAddress = $ClinicAddress; clinicPhoneNumber = $ClinicPhoneNumber; timezone = $Timezone }
    [IO.File]::WriteAllText($clientConfigPath, ($hostConfig | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    & icacls.exe $configRoot /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)(F)" "*S-1-5-32-544:(OI)(CI)(F)" "*S-1-5-32-545:(OI)(CI)(RX)" "*S-1-5-19:(OI)(CI)(M)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host configuration directory ACL." }
    & icacls.exe $clientConfigPath /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-32-545:(R)" "*S-1-5-19:(R)" /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply Host configuration file ACL." }

    Write-Host "[3/8] Preparing private Python runtime."
    $pythonInstallerLog = Join-Path $logsRoot "python-installer.log"
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        $registeredPython = Get-ClinicRegisteredPythonInstall
        $registeredPythonIsTargetRoot = $false
        if ($registeredPython -and -not [string]::IsNullOrWhiteSpace($registeredPython.Root)) {
            $registeredPythonIsTargetRoot = [string]::Equals(
                [IO.Path]::GetFullPath($registeredPython.Root).TrimEnd([IO.Path]::DirectorySeparatorChar),
                [IO.Path]::GetFullPath($pythonRoot).TrimEnd([IO.Path]::DirectorySeparatorChar),
                [StringComparison]::OrdinalIgnoreCase
            )
        }

        # Preserve a partial directory from an interrupted installation before
        # creating a new private runtime. Never move a registered runtime in place.
        if ((Test-Path -LiteralPath $pythonRoot -PathType Container) -and -not $registeredPythonIsTargetRoot) {
            $incompletePythonRoot = "$pythonRoot.incomplete-$([Guid]::NewGuid().ToString('N'))"
            Move-Item -LiteralPath $pythonRoot -Destination $incompletePythonRoot
            Write-Warning "An incomplete private Python directory was preserved at $incompletePythonRoot."
        }

        if ($registeredPython) {
            if ([string]::IsNullOrWhiteSpace($registeredPython.Root) -or
                -not (Test-ClinicPythonRuntimeVersion -Version $registeredPython.Version)) {
                throw "A registered CPython 3.14 runtime was found, but its executable/version could not be verified. The installer will not modify or uninstall an existing system Python."
            }

            $sourceRoot = [IO.Path]::GetFullPath($registeredPython.Root).TrimEnd([IO.Path]::DirectorySeparatorChar)
            $targetRoot = [IO.Path]::GetFullPath($pythonRoot).TrimEnd([IO.Path]::DirectorySeparatorChar)
            if (-not [string]::Equals($sourceRoot, $targetRoot, [StringComparison]::OrdinalIgnoreCase)) {
                Write-Host "Found registered CPython $($registeredPython.Version); copying it into the clinic-private runtime directory without changing the existing system installation."
                $null = New-Item -ItemType Directory -Path $targetRoot -Force
                foreach ($item in Get-ChildItem -LiteralPath $sourceRoot -Force) {
                    Copy-Item -LiteralPath $item.FullName -Destination $targetRoot -Recurse -Force
                }
                Set-ClinicRuntimeReadAcl -Path $targetRoot
            }
        } else {
            $null = New-Item -ItemType Directory -Path $logsRoot -Force
            $pythonInstallerArguments = @(
                "/quiet",
                "InstallAllUsers=1",
                ('TargetDir="{0}"' -f $pythonRoot),
                "PrependPath=0",
                "Include_launcher=0",
                "Include_test=0",
                "Include_pip=1",
                "Shortcuts=0",
                "/log",
                ('"{0}"' -f $pythonInstallerLog)
            )
            Write-Host "Installing private CPython 3.14.10 into '$pythonRoot'."
            Write-Host "Python installer diagnostics: $pythonInstallerLog"
            $pythonProcess = Start-Process -FilePath $pythonInstaller -ArgumentList $pythonInstallerArguments -Wait -PassThru -WindowStyle Hidden -ErrorAction Stop
            if ($null -eq $pythonProcess) {
                throw "Python installer did not return a process result. Inspect $pythonInstallerLog."
            }
            $pythonExitCode = [int]$pythonProcess.ExitCode
            if ($pythonExitCode -eq 3010) {
                throw "Python 3.14.10 installation requires a Windows restart. Restart Windows, then rerun the clinic installer. Diagnostics: $pythonInstallerLog"
            }
            if ($pythonExitCode -ne 0) {
                throw "Python 3.14.10 installation failed with exit code $pythonExitCode. Diagnostics: $pythonInstallerLog"
            }
        }
    }
    if (-not (Test-Path -LiteralPath $pythonExe)) {
        $pythonLogHint = if (Test-Path -LiteralPath $pythonInstallerLog -PathType Leaf) { $pythonInstallerLog } else { "no Python installer log was created" }
        throw "Private Python runtime was not installed at the expected path '$pythonExe'; $pythonLogHint."
    }
    $installedPythonVersionOutput = & $pythonExe -c "import sys; print('.'.join(map(str, sys.version_info[:3])))"
    if ($LASTEXITCODE -ne 0) {
        throw "Private Python runtime failed its startup check. Inspect $pythonInstallerLog if available."
    }
    $installedPythonVersion = ([string]$installedPythonVersionOutput).Trim()
    if (-not (Test-ClinicPythonRuntimeVersion -Version $installedPythonVersion)) {
        throw "Private Python runtime must use the supported CPython 3.14 ABI; found '$installedPythonVersion'."
    }
    $pythonModuleSmokeTest = & $pythonExe -c "import ensurepip, ssl, sqlite3, venv; print('PYTHON_MODULES_READY')"
    if ($LASTEXITCODE -ne 0 -or $pythonModuleSmokeTest -notcontains "PYTHON_MODULES_READY") {
        throw "Private Python runtime is incomplete: required ensurepip, ssl, sqlite3, or venv modules are unavailable."
    }
    $pythonPipSmokeTest = & $pythonExe -m pip --version 2>&1
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace(($pythonPipSmokeTest | Out-String).Trim())) {
        throw "Private Python runtime cannot start pip; inspect $pythonInstallerLog and repair or remove the incomplete runtime before retrying."
    }
    Write-Host "Private CPython runtime verified: $installedPythonVersion; standard modules and pip are ready."
    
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
    Set-ClinicPostgresRuntimeReadAcl -Path (Split-Path -Parent $postgresBin)
    $postgresVersionExecutable = Join-Path $postgresBin "postgres.exe"
    $postgresVersion = & $postgresVersionExecutable "--version"
    if ($LASTEXITCODE -ne 0 -or $postgresVersion -notmatch 'PostgreSQL\) 18\.7') {
        throw "Private PostgreSQL runtime must be version 18.7."
    }

    Write-Host "[5/8] Creating the backend virtual environment and installing offline wheels."
    Invoke-ClinicNativeCommand -FilePath $pythonExe -ArgumentList @(
        "-m", "venv", "--clear", (Join-Path $backendRoot "venv")
    ) -FailureMessage "Creating the backend virtual environment failed"
    Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
        "-m", "pip", "install", "--no-index", "--find-links", $wheelhouse, "--upgrade", "dr-saadat-backend==0.1.1"
    ) -FailureMessage "Offline backend wheel installation failed"

    $null = New-Item -ItemType Directory -Path $secretsRoot -Force
    Set-ClinicSecretReadAcl -Path $secretsRoot -Directory
    Set-ClinicPostgresPasswordDirectoryBootstrapAcl -DirectoryPath $secretsRoot

    if (-not $existingHostData) {
        Write-Host "[6/8] Initializing PostgreSQL with loopback-only network access."
        $null = New-Item -ItemType Directory -Path $postgresData -Force
        Set-ClinicRestrictedAcl -Path $postgresData -Directory
        Set-ClinicPostgresDataBootstrapAcl -Path $postgresData
        [IO.File]::WriteAllText($postgresPasswordFile, $postgresPassword, [Text.UTF8Encoding]::new($false))
        Set-ClinicPostgresPasswordFileAcl -DirectoryPath $secretsRoot -FilePath $postgresPasswordFile
        try {
            Invoke-ClinicPostgresInitDb -Executable (Join-Path $postgresBin "initdb.exe") -DataDirectory $postgresData -PasswordFile $postgresPasswordFile
        } finally {
            # Remove the plaintext bootstrap credential and restore both restricted            # ACLs even when initdb exits unsuccessfully.
            try {
                if (Test-Path -LiteralPath $postgresPasswordFile -PathType Leaf) {
                    Remove-Item -LiteralPath $postgresPasswordFile -Force
                }
            } finally {
                try {
                    Set-ClinicSecretReadAcl -Path $secretsRoot -Directory
                } finally {
                    Set-ClinicRestrictedAcl -Path $postgresData -Directory
                }
            }
        }
        $pgHbaConfig = Join-Path $postgresData "pg_hba.conf"
        [IO.File]::AppendAllText($pgHbaConfig, [Environment]::NewLine + "host all all 127.0.0.1/32 scram-sha-256" + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    }

    # Apply the managed loopback-only settings to both fresh and recovered
    # clusters. A previous interrupted install may already have PG_VERSION
    # while still retaining initdb's unsafe default listen_addresses = '*'.
    $postgresConfig = Join-Path $postgresData "postgresql.conf"
    Set-ClinicPostgresNetworkConfig -Path $postgresConfig -Port $postgresPort

    Set-ClinicRestrictedAcl -Path $postgresData -Directory
    Set-ClinicRestrictedAcl -Path $documentsRoot -Directory
    Set-ClinicRestrictedAcl -Path $logsRoot -Directory
    Set-ClinicRestrictedAcl -Path $backupsRoot -Directory

    $postgresExecutable = Join-Path $postgresBin "postgres.exe"
    $effectiveListenAddresses = Get-ClinicPostgresConfigValue -Executable $postgresExecutable -DataDirectory $postgresData -Setting "listen_addresses"
    if ($LASTEXITCODE -ne 0 -or $effectiveListenAddresses -ne "127.0.0.1") {
        throw "PostgreSQL effective listen_addresses must be exactly 127.0.0.1; refusing to expose the database."
    }
    $effectivePostgresPort = Get-ClinicPostgresConfigValue -Executable $postgresExecutable -DataDirectory $postgresData -Setting "port"
    if ($LASTEXITCODE -ne 0 -or $effectivePostgresPort -ne [string]$postgresPort) {
        throw "PostgreSQL effective port must match the protected runtime configuration; refusing to register the service."
    }

    Copy-Item -LiteralPath $winSwSource -Destination $postgresWrapper -Force
    Copy-Item -LiteralPath $winSwSource -Destination $apiWrapper -Force
    New-ClinicWinSwConfig -Path $postgresXml -ServiceId "SaadatClinicPostgreSQL" -ServiceName "Saadat Clinic PostgreSQL" -Executable $postgresExecutable -WorkingDirectory $postgresBin -LogPath $logsRoot -StartArguments ('-D "' + $postgresData + '"') -StopExecutable (Join-Path $postgresBin "pg_ctl.exe") -StopArguments ('-D "' + $postgresData + '" -m fast stop')
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "install"
    Invoke-ClinicService -WrapperPath $postgresWrapper -Action "start"
    Wait-ClinicTcpPort -HostName "127.0.0.1" -Port $postgresPort -TimeoutSeconds 90

    $env:PGPASSWORD = $postgresPassword
    try {
        $psql = Join-Path $postgresBin "psql.exe"
        $roleState = (& $psql -h "127.0.0.1" -p ([string]$postgresPort) -U "postgres" -d "postgres" -t -A -c "SELECT 1 FROM pg_roles WHERE rolname = 'dr_saadat';" | Out-String).Trim()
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
            "-h", "127.0.0.1", "-p", [string]$postgresPort, "-U", "postgres", "-d", "postgres",
            "-v", "ON_ERROR_STOP=1", "-f", $databaseProvisioningFile
        ) -FailureMessage "Creating/updating the application database role failed"
        Remove-Item -LiteralPath $databaseProvisioningFile -Force

        $databaseState = (& $psql -h "127.0.0.1" -p ([string]$postgresPort) -U "postgres" -d "postgres" -t -A -c "SELECT 1 FROM pg_database WHERE datname = 'dr_saadat';" | Out-String).Trim()
        if ($LASTEXITCODE -ne 0) {
            throw "Could not inspect the application database."
        }
        if ($databaseState -ne "1") {
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", [string]$postgresPort, "-U", "postgres", "-d", "postgres",
                "-v", "ON_ERROR_STOP=1", "-c", "CREATE DATABASE dr_saadat OWNER dr_saadat ENCODING 'UTF8';"
            ) -FailureMessage "Creating the application database failed"
        } else {
            Invoke-ClinicNativeCommand -FilePath $psql -ArgumentList @(
                "-h", "127.0.0.1", "-p", [string]$postgresPort, "-U", "postgres", "-d", "postgres",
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
        # Use --option=value tokens so Windows PowerShell 5.1 preserves
        # intentionally empty optional values when invoking the Python CLI.
        Invoke-ClinicNativeCommand -FilePath $venvPython -ArgumentList @(
            $managePath, "provision_installation", ("--name=" + $ClinicName),
            ("--responsible-doctor-name=" + $ResponsibleDoctorName), ("--address=" + $ClinicAddress),
            ("--phone-number=" + $ClinicPhoneNumber), ("--timezone=" + $Timezone)
        ) -FailureMessage "Creating the clinic installation profile failed"
    }

    $envXml = ('<env name="DR_SAADAT_SECRETS_FILE" value="{0}" /><env name="PYTHONDONTWRITEBYTECODE" value="1" />' -f [System.Security.SecurityElement]::Escape($secretFile))
    New-ClinicWinSwConfig -Path $apiXml -ServiceId "SaadatClinicApi" -ServiceName "Saadat Clinic API" -Executable $venvPython -Arguments "-m dr_saadat.config.windows_service" -WorkingDirectory $backendRoot -LogPath $logsRoot -EnvironmentXml $envXml -DependenciesXml "<depend>SaadatClinicPostgreSQL</depend>"
    Write-Host "[8/8] Registering API service and waiting for readiness."
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "install"
    Invoke-ClinicService -WrapperPath $apiWrapper -Action "start"
    Wait-ClinicHttpReady -Uri ("http://127.0.0.1:" + $apiPort + "/api/v1/health/ready/") -ExpectedRuntimeInstanceId $runtimeInstanceId -TimeoutSeconds 90

    Write-Host "Host runtime installed. Clinic data and machine-protected configuration are stored under $dataRootFull."
    Write-Host ("Verify readiness with: Invoke-WebRequest http://127.0.0.1:" + $apiPort + "/api/v1/health/ready/")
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
