[CmdletBinding(SupportsShouldProcess=$true)]
param(
    [Parameter(Mandatory)][string]$CaPem,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedSha256,
    [Parameter(Mandatory)][string]$HostOrigin,
    [string]$DataRoot = "$env:ProgramData\SaadatClinic"
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Import-Module (Join-Path $PSScriptRoot 'ClinicRuntime.Common.psm1') -Force
Assert-ClinicWindowsHost
$origin = ConvertTo-ClinicApiOrigin -Value $HostOrigin
$root = Join-Path ([IO.Path]::GetFullPath($DataRoot)) 'config'
$configFile = Join-Path $root 'client.json'
$config = Read-ClinicRuntimeConfig -Path $configFile
if ($config.mode -ne 'client' -or $config.apiBaseUrl -ne $origin) { throw 'Trust must match the installed Client origin.' }
foreach ($path in @($root,$configFile,$CaPem)) {
    if ((Get-Item -LiteralPath $path -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Reparse points are not accepted.' }
}
$source = Get-Item -LiteralPath $CaPem
if ($source.PSIsContainer -or $source.Length -gt 65536) { throw 'Invalid public CA file.' }
$hash = $ExpectedSha256.ToLowerInvariant()
$bytes = [IO.File]::ReadAllBytes($source.FullName)
$sha = [Security.Cryptography.SHA256]::Create()
try { $actual = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant() } finally { $sha.Dispose() }
if ($actual -cne $hash) { throw 'CA fingerprint mismatch. Obtain the expected fingerprint through a separate trusted channel.' }
$pem = [Text.Encoding]::ASCII.GetString($bytes)
if ($pem -notmatch '\A\s*-----BEGIN CERTIFICATE-----\s+(?<body>[A-Za-z0-9+/=\r\n]+)\s*-----END CERTIFICATE-----\s*\z') { throw 'Expected exactly one public PEM CA certificate, without a private key.' }
$certificate = [Security.Cryptography.X509Certificates.X509Certificate2]::new([Convert]::FromBase64String($Matches.body))
try {
    $extensions = @($certificate.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.19' })
    if ($extensions.Count -ne 1 -or -not ([Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]$extensions[0]).CertificateAuthority) { throw 'Certificate is not a CA.' }
    if ($certificate.NotBefore -gt [DateTime]::Now -or $certificate.NotAfter -le [DateTime]::Now) { throw 'CA validity window is not current.' }
} finally { $certificate.Dispose() }
if (-not $PSCmdlet.ShouldProcess($origin,'Configure dedicated application CA trust')) { return }
$target = Join-Path $root ("lan-ca-$hash.pem")
if (Test-Path -LiteralPath $target) {
    $existing = Get-Item -LiteralPath $target -Force
    if ($existing.PSIsContainer -or ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint) -or (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash -ine $hash) { throw 'Existing CA file conflicts with the approved fingerprint.' }
} else {
    $stream = [IO.File]::Open($target,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try { $stream.Write($bytes,0,$bytes.Length);$stream.Flush($true) } finally { $stream.Dispose() }
}
& icacls.exe $target /inheritance:r /grant:r '*S-1-5-18:(F)' '*S-1-5-32-544:(F)' '*S-1-5-32-545:(R)' /C
if ($LASTEXITCODE -ne 0) { throw 'Could not protect public CA configuration.' }
$temporary = Join-Path $root ('client-' + [Guid]::NewGuid().ToString('N') + '.tmp')
try {
    [IO.File]::WriteAllText($temporary,(@{mode='client';apiBaseUrl=$origin;caSha256=$hash} | ConvertTo-Json),[Text.UTF8Encoding]::new($false))
    & icacls.exe $temporary /inheritance:r /grant:r '*S-1-5-18:(F)' '*S-1-5-32-544:(F)' '*S-1-5-32-545:(R)' /C
    if ($LASTEXITCODE -ne 0) { throw 'Could not protect staged Client configuration.' }
    [IO.File]::Replace($temporary,$configFile,$null)
} finally {
    if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary -Force }
}
Write-Host 'CLIENT_CA_CONFIGURED. Close and reopen the desktop application. No system trust store was modified.'
