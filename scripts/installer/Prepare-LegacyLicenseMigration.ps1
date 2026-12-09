<#
Prepare a pre-licensing Host for the licensed installer.
This tool never creates users, alters database records, or grants a license.
Run only after an independently verified backup and explicit owner approval.
Keep the old PostgreSQL service running and stop the old API service first.
#>
[CmdletBinding(SupportsShouldProcess = $true, ConfirmImpact = "High")]
param(
    [Parameter(Mandatory)][string]$BundleRoot,
    [switch]$BackupVerified
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
Import-Module (Join-Path $PSScriptRoot "ClinicRuntime.Common.psm1") -Force
$principal = [Security.Principal.WindowsPrincipal]::new(
    [Security.Principal.WindowsIdentity]::GetCurrent()
)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Legacy migration requires an elevated administrator session."
}
if (-not $BackupVerified) {
    throw "Verify a complete recoverable backup before explicitly acknowledging -BackupVerified."
}

$root = Join-Path $env:ProgramData "SaadatClinic"
$config = Read-ClinicRuntimeConfig -Path (Join-Path $root "config\client.json")
if ($config.mode -ne "host") { throw "Legacy migration is available only on an existing Host." }
if ((Get-Service -Name "SaadatClinicApi").Status -ne "Stopped" -or
    (Get-Service -Name "SaadatClinicPostgreSQL").Status -ne "Running") {
    throw "Stop the old API service and keep the original PostgreSQL service running."
}
$bundle = [IO.Path]::GetFullPath($BundleRoot)
& (Join-Path $PSScriptRoot "Test-OfflinePrerequisiteBundle.ps1") -BundleRoot $bundle
$policyPath = Join-Path $bundle "license-policy.json"
if (-not (Test-Path -LiteralPath $policyPath -PathType Leaf)) {
    throw "A verified vendor release policy is required."
}
$secretPath = Join-Path $root "secrets\api-service.dpapi"
$anchorRoot = Join-Path $root "license-anchor"
$anchorPath = Join-Path $anchorRoot "state.json"
if (Test-Path -LiteralPath $anchorRoot) {
    throw "Existing external anchor resources detected; explicit recovery is required."
}
$backupPath = Join-Path $root "secrets\api-service.pre-license.dpapi"
if (Test-Path -LiteralPath $backupPath) {
    throw "A previous migration backup exists; do not retry by replacing it."
}
$python = Join-Path (Get-ClinicProgramFilesRoot) "SaadatClinic\backend\venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "The original Host backend runtime is required for the legacy database check."
}

function New-Base64Secret {
    $bytes = New-Object byte[] 32
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $rng.GetBytes($bytes)
        return [Convert]::ToBase64String($bytes)
    } finally {
        $rng.Dispose()
        [Array]::Clear($bytes, 0, $bytes.Length)
    }
}

# The probe receives the existing DB URL only in process environment, not argv.
# It performs read-only checks and outputs only the expected success marker.
$probe = @'
import json
import os
import re
import base64
from pathlib import Path
from uuid import UUID
import psycopg

