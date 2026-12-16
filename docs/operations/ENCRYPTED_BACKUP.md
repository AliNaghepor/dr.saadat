# DR-09-03: Encrypted and scheduled backups

## Scope and trust boundary

Backups are created on the clinic Host, never by a desktop client. Each archive contains one PostgreSQL database dump and the associated private patient-document files. It is a portable encrypted file, but decryption requires the separate backup-encryption key. The key is deliberately never included in the archive.

The implementation does not upload backups to a cloud provider or network share. Configure a protected external destination or copy the completed archive through an approved offline transfer process. The destination must be separate from the live database and document volume to protect against Host disk failure.

## Archive format and protection

- PostgreSQL is captured with the PostgreSQL 18 `pg_dump` client in custom format. The process receives its database password through its environment, never a command-line argument; stdout/stderr are suppressed so credentials and data are not written into the application log.
- The private document storage tree is copied to a temporary snapshot. Symlinks and special files are rejected. Each document record in PostgreSQL must have a matching file with the recorded size and SHA-256 digest.
- The database dump and document snapshot are packaged with a versioned manifest, then encrypted as one archive using AES-256-GCM. A per-archive key is derived from the separately provisioned 32-byte master key with HKDF-SHA-256 and a random salt. The authentication tag protects the complete archive against undetected modification.
- The manifest records the installation UUID, creation time, database dump checksum, and each archived document's relative path, byte count, and SHA-256. It is inside the encrypted archive.
- Output is written to a temporary file in the protected backup directory and atomically renamed to a `.drsb` file only after encryption completes. Failed attempts do not run retention.
- Successful creation applies count-based retention; the default is the 14 newest successful backup files.

The PostgreSQL client major version must be equal to or newer than the server's major version. The Docker development image installs the official PostgreSQL 18 client from the PostgreSQL APT repository. Windows Host deployments must provide a PostgreSQL 18-compatible `pg_dump.exe` and set `BACKUP_PG_DUMP_PATH` to its absolute path when it is not on PATH. The official PostgreSQL package instructions list the versioned client packages. (https://www.postgresql.org/download/linux/debian/)

## Encryption key provisioning

Set `BACKUP_ENCRYPTION_KEY` to the URL-safe Base64 encoding of exactly 32 cryptographically random bytes. It is independent of `DJANGO_SECRET_KEY` and must be provisioned through the Host's protected secret mechanism.

PowerShell example for generating a new value (the output is the secret; do not paste it into source control, tickets, chat, logs, or this file):

```powershell
python -c "import secrets,base64; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode('ascii'))"
```

Store the value in the deployment secret store or protected service environment. Restrict access to the backup worker identity and designated administrators. Retain a protected offline copy in a separate location. A copied `.drsb` archive cannot be decrypted without the matching key. Do not rotate or replace the key until the previous key has been retained under the backup-retention policy and a migration/re-encryption plan exists. Do not put the key inside the backup destination.

The key in `.env.docker` is for local development only. It is git-ignored and must never be reused in production. The development setup script creates a separate key for backups and will add one to an existing local `.env.docker` without changing the existing Django or database settings.

## Commands

Run these only on the Host or in its protected management container:

```powershell
python manage.py create_backup
python manage.py verify_backup "D:\\ProtectedBackups\\dr-saadat-20261208T020000Z-xxxxxxxxxx.drsb"
```

`create_backup` creates an archive, prints its file name, byte count and SHA-256, and logs a safe success/failure event. `verify_backup` authenticates and decrypts the archive into a private temporary directory, validates the manifest and checks every database/document checksum, then removes the temporary plaintext. It does not restore the database or extract patient files to the filesystem.

For the Docker development environment, the optional Compose profile starts one scheduler worker that shares the database, private-document volume and backup volume:

```powershell
docker compose --profile scheduled-backups up -d backup-scheduler
docker compose logs --tail 100 backup-scheduler
```

