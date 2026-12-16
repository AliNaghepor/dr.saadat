# DR-09-02 — Fully offline Windows 11 installer contract

**Task:** DRTASK-76
**Status:** Implementation contract for the installer workstream
**Target:** Windows 11 x64 only (initial release)
**Install-time network policy:** No internet access or downloads are required or permitted.

## Product decision

The first installer target is Windows 11 x64 only. The installation media must be self-contained: it carries the Electron application, the production Django application and its complete Python dependency wheelhouse, the pinned Python 3.14.10 x64 installer, the pinned PostgreSQL 18.7 x64 binary archive, the Microsoft Visual C++ 14.52.37029 x64 redistributable, and the WinSW 2.14.2 service wrapper required by the Host role.

The installer must never invoke winget, Chocolatey, Windows Update, pip against an index, npm, or an external download URL. A machine with no network adapter or with all outbound traffic blocked must be installable from the supplied media.

Build-time artifact acquisition is a separate, controlled release-engineering operation. It may use approved upstream sources on a connected build machine. The resulting release media, not the end-user machine, contains every prerequisite. Build-time downloads must be version-pinned, source-attributed, and SHA-256 verified before packaging. The installer itself only consumes local files.

`scripts/Download-OfflinePrerequisites.ps1` acquires the Python 3.14.10 installer, PostgreSQL 18.7 binary archive, WinSW 2.14.2 service wrapper, Microsoft Visual C++ 14.52.37029 x64 redistributable, and the pinned Python runtime wheelhouse on a connected build machine. It checks Python's published SHA-256 and Authenticode signer, WinSW's published release SHA-256, the Microsoft redistributable's Authenticode signer and exact file version, and the PostgreSQL archive's EDB `.sha256` sidecar. `scripts/New-OfflinePrerequisiteManifest.ps1` then records SHA-256 values for the complete local payload; `scripts/Test-OfflinePrerequisiteBundle.ps1` detects changes made after manifest generation. **The generated manifest is an integrity check, not proof of publisher authenticity.** Before a distributable release is approved, each third-party installer and service-wrapper binary must also be checked against a trusted checksum/signature published by its upstream maintainer; those upstream trust anchors must be recorded in the release pipeline. A locally generated manifest must never be treated as a substitute for upstream signature/checksum verification.

## Runtime topology

The same package supports the two approved deployment profiles from DR-09-01:

- **Standalone / Host:** install PostgreSQL, the Django API service, and the Electron client on this Windows 11 computer.
- **Client:** install the Electron client only and connect to an already provisioned clinic Host through the approved authenticated API endpoint.

The first-run profile selection must not silently turn a Client into a second writable Host. Host and Client must use the same release version and API compatibility contract.

## Required bundled assets

The release bundle is expected to contain:

| Asset | Pinned baseline | Purpose |
|---|---|---|
| Windows Python installer | CPython 3.14.10 x64 | Private application runtime; not a system-wide PATH dependency |
| PostgreSQL binary archive | PostgreSQL 18.7 x64 (`postgresql-18.7-1-windows-x64-binaries.zip`) | Host-only database service |
| Python wheelhouse | Exact project runtime dependency set for CPython 3.14 / win_amd64 | Offline backend installation; pip must use --no-index |
| Backend application | Exact source revision packaged as a wheel | Django/DRF/Waitress application |
| Electron application | Exact source revision, production API mode | Desktop UI and API client |
| Windows service wrapper | WinSW 2.14.2 x64 release, SHA-256 verified | Start, stop, and recover the Django service |
| Installer scripts/configuration | Versioned with this repository | Provision, upgrade, repair, and uninstall |

No SQLite database, SQLite storage bridge, or local mock-data fallback from the reference repository is part of this package.

## Installation invariants

1. **No network dependency:** every prerequisite and runtime dependency is local to the media.
2. **Private runtimes:** Python and PostgreSQL are installed under application-owned locations; do not modify global PATH or replace an existing system PostgreSQL installation.
3. **PostgreSQL is authoritative:** clinic records are stored only in the Host PostgreSQL instance. Client computers never receive database credentials.
4. **API-only client:** Electron communicates with Django over the approved API. It never connects to PostgreSQL or opens Host files.
5. **Fail closed:** production Electron configuration is API mode. If the API is unavailable, show an actionable unavailable state; never fall back to mock data.
6. **Persistent data separation:** application binaries/configuration and clinic data live in separate directories. Upgrade and repair preserve database and documents.
7. **Safe uninstall:** uninstall removes application binaries and service registrations only after explicit confirmation; clinic data is retained by default. A separate destructive data-removal action requires explicit administrator confirmation.
8. **Service lifecycle:** Host service starts after PostgreSQL readiness, uses a least-privilege service identity, has bounded restart behavior, and shuts down gracefully.
9. **No premature migrations:** installation runs preflight and reviewed migrations once in the Host setup/upgrade path, not in every web-service process.
10. **Honest signing status:** a build without a valid code-signing certificate is an unsigned validation artifact. It must not be described as signed.

## Host loopback security profile

