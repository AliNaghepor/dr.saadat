[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$InstallerScriptPath,
    [Parameter(Mandatory)][string]$ResultFile,
    [Parameter(Mandatory)][string]$LogFile,
    [Parameter(Mandatory)][ValidateSet("Host", "Client", "Auto")][string]$Role,
    [Parameter(Mandatory)][string]$BundleRoot,
    [string]$ApiBaseUrl,
    [string]$ClinicName,
    [string]$ResponsibleDoctorName = "",
    [string]$ClinicAddress = "",
    [string]$ClinicPhoneNumber = "",
    [string]$Timezone = "Asia/Tehran"
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$exitCode = 1
$transcriptStarted = $false
$resultDirectory = Split-Path -Parent $ResultFile
$logDirectory = Split-Path -Parent $LogFile

try {
    if (-not (Test-Path -LiteralPath $InstallerScriptPath -PathType Leaf)) {
        throw "Clinic runtime installer script is missing: $InstallerScriptPath"
    }
    if (-not (Test-Path -LiteralPath $BundleRoot -PathType Container)) {
        throw "Offline prerequisite bundle is missing: $BundleRoot"
    }

    $null = New-Item -ItemType Directory -Path $resultDirectory -Force
    $null = New-Item -ItemType Directory -Path $logDirectory -Force
    Remove-Item -LiteralPath $ResultFile -Force -ErrorAction SilentlyContinue

    Start-Transcript -Path $LogFile -Force | Out-Null
    $transcriptStarted = $true

    Write-Output "Saadat Clinic runtime provisioning started: $(Get-Date -Format o)"
    Write-Output "Selected installation role: $Role"

    $installerArguments = @{
        Role = $Role
        BundleRoot = $BundleRoot
    }

    if ($Role -eq "Host") {
        $installerArguments.ClinicName = $ClinicName
        $installerArguments.ResponsibleDoctorName = $ResponsibleDoctorName
        $installerArguments.ClinicAddress = $ClinicAddress
        $installerArguments.ClinicPhoneNumber = $ClinicPhoneNumber
        $installerArguments.Timezone = $Timezone
    }
    elseif ($Role -eq "Client") {
        $installerArguments.ApiBaseUrl = $ApiBaseUrl
    }

    & $InstallerScriptPath @installerArguments
    $exitCode = 0
    Write-Output "Saadat Clinic runtime provisioning completed successfully: $(Get-Date -Format o)"
}
catch {
    $exitCode = 1
    Write-Output "SAADAT_INSTALLER_ERROR: $($_.Exception.Message)"
    if ($_.ScriptStackTrace) {
        Write-Output $_.ScriptStackTrace
    }
}
finally {
    if ($transcriptStarted) {
        try {
            Stop-Transcript | Out-Null
        }
        catch {
            # Preserve the provisioning exit status even if transcript finalization fails.
        }
    }

    try {
        $temporaryResult = "$ResultFile.tmp"
        [IO.File]::WriteAllText($temporaryResult, [string]$exitCode, [Text.UTF8Encoding]::new($false))
        Move-Item -LiteralPath $temporaryResult -Destination $ResultFile -Force
    }
    catch {
        # The NSIS progress page will remain waiting if the result marker cannot be committed.
        # The transcript is still available at LogFile when it was successfully started.
    }
}

exit $exitCode
