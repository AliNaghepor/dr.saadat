Set-StrictMode -Version Latest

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
    if ([string]::IsNullOrWhiteSpace($Value)) { throw "Client installation requires an HTTPS clinic Host origin." }
    try { $uri = [Uri]$Value } catch { throw "Client API address is not a valid URI." }
    if ($Value -match '[?#\\]' -or $Value -notmatch '^https://[^/?#\\]+/?        throw "Client API address must be an HTTPS origin without credentials, path, query, or fragment."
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
    & icacls.exe $Path /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-19:$inheritance(F)" /C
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
        [Parameter(Mandatory)][string[]]$ArgumentList,
        [Parameter(Mandatory)][string]$FailureMessage
    )
    & $FilePath @ArgumentList
    if ($LASTEXITCODE -ne 0) { throw "$FailureMessage (exit code $LASTEXITCODE)." }
}

function Wait-ClinicHttpReady {
    param(
        [Parameter(Mandatory)][string]$Uri,
        [ValidateRange(1, 300)][int]$TimeoutSeconds = 90
    )
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Uri -Method Get -UseBasicParsing -TimeoutSec 5
            if ($response.StatusCode -eq 200) {
                $payload = $response.Content | ConvertFrom-Json
                if ($payload.status -eq "ready" -and $payload.database -eq "ok" -and $payload.installation -eq "configured" -and $payload.clinic -eq "configured") {
                    return
                }
            }
        } catch {
            # Retry until the bounded deadline; do not log response bodies or configuration secrets.
        }
        Start-Sleep -Seconds 2
    }
    throw "Clinic API did not report database and installation readiness at $Uri."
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

Export-ModuleMember -Function Assert-ClinicWindowsHost, Assert-ClinicInstallPaths, ConvertTo-ClinicApiOrigin, New-ClinicRandomSecret, Protect-ClinicMachineSecret, Unprotect-ClinicMachineSecret, Set-ClinicRestrictedAcl, Write-ClinicProtectedEnvironment, Set-ClinicSecretReadAcl, Invoke-ClinicNativeCommand, Wait-ClinicHttpReady, Wait-ClinicTcpPort
 -or
        -not $uri.IsAbsoluteUri -or $uri.Scheme -ne "https" -or
        -not [string]::IsNullOrEmpty($uri.UserInfo) -or
        $uri.AbsolutePath -ne "/" -or $uri.Query -or $uri.Fragment) {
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
    & icacls.exe $Path /inheritance:r /grant:r "*S-1-5-18:(F)" "*S-1-5-32-544:(F)" "*S-1-5-19:$inheritance(F)" /C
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
        [Parameter(Mandatory)][string[]]$ArgumentList,
        [Parameter(Mandatory)][string]$FailureMessage
    )
    & $FilePath @ArgumentList
    if ($LASTEXITCODE -ne 0) { throw "$FailureMessage (exit code $LASTEXITCODE)." }
}

function Wait-ClinicHttpReady {
    param(
        [Parameter(Mandatory)][string]$Uri,
        [ValidateRange(1, 300)][int]$TimeoutSeconds = 90
    )
    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        try {
            $response = Invoke-WebRequest -Uri $Uri -Method Get -UseBasicParsing -TimeoutSec 5
            if ($response.StatusCode -eq 200) {
                $payload = $response.Content | ConvertFrom-Json
                if ($payload.status -eq "ready" -and $payload.database -eq "ok" -and $payload.installation -eq "configured" -and $payload.clinic -eq "configured") {
                    return
                }
            }
        } catch {
            # Retry until the bounded deadline; do not log response bodies or configuration secrets.
        }
        Start-Sleep -Seconds 2
    }
    throw "Clinic API did not report database and installation readiness at $Uri."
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

Export-ModuleMember -Function Assert-ClinicWindowsHost, Assert-ClinicInstallPaths, ConvertTo-ClinicApiOrigin, New-ClinicRandomSecret, Protect-ClinicMachineSecret, Unprotect-ClinicMachineSecret, Set-ClinicRestrictedAcl, Write-ClinicProtectedEnvironment, Set-ClinicSecretReadAcl, Invoke-ClinicNativeCommand, Wait-ClinicHttpReady, Wait-ClinicTcpPort
