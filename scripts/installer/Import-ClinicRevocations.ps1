[CmdletBinding(SupportsShouldProcess = $true)]
param(
    [Parameter(Mandatory)][string]$SnapshotPath,
    [string]$InstallRoot = "",
    [string]$DataRoot = "$env:ProgramData\SaadatClinic"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Import-Module (Join-Path $PSScriptRoot "ClinicRuntime.Common.psm1") -Force
$principal = [Security.Principal.WindowsPrincipal]::new(
    [Security.Principal.WindowsIdentity]::GetCurrent()
)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Run signed revocation import as an elevated administrator."
}
if ([string]::IsNullOrWhiteSpace($InstallRoot)) {
    $InstallRoot = Join-Path (Get-ClinicProgramFilesRoot) "SaadatClinic"
}
$root = [IO.Path]::GetFullPath($DataRoot)
$config = Read-ClinicRuntimeConfig -Path (Join-Path $root "config\client.json")
if ($config.mode -ne "host") { throw "This tool is available only on a Host." }
if ((Get-Service -Name "SaadatClinicApi").Status -ne "Stopped" -or
    (Get-Service -Name "SaadatClinicPostgreSQL").Status -ne "Running") {
    throw "Stop the API service and keep PostgreSQL running during approved maintenance."
}
$source = [IO.Path]::GetFullPath($SnapshotPath)
$secret = Join-Path $root "secrets\api-service.dpapi"
$python = Join-Path ([IO.Path]::GetFullPath($InstallRoot)) "backend\venv\Scripts\python.exe"
foreach ($path in @($source, $secret, $python)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "A required maintenance input is unavailable."
    }
}
if ($PSCmdlet.ShouldProcess("Saadat Clinic Host", "Import a verified signed revocation snapshot")) {
    Invoke-ClinicNativeCommand -FilePath $python -ArgumentList @(
        "-m", "dr_saadat.config.windows_revocation_import",
        "--protected-config", $secret, "--snapshot", $source
    ) -FailureMessage "Signed revocation import failed"
}
