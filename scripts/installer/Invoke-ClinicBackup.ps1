[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [string]$InstallRoot = "",
    [string]$DataRoot = "$env:ProgramData\SaadatClinic",
    [string]$VerifyFile = "",
    [string]$RehearseFile = "",
    [string]$ExportRecoveryKey = "",
    [string]$ExportBackup = "",
    [string]$ExportDestination = "",
    [string]$RecoveryKey = "",
    [string]$TransferAuthorization = "",
    [string]$DestinationLicense = "",
    [int]$RehearsalPort = 0,
    [string]$RehearsalRole = "",
    [switch]$ConfirmIsolatedCluster
)

$ErrorActionPreference = "Stop"
$selectedOperations = @(@($VerifyFile, $RehearseFile, $ExportRecoveryKey, $ExportBackup) | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
if ([bool]$ExportBackup -ne [bool]$ExportDestination) { throw "Provide both -ExportBackup and -ExportDestination." }
if ($selectedOperations.Count -gt 1) { throw "Choose exactly one backup maintenance operation." }
if ($RecoveryKey -and -not ($VerifyFile -or $RehearseFile)) {
    throw "A recovery capsule is only accepted for verification or isolated rehearsal."
}
if ($TransferAuthorization -or $DestinationLicense) {
    if (-not ($TransferAuthorization -and $DestinationLicense -and $RehearseFile -and $RecoveryKey)) {
        throw "Transfer preflight requires rehearsal, recovery capsule, signed approval and destination license."
    }
}
if ($RehearseFile) {
    if (-not $ConfirmIsolatedCluster -or $RehearsalPort -lt 1 -or $RehearsalPort -gt 65535 -or -not $RehearsalRole) {
        throw "Restore rehearsal requires an empty separate local cluster, port and dedicated role."
    }
} elseif ($ConfirmIsolatedCluster -or $RehearsalPort -ne 0 -or $RehearsalRole) {
    throw "Rehearsal parameters require -RehearseFile."
}
Set-StrictMode -Version Latest
Import-Module (Join-Path $PSScriptRoot "ClinicRuntime.Common.psm1") -Force
$principal = [Security.Principal.WindowsPrincipal]::new(
    [Security.Principal.WindowsIdentity]::GetCurrent()
)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run backup maintenance as an elevated administrator."
}
if ([string]::IsNullOrWhiteSpace($InstallRoot)) {
    $InstallRoot = Join-Path (Get-ClinicProgramFilesRoot) "SaadatClinic"
}
$install = [IO.Path]::GetFullPath($InstallRoot)
$root = [IO.Path]::GetFullPath($DataRoot)
$config = Read-ClinicRuntimeConfig -Path (Join-Path $root "config\client.json")
if ($config.mode -ne "host") { throw "Backup maintenance is available only on a Host." }
if ((Get-Service -Name "SaadatClinicPostgreSQL").Status -ne "Running") {
    throw "The clinic PostgreSQL service must be running."
}
if (-not $VerifyFile -and -not $RehearseFile -and -not $ExportRecoveryKey -and -not $ExportBackup -and (Get-Service -Name "SaadatClinicApi").Status -ne "Stopped") {
    throw "Stop the clinic API during approved backup maintenance to prevent concurrent application writes."
}
$secret = Join-Path $root "secrets\api-service.dpapi"
$backupRoot = Join-Path $root "backups"
$python = Join-Path $install "backend\venv\Scripts\python.exe"
foreach ($path in @($secret, $python)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Required protected Host runtime input unavailable."
    }
}
$directory = Get-Item -LiteralPath $backupRoot -Force
if (-not $directory.PSIsContainer -or ($directory.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
    throw "Backup storage must be a regular protected directory."
}
$dumpClients = @(Get-ChildItem -LiteralPath (Join-Path $install "runtime\postgresql") -Filter "pg_dump.exe" -File -Recurse)
if ($dumpClients.Count -ne 1) { throw "Expected one private PostgreSQL dump client." }
$pgDump = $dumpClients[0].FullName
$version = & $pgDump --version
if ($LASTEXITCODE -ne 0 -or $version -notmatch '^pg_dump \(PostgreSQL\) 18\.7(?:\s|$)') {
    throw "Private PostgreSQL 18.7 dump client required."
}
$arguments = @(
    "-m", "dr_saadat.config.windows_backup_maintenance",
    "--protected-config", $secret,
    "--pg-dump", $pgDump,
    "--backup-root", $backupRoot
)
$operation = "Create and authenticate encrypted clinic backup"
if ($TransferAuthorization) {
    $arguments += @(
        "--transfer-authorization", [IO.Path]::GetFullPath($TransferAuthorization),
        "--destination-license", [IO.Path]::GetFullPath($DestinationLicense)
    )
}
if ($RecoveryKey) {
    $arguments += @("--recovery-key", [IO.Path]::GetFullPath($RecoveryKey))
}
if ($ExportRecoveryKey) {
    $output = [IO.Path]::GetFullPath($ExportRecoveryKey)
    $arguments += @("--export-recovery-key", $output)
    $operation = "Export encrypted backup recovery capsule to a separate protected location"
} elseif ($ExportBackup) {
    $arguments += @("--export-backup", [IO.Path]::GetFullPath($ExportBackup), "--export-destination", [IO.Path]::GetFullPath($ExportDestination))
    $operation = "Export an authenticated encrypted backup to separate protected storage without overwrite"
} elseif ($VerifyFile) {
    $arguments += @("--verify", [IO.Path]::GetFullPath($VerifyFile))
    $operation = "Authenticate existing encrypted backup"
} elseif ($RehearseFile) {
    $arguments += @(
        "--rehearse", [IO.Path]::GetFullPath($RehearseFile),
        "--target-port", [string]$RehearsalPort, "--target-role", $RehearsalRole,
        "--confirm-isolated-cluster"
    )
    $operation = "Rehearse restore on empty isolated PostgreSQL cluster; delete only the new rehearsal database"
}
if ($PSCmdlet.ShouldProcess("Saadat Clinic Host", $operation)) {
    Invoke-ClinicNativeCommand -FilePath $python -ArgumentList $arguments -FailureMessage "Encrypted backup maintenance failed"
}
