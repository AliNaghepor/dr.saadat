[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$InstallRoot = "",
    [string]$DataRoot = "$env:ProgramData\SaadatClinic",
    [string]$PythonInstallerPath,
    [switch]$PurgeClinicData,
    [string]$ConfirmClinicDataDeletion
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

# Keep a diagnostic trail for failures raised by the NSIS customUnInstall hook.
$uninstallLogRoot = Join-Path $env:TEMP "SaadatClinic"
$uninstallLogPath = Join-Path $uninstallLogRoot "runtime-uninstall.log"
$null = New-Item -ItemType Directory -Path $uninstallLogRoot -Force
try {
    Start-Transcript -Path $uninstallLogPath -Append -Force | Out-Null
} catch {
    # Transcript failure must not prevent a safe uninstall attempt.
}
trap {
    Write-Host "UNINSTALL_ERROR: $($_.Exception.Message)"
    try { Stop-Transcript | Out-Null } catch {}
    exit 1
}

Import-Module (Join-Path $PSScriptRoot "ClinicRuntime.Common.psm1") -Force
if ([string]::IsNullOrWhiteSpace($InstallRoot)) {
    $InstallRoot = Join-Path (Get-ClinicProgramFilesRoot) "SaadatClinic"
}
Assert-ClinicWindowsHost
Assert-ClinicInstallPaths -InstallRoot $InstallRoot -DataRoot $DataRoot

$installRootFull = [IO.Path]::GetFullPath($InstallRoot)
$dataRootFull = [IO.Path]::GetFullPath($DataRoot)
$serviceRoot = Join-Path $installRootFull "services"
$clientConfigPath = Join-Path (Join-Path $dataRootFull "config") "client.json"
if (-not (Test-Path -LiteralPath $clientConfigPath -PathType Leaf)) {
    # Older desktop-only installations may predate the Host/Client runtime
    # provisioning contract. There is no trustworthy role marker, so do not
    # guess which services or shared runtimes belong to this application.
    # Returning success allows NSIS to replace/remove the desktop shell while
    # leaving all unclassified machine services and clinic data untouched.
    Write-Warning "No Host/Client role marker exists at '$clientConfigPath'. Skipping runtime cleanup to preserve unclassified services and data."
    Write-Host "Legacy desktop-only uninstall completed; no shared runtime resources were changed."
    try { Stop-Transcript | Out-Null } catch {}
    return
}
$installationConfig = Get-Content -LiteralPath $clientConfigPath -Raw | ConvertFrom-Json
if ($installationConfig.mode -eq "client") {
    if (-not $PSCmdlet.ShouldProcess($clientConfigPath, "Remove Client-only API configuration")) {
        return
    }
    Remove-Item -LiteralPath $clientConfigPath -Force
    Write-Host "Saadat Clinic Client configuration has been removed. Shared Host services, runtimes, and clinic data were not touched."
    try { Stop-Transcript | Out-Null } catch {}
    return
}
if ($installationConfig.mode -ne "host") {
    throw "Installation role configuration is invalid; refusing to remove shared runtime resources."
}

if ((Get-Service SaadatClinicLan -ErrorAction SilentlyContinue) -or (Get-NetFirewallRule -Name SaadatClinicLanHttps -ErrorAction SilentlyContinue) -or (Test-Path -LiteralPath (Join-Path $installRootFull "lan-gateway"))) {
    throw "Disable the LAN gateway using approved maintenance before removing Host runtime."
}

$services = @(
    @{ Name = "SaadatClinicApi"; Wrapper = (Join-Path $serviceRoot "SaadatClinicApi.exe") },
    @{ Name = "SaadatClinicPostgreSQL"; Wrapper = (Join-Path $serviceRoot "SaadatClinicPostgreSQL.exe") }
)

if ($PurgeClinicData -and $ConfirmClinicDataDeletion -cne "DELETE CLINIC DATA") {
    throw "Permanent clinic data removal requires -ConfirmClinicDataDeletion 'DELETE CLINIC DATA'."
}
if ($PurgeClinicData) {
    Write-Warning "This will permanently delete the PostgreSQL database, documents, backups, logs, and machine-protected service secrets."
}

if (-not $PSCmdlet.ShouldProcess($installRootFull, "Stop services and remove Saadat Clinic application binaries")) {
    return
}

foreach ($service in $services) {
    $registered = Get-Service -Name $service.Name -ErrorAction SilentlyContinue
    if (-not $registered) { continue }

    if (Test-Path -LiteralPath $service.Wrapper -PathType Leaf) {
        if ($registered.Status -ne "Stopped") {
            & $service.Wrapper stop
            if ($LASTEXITCODE -ne 0) { throw "Could not stop service $($service.Name)." }
        }
        & $service.Wrapper uninstall
        if ($LASTEXITCODE -ne 0) { throw "Could not unregister service $($service.Name)." }
    } else {
        & sc.exe stop $service.Name | Out-Null
        if ($LASTEXITCODE -notin @(0, 1062)) { throw "Could not stop service $($service.Name)." }
        & sc.exe delete $service.Name | Out-Null
        if ($LASTEXITCODE -notin @(0, 1072)) { throw "Could not unregister service $($service.Name)." }
    }
}

foreach ($service in $services) {
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        if (-not (Get-Service -Name $service.Name -ErrorAction SilentlyContinue)) { break }
        Start-Sleep -Seconds 1
    }
    if (Get-Service -Name $service.Name -ErrorAction SilentlyContinue) {
        throw "Service $($service.Name) is still registered. Application files were not removed."
    }
}

