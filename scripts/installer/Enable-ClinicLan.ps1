[CmdletBinding(SupportsShouldProcess=$true)]
param(
    [Parameter(Mandatory)][string]$HostName,
    [Parameter(Mandatory)][string]$PrivateSubnet,
    [Parameter(Mandatory)][string]$CaddyExecutable,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$CaddySha256,
    [Parameter(Mandatory)][string]$CertificatePem,
    [Parameter(Mandatory)][string]$PrivateKeyPem,
    [Parameter(Mandatory)][string]$TrustCaPem,
    [Parameter(Mandatory)][string]$ClientCaPem,
    [Parameter(Mandatory)][string]$ProbeClientCertificatePem,
    [Parameter(Mandatory)][string]$ProbeClientPrivateKeyPem,
    [switch]$ConfirmLabLan,
    [string]$InstallRoot = "",
    [string]$DataRoot = "$env:ProgramData\SaadatClinic"
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
Import-Module (Join-Path $PSScriptRoot 'ClinicRuntime.Common.psm1') -Force
Assert-ClinicWindowsHost
if (-not $ConfirmLabLan) { throw 'Device enrollment is not accepted; only an explicitly approved isolated lab LAN may be enabled.' }
if (-not $InstallRoot) { $InstallRoot = Join-Path (Get-ClinicProgramFilesRoot) 'SaadatClinic' }
Assert-ClinicInstallPaths -InstallRoot $InstallRoot -DataRoot $DataRoot
$install = [IO.Path]::GetFullPath($InstallRoot)
$root = [IO.Path]::GetFullPath($DataRoot)
if ($HostName -notmatch '^(?=.{1,253}$)(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$') {
    throw 'Supply a concrete clinic-local DNS hostname matching the TLS certificate.'
}
$HostName = $HostName.ToLowerInvariant()
if ($PrivateSubnet -notmatch '^(?<ip>[0-9]{1,3}(?:\.[0-9]{1,3}){3})/(?<prefix>1[6-9]|2[0-9]|30)$') {
    throw 'Supply one explicit private IPv4 subnet with prefix /16 through /30.'
}
$prefix = [int]$Matches.prefix
$address = [Net.IPAddress]::Parse($Matches.ip)
$octets = $address.GetAddressBytes()
if (-not ($octets[0] -eq 10 -or ($octets[0] -eq 172 -and $octets[1] -ge 16 -and $octets[1] -le 31) -or ($octets[0] -eq 192 -and $octets[1] -eq 168))) { throw 'Only RFC1918 private IPv4 subnets are accepted.' }
function Get-IPv4Number([Net.IPAddress]$Address) {
    $b = $Address.GetAddressBytes()
    if ($b.Length -ne 4) { throw 'IPv4 required.' }
    return ([long]$b[0]*16777216 + [long]$b[1]*65536 + [long]$b[2]*256 + [long]$b[3])
}
$size = [long][Math]::Pow(2, 32-$prefix)
$network = Get-IPv4Number $address
if ($network % $size -ne 0) { throw 'The subnet must be a canonical network address.' }
$profile = Get-NetFirewallProfile -PolicyStore ActiveStore -Name Private
if (-not $profile.Enabled -or $profile.DefaultInboundAction -ne 'Block') { throw 'Private firewall must be enabled with default inbound Block.' }
$privateInterfaces = @(Get-NetConnectionProfile | Where-Object NetworkCategory -eq 'Private' | Select-Object -ExpandProperty InterfaceIndex)
$local = @(Get-NetIPAddress -AddressFamily IPv4 | Where-Object {
    $number = Get-IPv4Number ([Net.IPAddress]::Parse($_.IPAddress))
    $_.InterfaceIndex -in $privateInterfaces -and $number -ge $network -and $number -lt ($network+$size)
})
if (-not $local.Count) { throw 'No interface on the approved subnet has the Windows Private network profile.' }
$resolved = @([Net.Dns]::GetHostAddresses($HostName))
if ($resolved.Count -ne 1 -or $resolved[0].IPAddressToString -notin @($local.IPAddress)) { throw 'Clinic DNS must resolve to one approved local IPv4 address.' }
$config = Read-ClinicRuntimeConfig -Path (Join-Path $root 'config\client.json')
if ($config.mode -ne 'host') { throw 'LAN gateway requires an installed Host.' }
$upstream = [Uri]$config.apiBaseUrl
if ($upstream.Scheme -ne 'http' -or $upstream.Host -ne '127.0.0.1' -or $upstream.AbsolutePath -ne '/' -or $upstream.UserInfo -or $upstream.Query -or $upstream.Fragment) { throw 'Host must use the private loopback API.' }
if ((Get-Service SaadatClinicApi).Status -ne 'Running' -or (Get-Service SaadatClinicPostgreSQL).Status -ne 'Running') { throw 'Host API and PostgreSQL must be running.' }
$ready = Invoke-RestMethod -Uri ($upstream.AbsoluteUri + 'api/v1/health/ready/') -TimeoutSec 5
if ($ready.status -ne 'ready' -or $ready.database -ne 'ok' -or -not $ready.runtime_instance_id) { throw 'Host readiness could not be established.' }
$serviceId = 'SaadatClinicLan'
$ruleName = 'SaadatClinicLanHttps'
$gateway = Join-Path $install 'lan-gateway'
if ((Get-Service $serviceId -ErrorAction SilentlyContinue) -or (Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue) -or (Test-Path -LiteralPath $gateway)) { throw 'Existing gateway resources require explicit reviewed maintenance before reprovisioning.' }
if (@(Get-NetTCPConnection -LocalPort 443 -State Listen -ErrorAction SilentlyContinue).Count) { throw 'TCP 443 is already in use.' }
foreach ($inputFile in @($CaddyExecutable,$CertificatePem,$PrivateKeyPem,$TrustCaPem,$ClientCaPem,$ProbeClientCertificatePem,$ProbeClientPrivateKeyPem)) {
    $entry = Get-Item -LiteralPath $inputFile
    if ($entry.PSIsContainer -or ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Use ordinary approved input files, not links.' }
}
if ((Get-FileHash -LiteralPath $CaddyExecutable -Algorithm SHA256).Hash -ine $CaddySha256) { throw 'Approved Caddy binary SHA-256 mismatch.' }
$wrapperSource = Join-Path $install 'services\SaadatClinicApi.exe'
$python = Join-Path $install 'backend\venv\Scripts\python.exe'
foreach ($file in @($wrapperSource,$python)) { if (-not (Test-Path -LiteralPath $file -PathType Leaf)) { throw 'Installed Host runtime is incomplete.' } }
if (-not $PSCmdlet.ShouldProcess($HostName, 'Enable approved isolated LAN HTTPS gateway on TCP 443')) { return }
$registered = $false
$firewall = $false
try {
    $null = New-Item -ItemType Directory -Path $gateway
    Set-ClinicSecretReadAcl -Path $gateway -Directory
    $caddy = Join-Path $gateway 'caddy.exe'
    $wrapper = Join-Path $gateway 'SaadatClinicLan.exe'
    $certificate = Join-Path $gateway 'server.pem'
    $key = Join-Path $gateway 'server-key.pem'
    $ca = Join-Path $gateway 'ca.pem'
    $clientCa = Join-Path $gateway 'client-ca.pem'
    $registry = Join-Path $root 'lan-device-registry'
    $allowed = Join-Path $registry 'allowed-clients'
    $retired = Join-Path $registry 'revoked-clients'
    foreach ($directory in @($registry,$allowed,$retired)) {
        $null = New-Item -ItemType Directory -Path $directory -Force
        if ((Get-Item -LiteralPath $directory -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Device registry path cannot be a reparse point.' }
        Set-ClinicSecretReadAcl -Path $directory -Directory
    }
    Copy-Item -LiteralPath $CaddyExecutable -Destination $caddy
    Copy-Item -LiteralPath $wrapperSource -Destination $wrapper
    Copy-Item -LiteralPath $CertificatePem -Destination $certificate
    Copy-Item -LiteralPath $PrivateKeyPem -Destination $key
    Copy-Item -LiteralPath $TrustCaPem -Destination $ca
    Copy-Item -LiteralPath $ClientCaPem -Destination $clientCa
    # Only public device certificates belong in the allowlist. The temporary
    # probe private key is never copied into the gateway.
    $device = Read-ClinicDeviceCertificate -Path $ProbeClientCertificatePem -RequireCurrent
    $probeHash = $device.Fingerprint
    if (Test-Path -LiteralPath (Join-Path $retired ($probeHash + '.pem'))) { throw 'Probe credential was revoked.' }
    $probeLeaf = Join-Path $allowed ($probeHash + '.pem')
    if (-not (Test-Path -LiteralPath $probeLeaf)) {
        $stream=[IO.File]::Open($probeLeaf,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
        try { $bytes=[Text.Encoding]::ASCII.GetBytes($device.Pem); $stream.Write($bytes,0,$bytes.Length);$stream.Flush($true) } finally { $stream.Dispose() }
        Set-ClinicSecretReadAcl -Path $probeLeaf
    }
    foreach ($entry in @(Get-ChildItem -LiteralPath $allowed -Force)) {
        if ($entry.PSIsContainer -or $entry.Name -cnotmatch '^[a-f0-9]{64}\.pem
    foreach ($file in @($caddy,$wrapper,$certificate,$key,$ca,$clientCa)) { Set-ClinicSecretReadAcl -Path $file }
    if ((Get-FileHash -LiteralPath $caddy -Algorithm SHA256).Hash -ine $CaddySha256) { throw 'Staged gateway binary hash mismatch.' }
    $origin = "https://$HostName"
    $localOrigin = $upstream.GetLeftPart([UriPartial]::Authority)
    $cookieReplacement = '$1; Secure'
    $configuration = @"
{
    admin off
    auto_https off
    servers {
        protocols h1 h2
    }
}
https://$HostName {
    tls "$($certificate.Replace('\','/'))" "$($key.Replace('\','/'))" {
        client_auth {
            mode require_and_verify
            trust_pool file "$($clientCa.Replace('\','/'))"
            verifier leaf {
                folder "$($allowed.Replace('\','/'))"
            }
        }
    }
    route {
        @outside not remote_ip $PrivateSubnet
        respond @outside 403
        @maintenance path /api/v1/setup/initialize/ /api/v1/license/activate/
        respond @maintenance 403
        @unsafe {
            not method GET HEAD OPTIONS
            not header Origin $origin
        }
        respond @unsafe 403
        reverse_proxy /api/v1/* 127.0.0.1:$($upstream.Port) {
            header_up Host 127.0.0.1:$($upstream.Port)
            header_up Origin $localOrigin
            header_up Referer $localOrigin/
            header_down Set-Cookie "^(.+)$" "$cookieReplacement"
            header_down Cache-Control "no-store"
        }
        respond 404
    }
}
"@
    $caddyfile = Join-Path $gateway 'Caddyfile'
    [IO.File]::WriteAllText($caddyfile,$configuration,[Text.UTF8Encoding]::new($false))
    Set-ClinicSecretReadAcl -Path $caddyfile
    Invoke-ClinicNativeCommand -FilePath $caddy -ArgumentList @('validate','--config',$caddyfile,'--adapter','caddyfile') -FailureMessage 'Gateway configuration validation failed'
    $logs = Join-Path $root 'logs\lan'
    $null = New-Item -ItemType Directory -Path $logs -Force
    Set-ClinicRestrictedAcl -Path $logs -Directory
    $xml = Join-Path $gateway 'SaadatClinicLan.xml'
    New-ClinicWinSwConfig -Path $xml -ServiceId $serviceId -ServiceName 'Saadat Clinic LAN HTTPS' -Executable $caddy -Arguments ('run --config "'+$caddyfile+'" --adapter caddyfile') -WorkingDirectory $gateway -LogPath $logs -DependenciesXml '<depend>SaadatClinicApi</depend>'
    Set-ClinicSecretReadAcl -Path $xml
    Invoke-ClinicNativeCommand -FilePath $wrapper -ArgumentList @('install') -FailureMessage 'Gateway registration failed'
    $registered = $true
    Invoke-ClinicNativeCommand -FilePath $wrapper -ArgumentList @('start') -FailureMessage 'Gateway startup failed'
    $probe = @'
import json, ssl, sys, urllib.request
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
context = ssl.create_default_context(cafile=sys.argv[2])
context.load_cert_chain(sys.argv[4], sys.argv[5])
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=context))
with opener.open(sys.argv[1] + '/api/v1/health/ready/', timeout=5) as response:
    payload = json.loads(response.read(16384))
    if response.status != 200 or payload.get('status') != 'ready' or payload.get('runtime_instance_id') != sys.argv[3]:
        raise SystemExit(1)
'@
    $success = $false
    for ($attempt=0;$attempt -lt 10;$attempt++) {
        & $python -c $probe $origin $ca ([string]$ready.runtime_instance_id) $ProbeClientCertificatePem $ProbeClientPrivateKeyPem 2>$null
        if ($LASTEXITCODE -eq 0) { $success=$true;break }
        Start-Sleep -Seconds 2
    }
    if (-not $success) { throw 'Authenticated HTTPS readiness probe failed.' }
    # Require the unauthenticated TLS probe to fail before publishing.
    $negativeProbe = $probe.Replace('context.load_cert_chain(sys.argv[4], sys.argv[5])','')
    & $python -c $negativeProbe $origin $ca ([string]$ready.runtime_instance_id) 2>$null
    if ($LASTEXITCODE -eq 0) { throw 'Gateway incorrectly accepted a request without a device certificate.' }
    New-NetFirewallRule -Name $ruleName -DisplayName 'Saadat Clinic LAN HTTPS (lab)' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 443 -Program $caddy -Profile Private -RemoteAddress $PrivateSubnet | Out-Null
    $firewall = $true
    Write-Host "LAB_LAN_HTTPS_READY $origin"
    Write-Host ('Approved client CA SHA-256: ' + (Get-FileHash -LiteralPath $ca -Algorithm SHA256).Hash)
} catch {
    if ($firewall) { Remove-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue }
    if ($registered) {
        & $wrapper stop 2>$null | Out-Null
        & $wrapper uninstall 2>$null | Out-Null
    }
    throw
}
 -or (Read-ClinicDeviceCertificate -Path $entry.FullName).Fingerprint -cne $entry.BaseName -or (Test-Path -LiteralPath (Join-Path $retired $entry.Name))) { throw 'Invalid persistent device registry.' }
    }
    foreach ($file in @($caddy,$wrapper,$certificate,$key,$ca,$clientCa)) { Set-ClinicSecretReadAcl -Path $file }
    if ((Get-FileHash -LiteralPath $caddy -Algorithm SHA256).Hash -ine $CaddySha256) { throw 'Staged gateway binary hash mismatch.' }
    $origin = "https://$HostName"
    $localOrigin = $upstream.GetLeftPart([UriPartial]::Authority)
    $cookieReplacement = '$1; Secure'
    $configuration = @"
{
    admin off
    auto_https off
    servers {
        protocols h1 h2
    }
}
https://$HostName {
    tls "$($certificate.Replace('\','/'))" "$($key.Replace('\','/'))" {
        client_auth {
            mode require_and_verify
            trust_pool file "$($clientCa.Replace('\','/'))"
            verifier leaf {
                folder "$($allowed.Replace('\','/'))"
            }
        }
    }
    route {
        @outside not remote_ip $PrivateSubnet
        respond @outside 403
        @maintenance path /api/v1/setup/initialize/ /api/v1/license/activate/
        respond @maintenance 403
        @unsafe {
            not method GET HEAD OPTIONS
            not header Origin $origin
        }
        respond @unsafe 403
        reverse_proxy /api/v1/* 127.0.0.1:$($upstream.Port) {
            header_up Host 127.0.0.1:$($upstream.Port)
            header_up Origin $localOrigin
            header_up Referer $localOrigin/
            header_down Set-Cookie "^(.+)$" "$cookieReplacement"
            header_down Cache-Control "no-store"
        }
        respond 404
    }
}
"@
    $caddyfile = Join-Path $gateway 'Caddyfile'
    [IO.File]::WriteAllText($caddyfile,$configuration,[Text.UTF8Encoding]::new($false))
    Set-ClinicSecretReadAcl -Path $caddyfile
    Invoke-ClinicNativeCommand -FilePath $caddy -ArgumentList @('validate','--config',$caddyfile,'--adapter','caddyfile') -FailureMessage 'Gateway configuration validation failed'
    $logs = Join-Path $root 'logs\lan'
    $null = New-Item -ItemType Directory -Path $logs -Force
    Set-ClinicRestrictedAcl -Path $logs -Directory
    $xml = Join-Path $gateway 'SaadatClinicLan.xml'
    New-ClinicWinSwConfig -Path $xml -ServiceId $serviceId -ServiceName 'Saadat Clinic LAN HTTPS' -Executable $caddy -Arguments ('run --config "'+$caddyfile+'" --adapter caddyfile') -WorkingDirectory $gateway -LogPath $logs -DependenciesXml '<depend>SaadatClinicApi</depend>'
    Set-ClinicSecretReadAcl -Path $xml
    Invoke-ClinicNativeCommand -FilePath $wrapper -ArgumentList @('install') -FailureMessage 'Gateway registration failed'
    $registered = $true
    Invoke-ClinicNativeCommand -FilePath $wrapper -ArgumentList @('start') -FailureMessage 'Gateway startup failed'
    $probe = @'
import json, ssl, sys, urllib.request
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
context = ssl.create_default_context(cafile=sys.argv[2])
context.load_cert_chain(sys.argv[4], sys.argv[5])
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(), urllib.request.HTTPSHandler(context=context))
with opener.open(sys.argv[1] + '/api/v1/health/ready/', timeout=5) as response:
    payload = json.loads(response.read(16384))
    if response.status != 200 or payload.get('status') != 'ready' or payload.get('runtime_instance_id') != sys.argv[3]:
        raise SystemExit(1)
'@
    $success = $false
    for ($attempt=0;$attempt -lt 10;$attempt++) {
        & $python -c $probe $origin $ca ([string]$ready.runtime_instance_id) $ProbeClientCertificatePem $ProbeClientPrivateKeyPem 2>$null
        if ($LASTEXITCODE -eq 0) { $success=$true;break }
        Start-Sleep -Seconds 2
    }
    if (-not $success) { throw 'Authenticated HTTPS readiness probe failed.' }
    # Require the unauthenticated TLS probe to fail before publishing.
    $negativeProbe = $probe.Replace('context.load_cert_chain(sys.argv[4], sys.argv[5])','')
    & $python -c $negativeProbe $origin $ca ([string]$ready.runtime_instance_id) 2>$null
    if ($LASTEXITCODE -eq 0) { throw 'Gateway incorrectly accepted a request without a device certificate.' }
    New-NetFirewallRule -Name $ruleName -DisplayName 'Saadat Clinic LAN HTTPS (lab)' -Direction Inbound -Action Allow -Protocol TCP -LocalPort 443 -Program $caddy -Profile Private -RemoteAddress $PrivateSubnet | Out-Null
    $firewall = $true
    Write-Host "LAB_LAN_HTTPS_READY $origin"
    Write-Host ('Approved client CA SHA-256: ' + (Get-FileHash -LiteralPath $ca -Algorithm SHA256).Hash)
} catch {
    if ($firewall) { Remove-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue }
    if ($registered) {
        & $wrapper stop 2>$null | Out-Null
        & $wrapper uninstall 2>$null | Out-Null
    }
    throw
}
