[CmdletBinding(SupportsShouldProcess=$true)]
param(
    [Parameter(Mandatory)][ValidateSet('List','Enroll','Revoke')][string]$Action,
    [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$Fingerprint,
    [string]$CertificatePem,
    [string]$InstallRoot = "",
    [string]$DataRoot = "$env:ProgramData\SaadatClinic"
)
$ErrorActionPreference='Stop'
Set-StrictMode -Version Latest
Import-Module (Join-Path $PSScriptRoot 'ClinicRuntime.Common.psm1') -Force
Assert-ClinicWindowsHost
if (-not $InstallRoot) { $InstallRoot=Join-Path (Get-ClinicProgramFilesRoot) 'SaadatClinic' }
Assert-ClinicInstallPaths -InstallRoot $InstallRoot -DataRoot $DataRoot
$config=Read-ClinicRuntimeConfig -Path (Join-Path $DataRoot 'config\client.json')
if ($config.mode -ne 'host') { throw 'Device registry is Host-only.' }
$gateway=Join-Path ([IO.Path]::GetFullPath($InstallRoot)) 'lan-gateway'
$allowed=Join-Path $gateway 'allowed-clients'
$wrapper=Join-Path $gateway 'SaadatClinicLan.exe'
$caddy=Join-Path $gateway 'caddy.exe'
$caddyfile=Join-Path $gateway 'Caddyfile'
$service=Get-CimInstance Win32_Service -Filter "Name='SaadatClinicLan'"
if (-not $service -or $service.PathName.Trim('"') -ine $wrapper) { throw 'Expected owned gateway service is unavailable.' }
foreach ($path in @($gateway,$allowed,$wrapper,$caddy,$caddyfile)) {
    if ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Gateway resource must not be a reparse point.' }
}
$mutex=[Threading.Mutex]::new($false,'Global\SaadatClinicLanDeviceMaintenance')
$locked=$false
try {
    $locked=$mutex.WaitOne(0)
    if (-not $locked) { throw 'Another device maintenance operation is active.' }
    $entries=@(Get-ChildItem -LiteralPath $allowed -Force)
    foreach ($entry in $entries) {
        if ($entry.PSIsContainer -or ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $entry.Name -cnotmatch '^[a-f0-9]{64}\.pem$' -or (Get-FileHash -LiteralPath $entry.FullName -Algorithm SHA256).Hash -ine $entry.BaseName) { throw 'Unexpected device registry entry; manual review required.' }
    }
    if ($Action -eq 'List') {
        $entries | ForEach-Object { [pscustomobject]@{Fingerprint=$_.BaseName;RegisteredUtc=$_.CreationTimeUtc} }
        return
    }
    if (-not $Fingerprint) { throw 'An independently confirmed certificate SHA-256 is required.' }
    $hash=$Fingerprint.ToLowerInvariant()
    $target=Join-Path $allowed ($hash+'.pem')
    $retired=Join-Path $gateway 'revoked-clients'
    if ($Action -eq 'Enroll') {
        if (-not $CertificatePem) { throw 'Public device certificate is required.' }
        $file=Get-Item -LiteralPath $CertificatePem
        if ($file.PSIsContainer -or ($file.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $file.Length -gt 65536) { throw 'Invalid public certificate file.' }
        $bytes=[IO.File]::ReadAllBytes($file.FullName)
        $sha=[Security.Cryptography.SHA256]::Create()
        try { $actual=[BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant() } finally { $sha.Dispose() }
        if ($actual -cne $hash) { throw 'Certificate SHA-256 mismatch.' }
        $pem=[Text.Encoding]::ASCII.GetString($bytes)
        if ($pem -notmatch '\A\s*-----BEGIN CERTIFICATE-----\s+(?<body>[A-Za-z0-9+/=\r\n]+)\s*-----END CERTIFICATE-----\s*\z') { throw 'Exactly one public leaf certificate is required.' }
        $cert=[Security.Cryptography.X509Certificates.X509Certificate2]::new([Convert]::FromBase64String($Matches.body))
        try {
            $eku=@($cert.Extensions | Where-Object {$_.Oid.Value -eq '2.5.29.37'})
            $bc=@($cert.Extensions | Where-Object {$_.Oid.Value -eq '2.5.29.19'})
            if ($bc.Count -ne 1 -or ([Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]$bc[0]).CertificateAuthority) { throw 'CA certificates cannot be enrolled as devices.' }
            if ($eku.Count -ne 1 -or '1.3.6.1.5.5.7.3.2' -notin @(([Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]$eku[0]).EnhancedKeyUsages | ForEach-Object Value)) { throw 'Device certificate requires Client Authentication EKU.' }
            if ($cert.NotBefore -gt [DateTime]::Now -or $cert.NotAfter -le [DateTime]::Now) { throw 'Device certificate is not currently valid.' }
        } finally { $cert.Dispose() }
        if (Test-Path -LiteralPath $target) { throw 'Device is already enrolled.' }
        if (Test-Path -LiteralPath (Join-Path $retired ($hash+'.pem'))) { throw 'A revoked certificate cannot be enrolled again; issue a new credential.' }
    } elseif (-not (Test-Path -LiteralPath $target -PathType Leaf)) { throw 'Device is not enrolled.' }
    if (-not $PSCmdlet.ShouldProcess($hash,"$Action LAN device certificate; restart gateway")) { return }
    # Stop first: existing TLS sessions are closed, not merely refused on a future login.
    if ((Get-Service SaadatClinicLan).Status -ne 'Stopped') { Invoke-ClinicNativeCommand -FilePath $wrapper -ArgumentList @('stop') -FailureMessage 'Gateway stop failed' }
    (Get-Service SaadatClinicLan).WaitForStatus('Stopped',[TimeSpan]::FromSeconds(60))
    if ($Action -eq 'Enroll') {
        $stream=[IO.File]::Open($target,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        try { $stream.Write($bytes,0,$bytes.Length);$stream.Flush($true) } finally { $stream.Dispose() }
        Set-ClinicSecretReadAcl -Path $target
    } else {
        $null=New-Item -ItemType Directory -Path $retired -Force
        Set-ClinicSecretReadAcl -Path $retired -Directory
        $destination=Join-Path $retired ($hash+'.pem')
        if (Test-Path -LiteralPath $destination) { throw 'Revocation history conflict; gateway stays stopped.' }
        Move-Item -LiteralPath $target -Destination $destination
    }
    if (@(Get-ChildItem -LiteralPath $allowed -File -Filter '*.pem').Count -eq 0) {
        Write-Host 'NO_DEVICES_ALLOWED. LAN gateway remains stopped; local clinic unaffected.'
        return
    }
    # Do not revert a revocation or restart with older allowlist on validation failure.
    Invoke-ClinicNativeCommand -FilePath $caddy -ArgumentList @('validate','--config',$caddyfile,'--adapter','caddyfile') -FailureMessage 'Updated gateway validation failed; gateway remains stopped'
    Invoke-ClinicNativeCommand -FilePath $wrapper -ArgumentList @('start') -FailureMessage 'Gateway restart failed'
    Write-Host "DEVICE_REGISTRY_UPDATED $Action $hash"
} finally {
    if ($locked) {$mutex.ReleaseMutex()}
    $mutex.Dispose()
}
