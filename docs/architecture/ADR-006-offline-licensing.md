# ADR-006 — Offline licensing, device binding, and support authorization

- Status: Proposed implementation on `feature/REL-01-07-offline-licensing`
- Scope: the Django host/API process for one clinic database
- Related roadmap: REL-01 through REL-07

## Context

The product is deployed as a local clinic host or a dedicated host serving LAN clients. The browser is not a trusted device-identity source. Licensing therefore binds the server installation to the machine running Django, not to an individual browser, user, IP address, or MAC address.

The reference Electron implementation has useful primitives for a Windows fingerprint and Ed25519 verification, but its license is perpetual and does not provide a complete renewal, suspension, revocation, transfer, or support-response lifecycle. It is a reference, not a drop-in implementation.

## Decisions

1. **Installation boundary:** a license is bound to the existing singleton `clinic.Installation` and the host fingerprint. The database remains single-clinic-per-installation.
2. **Fingerprint v1:** SHA-256 over a domain-separated, normalized pair of stable host identifiers:
   - Windows: registry `MachineGuid` and SMBIOS `Win32_ComputerSystemProduct.UUID`.
   - Linux: `/etc/machine-id` (or its documented dbus fallback) and DMI `product_uuid`.
   - macOS: `IOPlatformUUID` and `IOPlatformSerialNumber` read from `IOPlatformExpertDevice` using the system `ioreg` utility.
   - MAC/IP address, hostname, CPU/RAM, disk size, and user account are deliberately excluded as unstable or privacy-sensitive inputs.
   - Raw identifiers are never persisted or returned. Only the 64-character digest is stored. Unsupported or incomplete host identity fails closed when licensing enforcement is enabled.
   - macOS requires both identifiers to be present; missing, placeholder, or inaccessible values fail closed. The serial number and UUID are used only in-memory to derive the digest and are never persisted or returned.
   - This is a practical device-binding signal, not hardware attestation; a machine administrator may be able to spoof operating-system or SMBIOS identifiers.
3. **License signature:** Ed25519 over canonical UTF-8 JSON, sorted keys, compact separators, and the domain string `DR-SAADAT-OFFLINE-LICENSE-V1`. The envelope carries a key ID and URL-safe Base64 signature. The signed payload is versioned and includes product, license UUID, installation UUID, device fingerprint, revision, issue/not-before/optional expiry timestamps, customer label, feature slugs, and optional transfer references.
4. **Key separation:** license signing and support authorization use independent Ed25519 key pairs and independent key-ID maps. The host receives public keys only. Private keys and signing operations stay in the vendor-controlled offline issuer/support environment and are never placed in this repository, the customer installation, or CI. Backup/data-encryption keys are a separate future concern and must not reuse either signing key.
5. **Activation and renewal:** a host exports a request containing the installation UUID and hashed fingerprint. A vendor-signed license is installed locally. A higher revision of the same license ID renews or replaces its signed terms. `expires_at=null` represents a perpetual license; a non-null UTC expiry is enforced by the host. Commercial term length and grace-period policy remain vendor decisions and are not hard-coded here.
6. **Suspension and revocation:** the vendor signs a control document with a strictly increasing control revision. Supported actions are suspend, resume (only from suspended), and revoke (terminal for that license ID). The signed control may omit an application deadline so a revocation package can still be imported after a long offline period; revision checks prevent replay. Control documents are imported on the host and audited. An offline host cannot learn about a new revocation until the signed control document reaches it; immediate remote revocation is impossible without connectivity.
7. **Device transfer:** the target host creates a short-lived challenge bound to its installation, target fingerprint, source fingerprint, license ID, and nonce. A one-time support response is signed with the separate support key. A new license revision must then be signed with the license key and reference the consumed challenge. The old host must separately receive its signed revoke control. If it remains disconnected, it may continue to run its old license; the system does not claim remote prevention of concurrent offline use.
8. **Support response:** challenge lifetime is configurable from 60 to 3600 seconds (default 1800). A response is bound to the exact challenge, nonce, installation, source/target fingerprints, license, action, and expiry. It is consumed transactionally once and cannot be replayed.
9. **Clock rollback:** the host stores a last-seen UTC timestamp and rejects a clock moving backwards beyond the five-minute tolerance. The timestamp is advanced at most hourly to avoid a write on every request.
10. **Enforcement rollout:** `LICENSE_ENFORCEMENT_ENABLED` defaults to `not DEBUG`: it is disabled in debug development and enabled by default when `DEBUG=false`. CI explicitly disables it for the test job. Production must provide non-empty, distinct `LICENSE_PUBLIC_KEYS` and `SUPPORT_PUBLIC_KEYS`; otherwise startup fails closed. The sample environment file's explicit false value is for local/test use only. When enabled, every API route except liveness and the license recovery/activation routes is blocked unless the license is active. Missing/invalid keys, database failure, invalid signatures, unsupported host identity, expiry, suspension, and revocation fail closed.
11. **Audit:** successful activation, renewal, transfer, control changes, and support challenge/response operations create append-only audit events. Signed tokens and raw device identifiers are never copied into audit descriptions or snapshots.

## API contract

- `GET /api/v1/license/status/`
- `POST /api/v1/license/activation-request/`
- `POST /api/v1/license/activate/`
- `POST /api/v1/license/controls/apply/`
- `POST /api/v1/license/support/challenges/`
- `POST /api/v1/license/support/responses/`

These routes use signature verification rather than browser session authentication so first activation and recovery remain possible before a clinic user can log in. They must be exposed only on the trusted local host/LAN boundary. The public activation and support operations also use scoped request throttles.

## Vendor signing workflow

The vendor-only `tools/vendor_license_signer.py` utility signs a JSON payload using a PEM Ed25519 private key supplied by an external path. It rejects private-key paths inside the repository, requires owner-only file permissions on POSIX, and prompts for a passphrase when the PEM is encrypted. The tool is not included in the Django package. Use separate private-key files for license/control signing and support signing; export only the corresponding raw 32-byte public keys as Base64 into the host's public-key maps.

Example invocation (the payload and key paths must be outside the repository):

```powershell
python tools/vendor_license_signer.py --kind license --key-id vendor-2026 --private-key "E:\\VendorKeys\\license-ed25519.pem" --payload "E:\\LicenseRequests\\clinic-license.json"
```

The same tool accepts `--kind control` with the license key or `--kind support` with the separate support key. It writes only the signed envelope to standard output; redirect the result to an external file before delivery.

## Operational limitations and follow-up

- An offline signed revocation is effective only after import on that host. A disconnected device cannot be remotely disabled.
- A transferred license does not cryptographically erase or disable the old machine. The old machine needs its own signed revoke control.
- The current implementation does not generate vendor private keys or store them. Key generation, encrypted offline custody, backup, rotation ceremony, and operator authorization belong in a separate vendor-only issuer/support runbook.
- The release pipeline must package the public trust anchors and set `LICENSE_ENFORCEMENT_ENABLED=true` before production use. This branch does not claim that production deployment has been configured.
- Backup encryption, restore, scheduling, and clean-install acceptance remain in BAK-01 through BAK-06 and are not part of this ADR.