$privatePythonRoot = Join-Path $installRootFull "runtime\python"
$privatePythonExe = Join-Path $privatePythonRoot "python.exe"
$pythonRegistrationPath = "HKLM:\SOFTWARE\Python\PythonCore\3.14\InstallPath"
$pythonRegistration = Get-Item -LiteralPath $pythonRegistrationPath -ErrorAction SilentlyContinue
$registeredPythonRoot = if ($pythonRegistration) { [string]$pythonRegistration.GetValue("") } else { "" }
$registeredPythonIsClinicPrivate = -not [string]::IsNullOrWhiteSpace($registeredPythonRoot) -and
    [string]::Equals(
        $registeredPythonRoot.TrimEnd('\'),
        $privatePythonRoot.TrimEnd('\'),
        [StringComparison]::OrdinalIgnoreCase
    )

if ($registeredPythonIsClinicPrivate) {
    # Only invoke the official Python uninstaller when its machine-wide
    # registration proves that the installation belongs to this product.
    if ([string]::IsNullOrWhiteSpace($PythonInstallerPath)) {
        $PythonInstallerPath = Join-Path (Split-Path -Parent $PSScriptRoot) "offline\python-3.14.10-amd64.exe"
    }
    if (-not (Test-Path -LiteralPath $PythonInstallerPath -PathType Leaf)) {
        throw "The bundled Python installer is required to unregister the clinic-private Python runtime safely."
    }
    & $PythonInstallerPath /uninstall /quiet /norestart
    if ($LASTEXITCODE -eq 3010) {
        throw "Python removal requires a Windows restart. Restart Windows, then rerun the clinic uninstaller."
    }
    if ($LASTEXITCODE -ne 0) {
        throw "The clinic-private Python runtime could not be unregistered (exit code $LASTEXITCODE)."
    }
    $pythonRegistration = Get-Item -LiteralPath $pythonRegistrationPath -ErrorAction SilentlyContinue
    if ($pythonRegistration) {
        $registeredPythonRoot = [string]$pythonRegistration.GetValue("")
        if ([string]::Equals($registeredPythonRoot.TrimEnd('\'), $privatePythonRoot.TrimEnd('\'), [StringComparison]::OrdinalIgnoreCase)) {
            throw "Python uninstaller left the Saadat Clinic runtime registered; application files were retained."
        }
    }
} elseif (Test-Path -LiteralPath $privatePythonExe -PathType Leaf) {
    # On machines where an existing CPython 3.14 installation was copied into
    # the private runtime, remove only that copied directory with $installRoot.
    # Never call the global Python uninstaller for a different installation.
    if ([string]::IsNullOrWhiteSpace($registeredPythonRoot)) {
        Write-Host "The clinic-private Python directory is an application-owned copy; no machine-wide Python registration will be removed."
    } else {
        Write-Host "Preserving pre-existing system Python at '$registeredPythonRoot'; only the clinic-private copy will be removed."
    }
}

if (Test-Path -LiteralPath $installRootFull) {
    if ($PSCmdlet.ShouldProcess($installRootFull, "Delete application binaries and private runtimes")) {
        Remove-Item -LiteralPath $installRootFull -Recurse -Force
    }
}

if ($PurgeClinicData -and (Test-Path -LiteralPath $dataRootFull)) {
    if ($PSCmdlet.ShouldProcess($dataRootFull, "PERMANENTLY DELETE ALL CLINIC DATA")) {
        Remove-Item -LiteralPath $dataRootFull -Recurse -Force
    }
} elseif (Test-Path -LiteralPath $dataRootFull) {
    Write-Warning "Clinic data was retained at $dataRootFull, including the database, documents, backups, logs, and encrypted API and PostgreSQL administrator configuration."
} else {
    Write-Host "No persistent clinic data directory was found."
}

Write-Host "Saadat Clinic services and application binaries have been removed."
try { Stop-Transcript | Out-Null } catch {}