The scheduler creates a backup immediately after it starts, then waits for `BACKUP_SCHEDULE_INTERVAL_SECONDS` (default 86,400 seconds) after a successful attempt. After a failed attempt it retries within five minutes rather than waiting a full daily interval. It logs a stable reason code without logging the encryption key, database password, SQL output or patient data. Run exactly one scheduler process per installation; multiple workers would create duplicate scheduled archives.

For a one-off scheduled invocation by a service manager or Task Scheduler:

```powershell
python manage.py backup_scheduler --once
```

The Host supervisor must restart the long-running worker after a crash or Host restart. In production, run it under a dedicated least-privilege service identity and configure the service environment independently of an interactive administrator login.

## Storage, access and monitoring

- `BACKUP_STORAGE_ROOT` must be an absolute path outside the application directory and separate from `DOCUMENT_STORAGE_ROOT`. The default is a sibling `dr-saadat-data/backups` directory. Docker development mounts a dedicated named volume at `/var/lib/dr-saadat/backups`.
- Protect the backup directory with Windows ACLs (or restrictive POSIX permissions) so only the backup service and authorized operators can read archives. A filesystem permission bit change is not a substitute for Windows ACL review.
- Keep the backup destination on separate storage from the live PostgreSQL and document stores. Named Docker volumes are for local development, not a disaster-recovery destination.
- The scheduler's success/failure events include only a backup filename, size, document count, installation UUID and a safe reason code. They do not include credentials, key material, patient names or file contents.
- Check worker health and the newest successful archive regularly. A running scheduler process alone is not proof that backups are succeeding.

## Recovery boundary

This task creates and verifies archives only. It intentionally does not implement a restore command, database replacement, document overwrite, or destructive recovery workflow. Those operations belong to DR-09-04 and require an isolated target, a verified backup, a reviewed restore plan, and reconciliation of record counts and document hashes before the clinic is returned to service. A successful checksum verification is not a successful restore test.

## Local validation

Use synthetic data only. Run the new backup tests and the backend suite against the isolated PostgreSQL test database. The test fake for `pg_dump` exercises packaging, encryption, key handling, integrity validation and retention; a separate staging/local acceptance must also use the real installed `pg_dump` 18 binary and a PostgreSQL 18 database, verify a produced archive, and then complete the restore/reconciliation acceptance owned by DR-09-04.


## Windows licensed Host maintenance

The Windows installer provisions an independent backup encryption key in the
machine-protected configuration. Repair preserves that key; pre-existing
backup files without their original key block new-key provisioning. Do not
delete old backup files or regenerate a key to bypass this check.

The packaged Invoke-ClinicBackup.ps1 is an elevated Host-only maintenance
tool. Creation requires the clinic API service stopped and PostgreSQL
running, with no other database or document writers. The operator must arrange
approved downtime and restart the API after successful maintenance. The tool
uses the installed PostgreSQL 18.7 dump client and the protected configuration,
not an arbitrary database supplied by a client. Creation requires a valid
license or a verified normally expired local entitlement; the latter does not
grant business-data mutation permission. Verification alone does not grant
activation.

Manual maintenance creates and authenticates a new encrypted archive without
pruning previous archives. This is not a restore test, a portable-key escrow
workflow, a scheduled Windows service or an in-app backup screen. Those remain
separate release requirements. Backups and protected configuration must have
an independently secured recovery copy before a Host is replaced. Restoring
an older database may trigger external-license-anchor mismatch and requires
approved reconciliation rather than deleting the anchor.


## Isolated restore rehearsal (DR-09-04 partial)

The Windows maintenance tool accepts -RehearseFile, -RehearsalPort,
-RehearsalRole and -ConfirmIsolatedCluster. Use a disposable separate local
PostgreSQL 18 instance, bound to loopback on a port different from the live
Host. It must have no non-template databases other than postgres and a
dedicated login with CREATEDB but no superuser, CREATEROLE, REPLICATION or
BYPASSRLS privilege. The isolated role password is prompted interactively,
not passed in the command line or recorded in logs. Prefer synthetic data.
For real data protect the isolated cluster and temporary storage with
restricted ACLs and disk encryption, and securely retire that storage afterward.

