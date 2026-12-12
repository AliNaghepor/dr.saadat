[CmdletBinding(SupportsShouldProcess=$true)]
param([string]$InstallRoot="",[string]$DataRoot="$env:ProgramData\SaadatClinic")
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
Import-Module (Join-Path $PSScriptRoot 'ClinicRuntime.Common.psm1') -Force
Assert-ClinicWindowsHost
if (-not $InstallRoot) { $InstallRoot=Join-Path (Get-ClinicProgramFilesRoot) 'SaadatClinic' }
Assert-ClinicInstallPaths -InstallRoot $InstallRoot -DataRoot $DataRoot
$config=Read-ClinicRuntimeConfig -Path (Join-Path $DataRoot 'config\client.json')
if ($config.mode -ne 'host') { throw 'LAN gateway maintenance requires an installed Host.' }
$gateway=Join-Path ([IO.Path]::GetFullPath($InstallRoot)) 'lan-gateway'
$wrapper=Join-Path $gateway 'SaadatClinicLan.exe'
$service=Get-CimInstance Win32_Service -Filter "Name='SaadatClinicLan'"
if ($service -and ($service.PathName.Trim('"') -ine $wrapper -or -not (Test-Path -LiteralPath $wrapper -PathType Leaf))) { throw 'Unexpected gateway service ownership; manual review required.' }
if (Test-Path -LiteralPath $gateway) {
    if ((Get-Item -LiteralPath $gateway -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Gateway directory must not be a reparse point.' }
}
if (-not $PSCmdlet.ShouldProcess('SaadatClinicLan','Disable private HTTPS and preserve gateway configuration')) { return }
$rule=Get-NetFirewallRule -Name 'SaadatClinicLanHttps' -ErrorAction SilentlyContinue
if ($rule) { Remove-NetFirewallRule -Name 'SaadatClinicLanHttps' }
if ($service) {
    if ((Get-Service SaadatClinicLan).Status -ne 'Stopped') { Invoke-ClinicNativeCommand -FilePath $wrapper -ArgumentList @('stop') -FailureMessage 'Gateway stop failed' }
    Invoke-ClinicNativeCommand -FilePath $wrapper -ArgumentList @('uninstall') -FailureMessage 'Gateway removal failed'
    for ($i=0;$i -lt 30 -and (Get-Service SaadatClinicLan -ErrorAction SilentlyContinue);$i++) { Start-Sleep -Seconds 1 }
    if (Get-Service SaadatClinicLan -ErrorAction SilentlyContinue) { throw 'Gateway service still registered.' }
}
if (Test-Path -LiteralPath $gateway) {
    $retired='lan-retired-'+[Guid]::NewGuid().ToString('N')
    Rename-Item -LiteralPath $gateway -NewName $retired
}
Write-Host 'LAB_LAN_DISABLED. Local API, PostgreSQL and persistent clinic data were not changed.'
