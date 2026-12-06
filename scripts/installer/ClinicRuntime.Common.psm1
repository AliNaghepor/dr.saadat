Set-StrictMode -Version Latest

function Assert-ClinicWindowsHost {
    $os = Get-CimInstance -ClassName Win32_OperatingSystem
    if ([int]$os.BuildNumber -lt 22000) {
        throw "Saadat Clinic installer requires Windows 11 (build 22000 or newer)."
    }
    if ($env:PROCESSOR_ARCHITECTURE -ne "AMD64" -and $env:PROCESSOR_ARCHITEW6432 -ne "AMD64") {
        throw "Saadat Clinic installer requires Windows x64."
    }
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($identity)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        throw "Run the installer from an elevated Administrator process."
    }
}

function Assert-ClinicInstallPaths {
    param(
        [Parameter(Mandatory)][string]$InstallRoot,
        [Parameter(Mandatory)][string]$DataRoot
    )
    foreach ($candidate in @($InstallRoot, $DataRoot)) {
        if (-not [IO.Path]::IsPathRooted($candidate)) {
            throw "Installation paths must be absolute: $candidate"
        }
    }
    $install = [IO.Path]::GetFullPath($InstallRoot).TrimEnd('\')
    $data = [IO.Path]::GetFullPath($DataRoot).TrimEnd('\')
    if ($install.Equals($data, [StringComparison]::OrdinalIgnoreCase) -or
        $install.StartsWith($data + '\', [StringComparison]::OrdinalIgnoreCase) -or
        $data.StartsWith($install + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw "Application and persistent data directories must be separate and non-nested."
    }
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
    return [Security.Cryptography.ProtectedData]::Protect(
        $Plaintext,
        $null,
        [Security.Cryptography.DataProtectionScope]::LocalMachine
    )
}

function Unprotect-ClinicMachineSecret {
    param([Parameter(Mandatory)][byte[]]$Ciphertext)
    Add-Type -AssemblyName System.Security
    return [Security.Cryptography.ProtectedData]::Unprotect(
        $Ciphertext,
        $null,
        [Security.Cryptography.DataProtectionScope]::LocalMachine
    )
}

function Set-ClinicRestrictedAcl {
    param(
        [Parameter(Mandatory)][string]$Path,
        [switch]$Directory
    )
    if (-not (Test-Path -LiteralPath $Path)) {
        throw "Cannot secure a path that does not exist: $Path"
    }
    $inheritance = if ($Directory) { '(OI)(CI)' } else { '' }
    & icacls.exe $Path /inheritance:r /grant:r "SYSTEM:(F)" "BUILTIN\Administrators:(F)" "NT AUTHORITY\LOCAL SERVICE:$inheritance(F)" /C
    if ($LASTEXITCODE -ne 0) {
        throw "Could not apply the required LocalService/SYSTEM/Administrators ACL to $Path."
    }
}

function Write-ClinicProtectedEnvironment {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][hashtable]$Environment
    )
    $json = $Environment | ConvertTo-Json -Depth 4
    $plain = [Text.Encoding]::UTF8.GetBytes($json)
    $protected = Protect-ClinicMachineSecret -Plaintext $plain
    $parent = Split-Path -Parent $Path
    $null = New-Item -ItemType Directory -Path $parent -Force
    [IO.File]::WriteAllBytes($Path, $protected)
    Set-ClinicRestrictedAcl -Path $parent -Directory
    Set-ClinicRestrictedAcl -Path $Path
    [Array]::Clear($plain, 0, $plain.Length)
}

function Write-ClinicServiceXml {
    param(
        [Parameter(Mandatory)][string]$Path,
        [Parameter(Mandatory)][string]$Executable,
        [Parameter(Mandatory)][string]$Arguments,
        [Parameter(Mandatory)][string]$WorkingDirectory,
        [Parameter(Mandatory)][string]$LogPath,
        [hashtable]$Environment = @{}
    )
    $escape = [System.Security.SecurityElement]
    $envXml = foreach ($key in ($Environment.Keys | Sort-Object)) {
        '<env name="{0}" value="{1}" />' -f $escape::Escape([string]$key), $escape::Escape([string]$Environment[$key])
    }
    $xml = @"
<service>
  <id>SaadatClinicApi</id>
  <name>Saadat Clinic API</name>
  <description>Local API service for Saadat Clinic desktop Host.</description>
  <executable>$($escape::Escape($Executable))</executable>
  <arguments>$($escape::Escape($Arguments))</arguments>
  <workingdirectory>$($escape::Escape($WorkingDirectory))</workingdirectory>
  <startmode>Automatic</startmode>
  <delayedAutoStart>true</delayedAutoStart>
  <onfailure action="restart" delay="10 sec" />
  <onfailure action="restart" delay="30 sec" />
  <onfailure action="none" />
  <resetfailure>1 hour</resetfailure>
  <logpath>$($escape::Escape($LogPath))</logpath>
  <log mode="roll" />
  <serviceaccount>
    <domain>NT AUTHORITY</domain>
    <user>LocalService</user>
  </serviceaccount>
  $($envXml -join [Environment]::NewLine)
</service>
"@
    $parent = Split-Path -Parent $Path
    $null = New-Item -ItemType Directory -Path $parent -Force
    [IO.File]::WriteAllText($Path, $xml, [Text.UTF8Encoding]::new($false))
}

function Invoke-ClinicNativeCommand {
    param(
        [Parameter(Mandatory)][string]$FilePath,
        [Parameter(Mandatory)][string[]]$ArgumentList,
        [Parameter(Mandatory)][string]$FailureMessage
    )
    & $FilePath @ArgumentList
    if ($LASTEXITCODE -ne 0) {
        throw "$FailureMessage (exit code $LASTEXITCODE)."
    }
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
        } finally {
            $client.Dispose()
        }
        Start-Sleep -Milliseconds 500
    }
    throw "Timed out waiting for $HostName port $Port."
}

Export-ModuleMember -Function Assert-ClinicWindowsHost, Assert-ClinicInstallPaths, New-ClinicRandomSecret, Protect-ClinicMachineSecret, Unprotect-ClinicMachineSecret, Set-ClinicRestrictedAcl, Write-ClinicProtectedEnvironment, Write-ClinicServiceXml, Invoke-ClinicNativeCommand, Wait-ClinicTcpPort
