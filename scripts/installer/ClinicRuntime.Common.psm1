Set-StrictMode -Version Latest

function Read-ClinicRuntimeConfig {
    param([Parameter(Mandatory)][string]$Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Clinic runtime configuration is missing: $Path"
    }

    try {
        $rawJson = [IO.File]::ReadAllText($Path, [Text.Encoding]::UTF8)
        $configuration = $rawJson | ConvertFrom-Json -ErrorAction Stop
    } catch {
        throw "Clinic runtime configuration is not valid UTF-8 JSON: $Path. $($_.Exception.Message)"
    }

    if ($null -eq $configuration -or $configuration -isnot [pscustomobject]) {
        throw "Clinic runtime configuration must contain a JSON object: $Path"
    }

    return $configuration
}

function Get-ClinicProgramFilesRoot {
    # ProgramFiles is redirected to Program Files (x86) in a 32-bit process.
    # ProgramW6432 always identifies the native 64-bit Program Files directory
    # on 64-bit Windows, which is the only supported installer target.
    $programFilesRoot = [Environment]::GetEnvironmentVariable("ProgramW6432", "Process")
    if ([string]::IsNullOrWhiteSpace($programFilesRoot)) {
        if ([Environment]::Is64BitOperatingSystem) {
            throw "Could not resolve the native 64-bit Program Files directory from ProgramW6432."
        }
        $programFilesRoot = [Environment]::GetFolderPath([Environment+SpecialFolder]::ProgramFiles)
    }
    if ([string]::IsNullOrWhiteSpace($programFilesRoot)) {
        throw "Could not resolve the Program Files installation directory."
    }
    return [IO.Path]::GetFullPath($programFilesRoot)
}

function Test-ClinicPythonRuntimeVersion {
    param([AllowNull()][string]$Version)

    if ([string]::IsNullOrWhiteSpace($Version)) { return $false }
    $parsedVersion = [version]::new(0, 0)
    if (-not [version]::TryParse($Version.Trim(), [ref]$parsedVersion)) { return $false }
    # Python extension wheels in the offline bundle target the stable CPython
    # 3.14 ABI. Patch releases can safely differ between clinic PCs.
    return ($parsedVersion.Major -eq 3 -and $parsedVersion.Minor -eq 14)
}

function Assert-ClinicWindowsHost {
    param([switch]$SkipAdministratorCheck)
    $os = Get-CimInstance -ClassName Win32_OperatingSystem
    if ([int]$os.BuildNumber -lt 22000 -or [int]$os.ProductType -ne 1) {
        throw "Saadat Clinic installer requires the Windows 11 workstation edition (build 22000 or newer)."
    }
    if (-not [Environment]::Is64BitOperatingSystem -or
        ($env:PROCESSOR_ARCHITECTURE -ne "AMD64" -and $env:PROCESSOR_ARCHITEW6432 -ne "AMD64")) {
        throw "Saadat Clinic installer requires Windows x64."
    }
    if (-not [Environment]::Is64BitProcess) {
        throw "Saadat Clinic runtime provisioning must run in 64-bit Windows PowerShell."
    }
    if (-not $SkipAdministratorCheck) {
        $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
        $principal = [Security.Principal.WindowsPrincipal]::new($identity)
        if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
            throw "Run the installer from an elevated Administrator process."
        }
    }
}