def unique(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate key")
        result[key] = value
    return result

try:
    policy = json.loads(Path(os.environ["DR_MIGRATION_POLICY"]).read_text(
        encoding="utf-8-sig"), object_pairs_hook=unique)
    if set(policy) != {"public_keys", "clock_tolerance_seconds", "revocation_maximum_lifetime_seconds"}:
        raise ValueError("invalid policy")
    keys = policy["public_keys"]
    tolerance = policy["clock_tolerance_seconds"]
    maximum = policy["revocation_maximum_lifetime_seconds"]
    if type(maximum) is not int or not 1 <= maximum <= 999999999:
        raise ValueError("invalid revocation policy")
    if not isinstance(keys, dict) or not keys or type(tolerance) is not int or not 0 <= tolerance <= 999999999:
        raise ValueError("invalid policy")
    for key_id, value in keys.items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}", key_id):
            raise ValueError("invalid key ID")
        decoded = base64.b64decode(value, validate=True)
        if len(decoded) != 32 or base64.b64encode(decoded).decode("ascii") != value:
            raise ValueError("invalid key")
    with psycopg.connect(os.environ["DR_MIGRATION_DATABASE_URL"], connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("SET LOCAL statement_timeout = '10s'")
            cur.execute("SELECT current_database()")
            if cur.fetchone()[0] != "dr_saadat":
                raise ValueError("wrong database")
            cur.execute("SELECT name FROM django_migrations WHERE app = 'clinic'")
            migrations = {row[0] for row in cur.fetchall()}
            if migrations != {"0001_initial", "0002_prevent_installation_delete"}:
                raise ValueError("not a supported pre-license schema")
            cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema = 'public' AND table_name = 'clinic_installation'")
            columns = {row[0] for row in cur.fetchall()}
            if columns != {"id", "installation_id", "singleton_key", "created_at"}:
                raise ValueError("unexpected installation schema")
            cur.execute("SELECT installation_id, singleton_key FROM clinic_installation")
            rows = cur.fetchall()
            if len(rows) != 1 or rows[0][1] != 1 or UUID(str(rows[0][0])).int == 0:
                raise ValueError("unexpected installation identity")
            cur.execute("SELECT count(*) FROM clinic_clinicprofile")
            if cur.fetchone()[0] != 1:
                raise ValueError("unexpected clinic provisioning state")
except Exception:
    raise SystemExit("Legacy database or policy verification failed; no credentials changed.")
print("LEGACY_LICENSE_PREFLIGHT_OK:" + str(rows[0][0]))
'@

$plain = Unprotect-ClinicMachineSecret -Ciphertext ([IO.File]::ReadAllBytes($secretPath))
$envNames = @("DR_MIGRATION_DATABASE_URL", "DR_MIGRATION_POLICY",
    "DR_MIGRATION_ANCHOR_PATH", "DR_MIGRATION_ANCHOR_KEY", "DR_MIGRATION_INSTALLATION_ID")
$oldEnv = @{}
foreach ($name in $envNames) { $oldEnv[$name] = [Environment]::GetEnvironmentVariable($name, "Process") }
$tempPath = $null
try {
    $stored = [Text.Encoding]::UTF8.GetString($plain) | ConvertFrom-Json
    $settings = @{}
    foreach ($property in $stored.PSObject.Properties) {
        if ($property.Value -isnot [string]) { throw "Invalid legacy protected configuration." }
        $settings[$property.Name] = $property.Value
    }
    # Partial licensing configuration is a recovery case, never a migration.
    foreach ($key in @($settings.Keys)) {
        if ($key -like "DR_LICENSE_*" -or $key -like "DR_INITIAL_SETUP_*") {
            throw "Existing licensing or setup configuration detected; refusing to replace credentials."
        }
    }
    if ([string]$settings.DATABASE_URL -cnotmatch '^postgresql://dr_saadat:[A-Za-z0-9_-]+@127\.0\.0\.1:[0-9]{1,5}/dr_saadat\z' -or
        $settings.DJANGO_DEBUG -ne "false") {
        throw "The existing protected configuration is not the supported loopback Host."
    }
    [Environment]::SetEnvironmentVariable("DR_MIGRATION_DATABASE_URL", $settings.DATABASE_URL, "Process")
    [Environment]::SetEnvironmentVariable("DR_MIGRATION_POLICY", $policyPath, "Process")
    $result = @($probe | & $python -)
    if ($LASTEXITCODE -ne 0 -or $result.Count -ne 1 -or
        $result[0] -cnotmatch '^LEGACY_LICENSE_PREFLIGHT_OK:[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z') {
        throw "Legacy migration preflight failed. Protected configuration was not changed."
    }
    if (-not $PSCmdlet.ShouldProcess($secretPath, "Add protected licensing configuration to the verified pre-license Host")) { return }
    $policy = Get-Content -LiteralPath $policyPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $settings["DR_LICENSE_PUBLIC_KEYS"] = $policy.public_keys | ConvertTo-Json -Compress
    $settings["DR_LICENSE_CLOCK_TOLERANCE_SECONDS"] = [string]$policy.clock_tolerance_seconds
    $settings["DR_LICENSE_REVOCATION_MAX_SECONDS"] = [string]$policy.revocation_maximum_lifetime_seconds
    $settings["DR_LICENSE_STATE_KEY"] = New-Base64Secret
    $settings["DR_LICENSE_ACTIVATION_TOKEN"] = New-Base64Secret
    $settings["DR_INITIAL_SETUP_TOKEN"] = New-Base64Secret
    $settings["DR_LICENSE_ANCHOR_PATH"] = $anchorPath
    $installationId = $result[0].Substring("LEGACY_LICENSE_PREFLIGHT_OK:".Length)

    # The old backend has no anchor module; use the same canonical v1 format
    # with its Python standard library. The directory is provisioned exactly once.
    $null = New-Item -ItemType Directory -Path $anchorRoot
    Set-ClinicRestrictedAcl -Path $anchorRoot -Directory
    [Environment]::SetEnvironmentVariable("DR_MIGRATION_ANCHOR_PATH", $anchorPath, "Process")
    [Environment]::SetEnvironmentVariable("DR_MIGRATION_ANCHOR_KEY", $settings["DR_LICENSE_STATE_KEY"], "Process")
    [Environment]::SetEnvironmentVariable("DR_MIGRATION_INSTALLATION_ID", $installationId, "Process")
    $anchorProbe = @'
import base64
import hashlib
import hmac
import json
import os
from pathlib import Path
from uuid import UUID

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode("ascii")

try:
    key = base64.b64decode(os.environ["DR_MIGRATION_ANCHOR_KEY"], validate=True)
    if len(key) != 32:
        raise ValueError("invalid key")
    record = {
        "version": 1,
        "installation_id": str(UUID(os.environ["DR_MIGRATION_INSTALLATION_ID"])),
        "state_digest": None,
    }
    mac = hmac.new(key, b"dr-license-anchor-v1\x00" + canonical(record), hashlib.sha256).hexdigest()
    with Path(os.environ["DR_MIGRATION_ANCHOR_PATH"]).open("xb") as stream:
        stream.write(canonical({"record": record, "mac": mac}))
        stream.flush()
        os.fsync(stream.fileno())
except Exception:
    raise SystemExit("External license anchor provisioning failed; recovery required.")
print("LEGACY_LICENSE_ANCHOR_OK")
'@
    $anchorResult = @($anchorProbe | & $python -)
    if ($LASTEXITCODE -ne 0 -or $anchorResult.Count -ne 1 -or $anchorResult[0] -cne "LEGACY_LICENSE_ANCHOR_OK") {
        throw "Legacy external anchor initialization failed. Do not retry by deleting the anchor."
    }
    [Environment]::SetEnvironmentVariable("DR_MIGRATION_ANCHOR_KEY", $null, "Process")

    $tempPath = Join-Path (Split-Path -Parent $secretPath) ("legacy-migration-" + [Guid]::NewGuid().ToString("N") + ".dpapi")
    Write-ClinicProtectedEnvironment -Path $tempPath -Environment $settings
    # Retain the original encrypted configuration. No plaintext backup is written.
    [IO.File]::Replace($tempPath, $secretPath, $backupPath)
    Set-ClinicSecretReadAcl -Path $secretPath
    Set-ClinicSecretReadAcl -Path $backupPath
    Write-Host "PASS: protected legacy licensing configuration prepared. No database or user records were changed."
    Write-Host "The installation still requires a valid signed license; existing accounts are preserved."
} finally {
    foreach ($name in $envNames) { [Environment]::SetEnvironmentVariable($name, $oldEnv[$name], "Process") }
    if ($tempPath -and (Test-Path -LiteralPath $tempPath)) { Remove-Item -LiteralPath $tempPath -Force }
    [Array]::Clear($plain, 0, $plain.Length)
}
