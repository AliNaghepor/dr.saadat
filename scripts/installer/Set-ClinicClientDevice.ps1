[CmdletBinding(SupportsShouldProcess=$true)]
param(
    [Parameter(Mandatory)][string]$CertificatePem,
    [Parameter(Mandatory)][string]$PrivateKeyPem,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedFingerprint,
    [Parameter(Mandatory)][string]$HostOrigin
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
Import-Module (Join-Path $PSScriptRoot 'ClinicRuntime.Common.psm1') -Force
Assert-ClinicWindowsHost -SkipAdministratorCheck
$origin=ConvertTo-ClinicApiOrigin -Value $HostOrigin
$config=Read-ClinicRuntimeConfig -Path (Join-Path $env:ProgramData 'SaadatClinic\config\client.json')
if ($config.mode -ne 'client' -or $config.apiBaseUrl -ne $origin) { throw 'Device credential must match the installed Client origin.' }
$device=Read-ClinicDeviceCertificate -Path $CertificatePem -RequireCurrent
$hash=$ExpectedFingerprint.ToLowerInvariant()
if ($device.Fingerprint -cne $hash) { throw 'Device certificate DER SHA-256 mismatch.' }
$keyFile=Get-Item -LiteralPath $PrivateKeyPem -Force
if ($keyFile.PSIsContainer -or ($keyFile.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $keyFile.Length -gt 65536) { throw 'Invalid private key input.' }
# The app verifies the certificate/private key match before every connection.
# This maintenance tool copies an existing approved key. It is not a CA.
$root=Join-Path $env:LOCALAPPDATA 'SaadatClinic\device-credentials'
$parent=Split-Path -Parent $root
$userSid=[Security.Principal.WindowsIdentity]::GetCurrent().User
function Set-PrivateDeviceAcl([string]$Path,[bool]$Directory) {
    $acl=Get-Acl -LiteralPath $Path
    $acl.SetAccessRuleProtection($true,$false)
    foreach ($rule in @($acl.Access)) { $acl.RemoveAccessRuleSpecific($rule) }
    $inherit=if($Directory){[Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit'}else{[Security.AccessControl.InheritanceFlags]::None}
    foreach ($sid in @($userSid,[Security.Principal.SecurityIdentifier]::new('S-1-5-18'))) {
        $rule=[Security.AccessControl.FileSystemAccessRule]::new($sid,[Security.AccessControl.FileSystemRights]::FullControl,$inherit,[Security.AccessControl.PropagationFlags]::None,[Security.AccessControl.AccessControlType]::Allow)
        $acl.AddAccessRule($rule)
    }
    Set-Acl -LiteralPath $Path -AclObject $acl
}
if (-not $PSCmdlet.ShouldProcess($origin,'Register approved TLS device credential for current Windows user')) { return }
foreach ($directory in @($parent,$root)) {
    if (-not (Test-Path -LiteralPath $directory)) { $null=New-Item -ItemType Directory -Path $directory }
    if ((Get-Item -LiteralPath $directory -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Credential directory cannot be a reparse point.' }
}
Set-PrivateDeviceAcl $root $true
$target=Join-Path $root $hash
if (Test-Path -LiteralPath $target) { throw 'Credential already exists. Use a newly issued certificate for replacement.' }
$null=New-Item -ItemType Directory -Path $target
Set-PrivateDeviceAcl $target $true
$certPath=Join-Path $target 'client.pem'
$keyPath=Join-Path $target 'client-key.dpapi'
[IO.File]::WriteAllText($certPath,$device.Pem,[Text.Encoding]::ASCII)
Add-Type -AssemblyName System.Security
$plain=[IO.File]::ReadAllBytes($keyFile.FullName)
try {
    $protected=[Security.Cryptography.ProtectedData]::Protect($plain,$null,[Security.Cryptography.DataProtectionScope]::CurrentUser)
    $stream=[IO.File]::Open($keyPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try { $stream.Write($protected,0,$protected.Length);$stream.Flush($true) } finally { $stream.Dispose() }
} finally { [Array]::Clear($plain,0,$plain.Length) }
Set-PrivateDeviceAcl $certPath $false
Set-PrivateDeviceAcl $keyPath $false
$pointer=Join-Path $root 'device.json'
$temp=Join-Path $root ('device-'+[Guid]::NewGuid().ToString('N')+'.tmp')
try {
    [IO.File]::WriteAllText($temp,(@{origin=$origin;fingerprint=$hash}|ConvertTo-Json),[Text.UTF8Encoding]::new($false))
    Set-PrivateDeviceAcl $temp $false
    if (Test-Path -LiteralPath $pointer) {
        if ((Get-Item -LiteralPath $pointer -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Credential pointer cannot be a reparse point.' }
        [IO.File]::Replace($temp,$pointer,$null)
    } else { [IO.File]::Move($temp,$pointer) }
} finally { if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Force } }
Write-Host "CLIENT_DEVICE_CONFIGURED $hash. Close and reopen the desktop application."