function Assert-ClinicInstallPaths {
    param(
        [Parameter(Mandatory)][string]$InstallRoot,
        [Parameter(Mandatory)][string]$DataRoot
    )
    foreach ($candidate in @($InstallRoot, $DataRoot)) {
        if (-not [IO.Path]::IsPathRooted($candidate)) { throw "Installation paths must be absolute: $candidate" }
    }
    $install = [IO.Path]::GetFullPath($InstallRoot).TrimEnd('\')
    $data = [IO.Path]::GetFullPath($DataRoot).TrimEnd('\')
    if ($install.Equals($data, [StringComparison]::OrdinalIgnoreCase) -or
        $install.StartsWith($data + '\', [StringComparison]::OrdinalIgnoreCase) -or
        $data.StartsWith($install + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Application and persistent data directories must be separate and non-nested."
    }
}

function ConvertTo-ClinicApiOrigin {
    param([Parameter(Mandatory)][string]$Value)

    if ([string]::IsNullOrWhiteSpace($Value)) {
        throw "Client installation requires an HTTPS clinic Host origin."
    }
    if ($Value -match '[?#\\\\]' -or $Value -notmatch '^https://[^/?#\\\\]+/?$') {
        throw "Client API address must be an HTTPS origin without credentials, path, query, or fragment."
    }

    try {
        $uri = [Uri]$Value
    } catch {
        throw "Client API address is not a valid URI."
    }
    if (-not $uri.IsAbsoluteUri -or
        $uri.Scheme -ne "https" -or
        -not [string]::IsNullOrEmpty($uri.UserInfo) -or
        $uri.AbsolutePath -ne "/" -or
        -not [string]::IsNullOrEmpty($uri.Query) -or
        -not [string]::IsNullOrEmpty($uri.Fragment)) {
        throw "Client API address must be an HTTPS origin without credentials, path, query, or fragment."
    }

    return $uri.GetLeftPart([UriPartial]::Authority)
}

function New-ClinicRandomSecret {
    param([ValidateRange(32, 256)][int]$ByteCount = 64)
    $bytes = New-Object byte[] $ByteCount
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', '-').Replace('/', '_')
}

function Protect-ClinicMachineSecret {
    param([Parameter(Mandatory)][byte[]]$Plaintext)
    Add-Type -AssemblyName System.Security
    return [Security.Cryptography.ProtectedData]::Protect($Plaintext, $null, [Security.Cryptography.DataProtectionScope]::LocalMachine)
}

function Unprotect-ClinicMachineSecret {
    param([Parameter(Mandatory)][byte[]]$Ciphertext)
    Add-Type -AssemblyName System.Security
    return [Security.Cryptography.ProtectedData]::Unprotect($Ciphertext, $null, [Security.Cryptography.DataProtectionScope]::LocalMachine)
}

function Set-ClinicRestrictedAcl {
    param([Parameter(Mandatory)][string]$Path, [switch]$Directory)
    if (-not (Test-Path -LiteralPath $Path)) { throw "Cannot secure a path that does not exist: $Path" }
    $inheritance = if ($Directory) { '(OI)(CI)' } else { '' }
    $systemGrant = "*S-1-5-18:$inheritance(F)"
    $administratorsGrant = "*S-1-5-32-544:$inheritance(F)"
    $serviceGrant = "*S-1-5-19:$inheritance(F)"
    & icacls.exe $Path /inheritance:r /grant:r $systemGrant $administratorsGrant $serviceGrant /C
    if ($LASTEXITCODE -ne 0) { throw "Could not apply the required LocalService/SYSTEM/Administrators ACL to $Path." }
}

function Set-ClinicSecretReadAcl {
    param([Parameter(Mandatory)][string]$Path, [switch]$Directory)
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Cannot secure a missing secret path: $Path"
    }
    $serviceGrant = if ($Directory) { "*S-1-5-19:(OI)(CI)(RX)" } else { "*S-1-5-19:(R)" }
    & icacls.exe $Path /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" $serviceGrant /C
    if ($LASTEXITCODE -ne 0) {
        throw "Could not apply read-only LocalService access to secret path $Path."
    }
}

function Write-ClinicProtectedEnvironment {
    param([Parameter(Mandatory)][string]$Path, [Parameter(Mandatory)][hashtable]$Environment)
    $json = $Environment | ConvertTo-Json -Depth 4
    $plain = [Text.Encoding]::UTF8.GetBytes($json)
    try {
        $protected = Protect-ClinicMachineSecret -Plaintext $plain
        $parent = Split-Path -Parent $Path
        $null = New-Item -ItemType Directory -Path $parent -Force
        Set-ClinicSecretReadAcl -Path $parent -Directory
        [IO.File]::WriteAllBytes($Path, $protected)
        Set-ClinicSecretReadAcl -Path $Path
    } finally {
        [Array]::Clear($plain, 0, $plain.Length)
    }
}

function Invoke-ClinicNativeCommand {
    param(
        [Parameter(Mandatory)][string]$FilePath,
        [Parameter(Mandatory)][AllowEmptyString()][string[]]$ArgumentList,
        [Parameter(Mandatory)][string]$FailureMessage
    )
    & $FilePath @ArgumentList
    if ($LASTEXITCODE -ne 0) { throw "$FailureMessage (exit code $LASTEXITCODE)." }
}

function Get-ClinicAvailableLoopbackPort {
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, 0)
    try {
        $listener.Start()
        return [int]$listener.LocalEndpoint.Port
    } finally {
        $listener.Stop()
    }
}

function Test-ClinicLoopbackPortAvailable {
    param([Parameter(Mandatory)][ValidateRange(1, 65535)][int]$Port)
    $listener = [Net.Sockets.TcpListener]::new([Net.IPAddress]::Loopback, $Port)
    try {
        $listener.Start()
        return $true
    } catch {
        return $false
    } finally {
        $listener.Stop()
    }
}

function Wait-ClinicHttpReady {
    param(
        [Parameter(Mandatory)][string]$Uri,
        [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F-]{36}$')][string]$ExpectedRuntimeInstanceId,
        [ValidateRange(1, 300)][int]$TimeoutSeconds = 90
    )
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Uri -Method Get -UseBasicParsing -TimeoutSec 5
            if ($response.StatusCode -eq 200) {
                $payload = $response.Content | ConvertFrom-Json
                if ($payload.status -eq "ready" -and $payload.database -eq "ok" -and $payload.installation -eq "configured" -and $payload.clinic -eq "configured" -and $payload.runtime_instance_id -eq $ExpectedRuntimeInstanceId) {
                    return
                }
            }
        } catch {
            # Retry until the bounded deadline; do not log response bodies or configuration secrets.
        }
        Start-Sleep -Seconds 2
    }
    throw "The configured Clinic API instance did not report database and installation readiness at $Uri."
}