The Host Electron shell uses a dynamically allocated HTTP origin bound only to
`127.0.0.1`, while its local API upstream is `http://127.0.0.1:8000`. Because
the browser must send session and CSRF cookies over this loopback HTTP channel,
the Host service may opt into `DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES=true`.
This exception is fail-closed and is valid only when all of the following hold:

- `DJANGO_DEBUG=false`
- `DJANGO_ALLOWED_HOSTS` contains only `127.0.0.1` and/or `localhost`
- `DATABASE_URL` points to a PostgreSQL host on `127.0.0.1` or `localhost`
- `DJANGO_SECURE_SSL_REDIRECT=false`
- `DJANGO_SECURE_HSTS_SECONDS=0`

In this profile, session and CSRF cookies remain HttpOnly and SameSite=Lax;
only their Secure attribute is disabled for the loopback-only desktop channel.
The setting is disabled by default. It must never be enabled for a LAN Client
or for a Host whose API/database is reachable through a non-loopback interface.
LAN Client traffic continues to require HTTPS and Secure cookies. The installer
must refuse to create a Host service configuration if these invariants cannot
be enforced.

## Proposed directory boundaries

- Application: `%ProgramFiles%\\SaadatClinic\\`
- Private runtime: `%ProgramFiles%\\SaadatClinic\\runtime\\`
- Persistent data: `%ProgramData%\\SaadatClinic\\data\\`
- Logs: `%ProgramData%\\SaadatClinic\\logs\\`
- Backups: `%ProgramData%\\SaadatClinic\\backups\\`

The final installer implementation must apply restrictive NTFS ACLs and must not grant ordinary client users direct access to database or document files.

## Build and verification gates

- Validate all bundled assets and their SHA-256 values before invoking the installer builder.
- Build the Windows x64 installer on a Windows runner; do not use Linux cross-compilation as proof of Windows installer correctness.
- Inspect the final installer payload and verify that no package manager or external download step is required at install time.
- Run a clean Windows 11 VM installation with outbound networking disabled.
- Verify Host install, Client install, first-run setup, service start/stop/restart, API readiness, PostgreSQL persistence after reboot, upgrade, repair, and uninstall-with-data-retention.
- Verify that a Client cannot connect directly to PostgreSQL or Host filesystem paths.
- Verify that production mode does not silently render mock data when the Host is unavailable.
- Repeat installation and operational smoke tests after every installer-affecting change.

## Explicit non-goals for this task

- Windows 10, Windows Server, Linux, and macOS installers.
- Download-on-install or internet-based prerequisite bootstrapping.
- LAN TLS/device enrollment implementation beyond the integration points required by the approved topology; those remain governed by their own release tasks.
- Backup/restore product completion (DR-09-03/04).
- Migration of the reference repository's SQLite, local authentication, license, or storage implementation.
- Claiming full production readiness while frontend API parity, device trust, TLS lifecycle, backup/restore, and remaining release gates are incomplete.

## Current implementation caveat

The repository baseline pins Python 3.14.10, PostgreSQL 18.7, WinSW 2.14.2, Waitress 3.0.2, and Microsoft Visual C++ 14.52.37029 x64. The prerequisite acquisition and manifest-validation scripts include the signed Microsoft redistributable, which the installer installs only when the target machine lacks the required version. The API-only Electron shell uses a loopback static server with an HTTPS-only Client API proxy. The Windows runtime foundation now includes:

- A Host/Client NSIS setup page with clinic identity and Client HTTPS-origin inputs.
- A Host provisioning script that validates the offline manifest, installs the signed Visual C++ runtime when needed, installs the private Python runtime, extracts PostgreSQL, configures PostgreSQL to listen only on 127.0.0.1, creates separate database credentials, applies restrictive NTFS ACLs, protects the API environment with machine-scoped DPAPI, runs migrations and initial clinic provisioning, registers WinSW services under LocalService, and waits for API readiness.
- A Client configuration path that accepts only an HTTPS origin and writes a non-secret configuration readable by desktop users.
- An uninstall script that gracefully stops PostgreSQL, unregisters both services, invokes the matching Python installer to remove its Windows registration, and removes application runtimes while retaining PostgreSQL data, documents, backups, logs, and encrypted API/PostgreSQL credentials by default. Permanent data deletion requires an explicit command-line confirmation token.
- An upgrade/reinstall path that infers the prior Host/Client role from retained configuration, reuses same-machine DPAPI-protected database credentials, preserves PostgreSQL data, reapplies migrations, and avoids duplicate clinic provisioning.
- A local PowerShell validation script for syntax, HTTPS origin policy, path separation, random-secret generation, and DPAPI round-trip checks.

These scripts are implementation work, not yet validated installer behavior. The NSIS include has not yet been compiled, and the Host services/DPAPI/ACL lifecycle has not yet been exercised on a clean Windows 11 x64 VM. The desktop package lockfile is checked in. The generated offline prerequisite bundle and approved public license policy are still unavailable; the guarded Electron packaging command must continue to refuse to produce an installer until both are verified. Code signing and a clean offline Windows 11 install/upgrade/uninstall test remain release gates. The installer must not conceal remaining API-backed workflow blockers: the frontend still defaults to mock mode during development, unsupported API modules remain explicitly unavailable in production, and the document antivirus dependency is not bundled by this task.
