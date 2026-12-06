[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$installerRoot = $PSScriptRoot
$modulePath = Join-Path $installerRoot "ClinicRuntime.Common.psm1"
$scriptPaths = @(
    $modulePath,
    (Join-Path $installerRoot "Install-ClinicRuntime.ps1"),
    (Join-Path $installerRoot "Remove-ClinicRuntime.ps1"),
    (Join-Path $installerRoot "Test-OfflinePrerequisiteBundle.ps1")
)

$repoRoot = [IO.Path]::GetFullPath((Join-Path $installerRoot "..\.."))
$nsisPath = Join-Path $repoRoot "desktop\installer.nsh"
$desktopPackagePath = Join-Path $repoRoot "desktop\package.json"
$scriptPaths += @(
    (Join-Path $repoRoot "scripts\Download-OfflinePrerequisites.ps1"),
    (Join-Path $repoRoot "scripts\New-OfflinePrerequisiteManifest.ps1"),
    (Join-Path $repoRoot "scripts\Test-OfflinePrerequisiteBundle.ps1"),
    (Join-Path $repoRoot "scripts\Test-OfflinePrerequisiteBundle.Tests.ps1")
)
if (-not (Test-Path -LiteralPath $nsisPath -PathType Leaf)) { throw "NSIS installer include is missing." }
$nsisContent = Get-Content -LiteralPath $nsisPath -Raw
foreach ($requiredMacro in @("!macro customPageAfterChangeDir", "!macro customInstall", "!macro customUnInstall", '${StrStr}')) {
    if (-not $nsisContent.Contains($requiredMacro)) { throw "NSIS installer include is missing required declaration: $requiredMacro" }
}
if ($nsisContent.Contains('\${')) { throw "NSIS macro references contain an invalid escaped prefix." }
$desktopPackage = Get-Content -LiteralPath $desktopPackagePath -Raw | ConvertFrom-Json
if ($desktopPackage.build.files -notcontains "request-origin.cjs") {
    throw "Electron packaging must include the request-origin security helper."
}

foreach ($path in $scriptPaths) {
    $tokens = $null
    $parseErrors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($path, [ref]$tokens, [ref]$parseErrors)
    if ($parseErrors.Count -gt 0) {
        $messages = ($parseErrors | ForEach-Object { $_.Message }) -join "; "
        throw "PowerShell syntax validation failed for '$path': $messages"
    }
}

Import-Module $modulePath -Force

Assert-ClinicWindowsHost -SkipAdministratorCheck

$validOrigin = ConvertTo-ClinicApiOrigin -Value "https://clinic.example:8443/"
if ($validOrigin -ne "https://clinic.example:8443") {
    throw "HTTPS origin normalization returned an unexpected value."
}

$invalidOrigins = @(
    "http://clinic.example",
    "https://clinic.example/api",
    "https://clinic.example?",
    "https://clinic.example#",
    "https://clinic.example/path/..",
    "https://clinic.example\\path",
    "https://user:password@clinic.example",
    "https://clinic.example?token=secret",
    "https://clinic.example#fragment"
)
foreach ($origin in $invalidOrigins) {
    $rejected = $false
    try { [void](ConvertTo-ClinicApiOrigin -Value $origin) } catch { $rejected = $true }
    if (-not $rejected) { throw "Unsafe Client API origin was accepted: $origin" }
}

$tempRoot = Join-Path ([IO.Path]::GetTempPath()) ("saadat-installer-path-test-" + [guid]::NewGuid().ToString("N"))
$installPath = Join-Path $tempRoot "application"
$dataPath = Join-Path $tempRoot "persistent-data"
Assert-ClinicInstallPaths -InstallRoot $installPath -DataRoot $dataPath

$nestedRejected = $false
try {
    Assert-ClinicInstallPaths -InstallRoot $installPath -DataRoot (Join-Path $installPath "data")
} catch {
    $nestedRejected = $true
}
if (-not $nestedRejected) { throw "Nested application/data directories were accepted." }

$secretA = New-ClinicRandomSecret -ByteCount 48
$secretB = New-ClinicRandomSecret -ByteCount 48
if ($secretA.Length -lt 60 -or $secretA -eq $secretB) {
    throw "Cryptographic runtime secret generation did not produce distinct high-entropy values."
}

if ($env:OS -eq "Windows_NT") {
    $plaintext = [Text.Encoding]::UTF8.GetBytes("installer-dpapi-roundtrip")
    $protected = Protect-ClinicMachineSecret -Plaintext $plaintext
    $unprotected = Unprotect-ClinicMachineSecret -Ciphertext $protected
    if ([Text.Encoding]::UTF8.GetString($unprotected) -ne "installer-dpapi-roundtrip") {
        throw "DPAPI LocalMachine protect/unprotect round-trip failed."
    }
    [Array]::Clear($plaintext, 0, $plaintext.Length)
    [Array]::Clear($unprotected, 0, $unprotected.Length)
}

Write-Host "PASS: installer PowerShell syntax, HTTPS Client origin validation, path separation, random secrets, and DPAPI round-trip."