function Wait-ClinicTcpPort {
    param(
        [Parameter(Mandatory)][string]$HostName,
        [Parameter(Mandatory)][int]$Port,
        [ValidateRange(1, 300)][int]$TimeoutSeconds = 60
    )
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        $client = [Net.Sockets.TcpClient]::new()
        try {
            $result = $client.BeginConnect($HostName, $Port, $null, $null)
            if ($result.AsyncWaitHandle.WaitOne(1000) -and $client.Connected) {
                $client.EndConnect($result)
                return
            }
        } catch {
            # Retry until the bounded deadline.
        } finally { $client.Dispose() }
        Start-Sleep -Milliseconds 500
    }
    throw "Timed out waiting for $HostName port $Port."
}

function New-ClinicWinSwConfig {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$ServiceId,
        [Parameter(Mandatory)][string]$ServiceName,
        [Parameter(Mandatory)][string]$Executable,
        [string]$Arguments = "",
        [string]$WorkingDirectory = "",
        [Parameter(Mandatory)][string]$LogPath,
        [string]$EnvironmentXml = "",
        [string]$DependenciesXml = "",
        [string]$StartArguments = "",
        [string]$StopExecutable = "",
        [string]$StopArguments = ""
    )
    if ($StopArguments) {
        if (-not $StopExecutable -or -not $StartArguments) {
            throw "WinSW graceful-stop configuration requires start arguments and a stop executable."
        }
        $argumentsXml = '<startarguments>{0}</startarguments><stopexecutable>{1}</stopexecutable><stoparguments>{2}</stoparguments>' -f [System.Security.SecurityElement]::Escape($StartArguments), [System.Security.SecurityElement]::Escape($StopExecutable), [System.Security.SecurityElement]::Escape($StopArguments)
    } else {
        $argumentsXml = '<arguments>{0}</arguments>' -f [System.Security.SecurityElement]::Escape($Arguments)
    }
    $xml = @"
