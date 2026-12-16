[CmdletBinding()]
param()
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$repoRoot = Split-Path -Parent $PSScriptRoot
$tempRoot = Join-Path ([System.IO.Path]::GetTempPath()) ("dr-offline-bundle-test-" + [guid]::NewGuid().ToString("N"))
$bundleRoot = Join-Path $tempRoot "offline"
try {
    $null = New-Item -ItemType Directory -Path (Join-Path $bundleRoot "wheelhouse") -Force
    Set-Content -LiteralPath (Join-Path $bundleRoot "python-3.14.10-amd64.exe") -Value "test-python-payload"
    Set-Content -LiteralPath (Join-Path $bundleRoot "postgresql-18.7-1-windows-x64-binaries.zip") -Value "test-postgresql-payload"
    Set-Content -LiteralPath (Join-Path $bundleRoot "WinSW-x64.exe") -Value "test-service-wrapper-payload"
    Set-Content -LiteralPath (Join-Path $bundleRoot "vc_redist.x64.exe") -Value "test-vc-runtime-payload"
    Set-Content -LiteralPath (Join-Path $bundleRoot "wheelhouse\dr_saadat_backend-0.1.1-py3-none-any.whl") -Value "test-backend-wheel"
    Set-Content -LiteralPath (Join-Path $bundleRoot "wheelhouse\sample-dependency-1.0-py3-none-any.whl") -Value "test-dependency-wheel"
    Push-Location $repoRoot
    try {
        & (Join-Path $PSScriptRoot "New-OfflinePrerequisiteManifest.ps1") -BundleRoot $bundleRoot
        & (Join-Path $PSScriptRoot "Test-OfflinePrerequisiteBundle.ps1") -BundleRoot $bundleRoot
        $backendWheel = Join-Path $bundleRoot "wheelhouse\dr_saadat_backend-0.1.1-py3-none-any.whl"
        $staleBackendWheel = Join-Path $bundleRoot "wheelhouse\dr_saadat_backend-0.1.0-py3-none-any.whl"
        Move-Item -LiteralPath $backendWheel -Destination $staleBackendWheel
        $rejectedStaleBackend = $false
        try {
            & (Join-Path $PSScriptRoot "New-OfflinePrerequisiteManifest.ps1") -BundleRoot $bundleRoot
        } catch {
            $rejectedStaleBackend = $true
        }
        Move-Item -LiteralPath $staleBackendWheel -Destination $backendWheel
        if (-not $rejectedStaleBackend) {
            throw "Manifest generator accepted a stale backend wheel version."
        }
        Add-Content -LiteralPath (Join-Path $bundleRoot "python-3.14.10-amd64.exe") -Value "tampered"
        $rejectedTamper = $false
        try { & (Join-Path $PSScriptRoot "Test-OfflinePrerequisiteBundle.ps1") -BundleRoot $bundleRoot } catch { $rejectedTamper = $true }
        if (-not $rejectedTamper) { throw "Verifier accepted a modified prerequisite; tamper detection is broken." }
        & (Join-Path $PSScriptRoot "New-OfflinePrerequisiteManifest.ps1") -BundleRoot $bundleRoot
        Add-Content -LiteralPath (Join-Path $bundleRoot "wheelhouse\sample-dependency-1.0-py3-none-any.whl") -Value "tampered"
        $rejectedWheelTamper = $false
        try { & (Join-Path $PSScriptRoot "Test-OfflinePrerequisiteBundle.ps1") -BundleRoot $bundleRoot } catch { $rejectedWheelTamper = $true }
        if (-not $rejectedWheelTamper) { throw "Verifier accepted a modified Python wheel; tamper detection is broken." }
        # Rebuild the manifest for the current fixture, then bind the license policy.
        $policyPath = Join-Path $bundleRoot "license-policy.json"
        [IO.File]::WriteAllText($policyPath, '{"public_keys":{"test":"fixture"},"clock_tolerance_seconds":0}')
        & (Join-Path $PSScriptRoot "New-OfflinePrerequisiteManifest.ps1") -BundleRoot $bundleRoot
        & (Join-Path $PSScriptRoot "Test-OfflinePrerequisiteBundle.ps1") -BundleRoot $bundleRoot
        Add-Content -LiteralPath $policyPath -Value "tampered"
        $rejectedPolicyTamper = $false
        try { & (Join-Path $PSScriptRoot "Test-OfflinePrerequisiteBundle.ps1") -BundleRoot $bundleRoot } catch { $rejectedPolicyTamper = $true }
        if (-not $rejectedPolicyTamper) { throw "Verifier accepted a modified license policy." }
        Write-Host "PASS: valid bundle accepted; modified prerequisite, wheel and license policy rejected."
    } finally { Pop-Location }
} finally {
    if (Test-Path -LiteralPath $tempRoot) { Remove-Item -LiteralPath $tempRoot -Recurse -Force }
}