The rehearsal authenticates the archive before restoration, validates all
manifest hashes, extracts database.dump and the manifest-listed documents into a new protected temporary directory, rejects ambiguous Windows paths and rehashes each extracted file,
creates a random new database and restores it using pg_restore without
--clean or --create. It compares the installation UUID and restored document
catalogue to the authenticated manifest, and reports patient, user and
document counts (patient/user counts are observations, not comparisons to a
recorded source baseline). It drops only the database created by the current
invocation; cleanup failure is reported. No clinic configuration is changed.
No patient document is restored into the live filesystem.

This does not implement a production cutover, production document materialization,
license reconciliation or a full recovery drill. Portable key recovery is described below.
The restore path and cleanup require real PostgreSQL and Windows acceptance.


## Portable backup-key recovery capsule

Before a failure occurs, an authorized Windows administrator must export the
backup key using the installed maintenance tool:

```powershell
.\Invoke-ClinicBackup.ps1 -ExportRecoveryKey 'E:\Recovery\clinic-backup.drkey'
```

Choose a separate, protected destination outside the Host data directory.
The passphrase is entered twice in the interactive terminal, never as a
command-line argument. Use a unique high-entropy passphrase of at least 8
characters (prefer 16 or more randomly generated characters because this
portable encrypted file is susceptible to offline password guessing); keep it separately
from the encrypted capsule and backups. Maintain a second protected offline
copy. Losing both the key and its recovery copy makes the archive unrecoverable.

The v1 fixed-size DRKEY capsule uses AES-256-GCM and PBKDF2-HMAC-SHA256 with
600,000 iterations, a fresh random salt and nonce, and an authenticated
installation UUID. It contains only the 32-byte backup-encryption key. It
does not contain patient records, database credentials, license-state keys,
activation tokens, or the vendor signing key. File creation refuses overwrite.
The installation UUID in the header is authenticated but not confidential.

On a newly provisioned maintenance Host, verify the old encrypted archive
without changing the new Host's backup key or license:

```powershell
.\Invoke-ClinicBackup.ps1 -VerifyFile 'E:\Backups\clinic.drsb' -RecoveryKey 'F:\Recovery\clinic-backup.drkey'
```

An isolated restore rehearsal may also accept -RecoveryKey alongside the
existing -RehearseFile, -RehearsalPort, -RehearsalRole and
-ConfirmIsolatedCluster arguments. The source installation UUID must match
the authenticated archive. The recovered key is used only in the maintenance
process, not written to the destination configuration, not printed, and not
installed as the destination's permanent key. A capsule is not a license
transfer authorization. Never send the passphrase or decrypted key to
support, chat, logs, source control or an automated licensing bot.

Acceptance pending: generate a capsule on a synthetic test Host; verify
and rehearse its archive from a separately provisioned Host with a different
backup key; verify rejection of wrong password, tampered capsule, wrong
installation and pre-existing output. Confirm the destination's protected
configuration and production database remain unchanged. Production restore
and vendor-approved license transfer are not implemented by these commands.


## Vendor-approved transfer preflight

The source backup and recovery capsule can be checked on a fresh, unactivated
destination Host before any production cutover. The vendor-only
`scripts.vendor.restore_transfer_issuer` signs an approval bound to the exact
SHA-256 of the encrypted archive, original source installation and license,
and the fresh destination installation and license. Its maximum validity
is 24 hours (technical policy; distinct from the 365-day entitlement).

Before issuance the vendor must review its authoritative issuance history,
outstanding source authorizations and actual retirement evidence or expiry.
The CLI requires explicit retirement-review confirmation, not evidence that
an offline source received a revocation. A current signed revocation snapshot
must include the archived source license and exclude the destination license.
The current issuer supports artifacts signed by the same configured vendor
key; key rotation needs a separately reviewed key-history workflow.