<service>
  <id>$([System.Security.SecurityElement]::Escape($ServiceId))</id>
  <name>$([System.Security.SecurityElement]::Escape($ServiceName))</name>
  <description>Saadat Clinic local runtime service.</description>
  <executable>$([System.Security.SecurityElement]::Escape($Executable))</executable>
  $argumentsXml
  <workingdirectory>$([System.Security.SecurityElement]::Escape($WorkingDirectory))</workingdirectory>
  <startmode>Automatic</startmode>
  <delayedAutoStart>true</delayedAutoStart>
  <onfailure action="restart" delay="10 sec" />
  <onfailure action="restart" delay="30 sec" />
  <onfailure action="none" />
  <resetfailure>1 hour</resetfailure>
  <logpath>$([System.Security.SecurityElement]::Escape($LogPath))</logpath>
  <log mode="roll" />
  <stoptimeout>60sec</stoptimeout>
  <serviceaccount><domain>NT AUTHORITY</domain><user>LocalService</user></serviceaccount>
  $DependenciesXml
  $EnvironmentXml
</service>
"@
    $parent = Split-Path -Parent $Path
    $null = New-Item -ItemType Directory -Path $parent -Force
    [IO.File]::WriteAllText($Path, $xml, [Text.UTF8Encoding]::new($false))
}

function Read-ClinicDeviceCertificate {
    param([Parameter(Mandatory)][string]$Path,[switch]$RequireCurrent)
    $entry=Get-Item -LiteralPath $Path -Force
    if ($entry.PSIsContainer -or ($entry.Attributes -band [IO.FileAttributes]::ReparsePoint) -or $entry.Length -gt 65536) { throw 'Invalid public device certificate file.' }
    $pem=[IO.File]::ReadAllText($entry.FullName)
    if ($pem -notmatch '\A\s*-----BEGIN CERTIFICATE-----\s+(?<body>[A-Za-z0-9+/=\r\n]+)\s*-----END CERTIFICATE-----\s*\z') { throw 'Exactly one public leaf certificate is required.' }
    $cert=[Security.Cryptography.X509Certificates.X509Certificate2]::new([Convert]::FromBase64String($Matches.body))
    try {
        $eku=@($cert.Extensions | Where-Object {$_.Oid.Value -eq '2.5.29.37'})
        $bc=@($cert.Extensions | Where-Object {$_.Oid.Value -eq '2.5.29.19'})
        if ($bc.Count -ne 1 -or ([Security.Cryptography.X509Certificates.X509BasicConstraintsExtension]$bc[0]).CertificateAuthority) { throw 'CA certificates cannot be enrolled as devices.' }
        if ($eku.Count -ne 1 -or '1.3.6.1.5.5.7.3.2' -notin @(([Security.Cryptography.X509Certificates.X509EnhancedKeyUsageExtension]$eku[0]).EnhancedKeyUsages | ForEach-Object Value)) { throw 'Device certificate requires Client Authentication EKU.' }
        if ($RequireCurrent -and ($cert.NotBefore -gt [DateTime]::Now -or $cert.NotAfter -le [DateTime]::Now)) { throw 'Device certificate is not currently valid.' }
        $sha=[Security.Cryptography.SHA256]::Create()
        try { $hash=[BitConverter]::ToString($sha.ComputeHash($cert.RawData)).Replace('-','').ToLowerInvariant() } finally { $sha.Dispose() }
        return [pscustomobject]@{Fingerprint=$hash;Pem=$pem;NotAfter=$cert.NotAfter.ToUniversalTime()}
    } finally { $cert.Dispose() }
}

Export-ModuleMember -Function Read-ClinicDeviceCertificate, Read-ClinicRuntimeConfig, Get-ClinicProgramFilesRoot, Test-ClinicPythonRuntimeVersion, Assert-ClinicWindowsHost, Assert-ClinicInstallPaths, ConvertTo-ClinicApiOrigin, New-ClinicRandomSecret, Protect-ClinicMachineSecret, Unprotect-ClinicMachineSecret, Set-ClinicRestrictedAcl, Write-ClinicProtectedEnvironment, Set-ClinicSecretReadAcl, Invoke-ClinicNativeCommand, Wait-ClinicHttpReady, Wait-ClinicTcpPort, Get-ClinicAvailableLoopbackPort, Test-ClinicLoopbackPortAvailable, New-ClinicWinSwConfig