Import the signed revocation snapshot on the destination using the approved
maintenance tool. Run the existing isolated rehearsal with -RecoveryKey,
-TransferAuthorization and -DestinationLicense, in addition to the required
isolated-cluster arguments. The preflight checks the fresh destination's
protected state/anchor, verifies the same encrypted archive bytes it hashes,
restores into the isolated temporary database, independently verifies the
archived source license signature, and checks both bindings, expiry and
revocation. A successful preflight prints RESTORE_TRANSFER_PREFLIGHT_OK and
the transfer identifier. The rehearsal database and staged documents are
discarded, not attached to the live application.

No production activation, installation-identity update, consumption of the
transfer, destructive cutover or automatic retirement is performed. A valid
approval cannot alone prevent an offline source from operating. Older
backups whose archived license differs from the signed source approval
are intentionally rejected by this preflight; they need separately
authorized recovery. The next acceptance must demonstrate these checks
with a real isolated PostgreSQL cluster before any cutover is enabled.


## Durable vendor transfer approval registry

Use one authoritative, ACL-protected SQLite ledger outside the repository and
installer distribution. Initialize it explicitly once on the vendor system:

```powershell
python -m scripts.vendor.transfer_ledger --initialize --ledger 'E:\Vendor\transfer-approvals.sqlite3'
```

The restore transfer issuer requires --ledger and --review-reference in
addition to the explicit retirement-review confirmation. Use an opaque
support-case identifier, not patient information. Approval issuance reserves
the source installation, source license, destination installation, destination
license and exact backup digest in an atomic transaction before exporting the
signed approval. Concurrent conflicts are refused. A retry of the same
scope retrieves the previous still-valid signed artifact, including when
output creation previously failed. An expired approval can be reissued for
the same scope only after a new review reference. Expiry does not release
the existing scope or allow a different backup or destination. Changing scope
requires a separately designed vendor adjudication workflow; do not edit
the SQLite file manually or initialize a replacement ledger.

The registry stores signed artifacts and review metadata, not private keys
or clinic data. Keep protected and consistent offline ledger backups; a
missing ledger blocks issuance, and restoring an old copy can lose records.
The supported issuer enforces these checks, but this registry is not a
complete entitlement ledger: the license issuer now shares the issuance/renewal history, but evidence-based early retirement and recovery of a lost or rolled-back ledger remain unresolved. No Host-side transfer consumption or production cutover is
implemented here. Tests for concurrent issuance, retry and expiry are
pending execution.


## Shared purchase and renewal ledger (schema v3)

The supported vendor license issuer now requires the same initialized ledger,
a unique permanent purchase reference (--customer-reference), an issuance
request UUID (--request-id), and --mode purchase, renew or transfer. Retain the
same purchase reference for free annual revalidation. A request UUID may be
retried only for identical claims on the current Host, and a valid previously
registered artifact is reused. A different purchase cannot reuse a registered
Host. A retired Host cannot receive renewals. Restore approvals require both
license identifiers to exist in the same recorded entitlement, with the
destination registered as a transfer from the source.

Owner-approved immediate disaster recovery: the vendor may authorize a new
Host before all prior offline authorizations expire. Supply the reviewed
support-case reference and --early-retirement-revocations pointing to a
current signed snapshot revoking every still-valid license for the source.
The same transaction records the signed evidence, retires the source in the
vendor ledger and registers the destination. No further source renewals are
allowed. A disconnected source may still operate until its existing offline
authorization ends or it receives the revocation; the vendor accepts this
residual risk when approving emergency transfer. This does not prove physical
retirement. No production cutover is enabled by these changes.

Schema v1/v2 ledgers are refused, not silently replaced or reset. No production
ledger or private key has been generated as part of this source change.
If a real v1 ledger already exists, preserve it and reconcile its recorded
history before a reviewed migration; never initialize a new empty ledger
to evade existing records.

Acceptance: synthetic signed purchase, idempotent retry, renewal,
conflicting entitlement/Host, blocked transfer while any offline window is
valid, post-expiry transfer and denial of renewal on the retired Host.
These tests have been authored but not executed.
