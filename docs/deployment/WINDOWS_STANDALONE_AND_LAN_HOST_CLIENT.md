# DR-09-01 — Windows deployment topology: Standalone and LAN Host/Client

**Status:** Approved deployment architecture contract (product owner approval: 2026-12-06)
**Task:** DR-09-01 (DRTASK-75)
**Depends on:** DR-01-05 (merged PR #84; crosswalk is the requirements/architecture baseline)
**Scope:** Deployment topology, trust boundaries, network exposure, data ownership, and operational responsibilities. This document does not implement the installer, Windows services, TLS provisioning, or production firewall automation.

## 1. Product decision

The deliverable is one installable Windows desktop application with two supported deployment profiles:

- **Standalone:** one Windows computer runs the desktop client, Django API, and PostgreSQL. All clinic data remains on that computer. Internet access is not required for normal local operation.
- **LAN Host/Client:** one designated Windows computer runs the authoritative Django API and PostgreSQL. The same desktop client is installed on the Host and on each additional clinic computer. Clients communicate with the Host API over the clinic's private LAN using HTTPS.

Both profiles use the same React/Electron client, Django API contract, domain services, and PostgreSQL schema. A clinic chooses its profile during initial setup. Changing profile later is a controlled deployment/migration operation, not a client-side database switch.

A dedicated server may be supported by the same topology later, but it is not required for the initial customer acceptance and must not delay Standalone and LAN Host/Client.

## 2. Logical architecture

### 2.1 Standalone profile

```text
Windows computer (one clinic)
┌──────────────────────────────────────────────────────────┐
│ Electron desktop application (React renderer)            │
│          │ authenticated local API                       │
│          ▼                                               │
│ Django/DRF service (loopback only)                        │
│          │                                               │
│          ▼                                               │
│ PostgreSQL service (loopback / private service network)  │
│                                                          │
│ Private document storage + local backup target          │
└──────────────────────────────────────────────────────────┘
No inbound LAN listener is enabled in Standalone mode.
```

- The desktop client calls the local API; it does not open PostgreSQL or application data files.
- API and database listeners are restricted to loopback or an equivalent private service boundary.
- The database is the sole source of truth. No second SQLite database or writable client cache is introduced.
- The application remains usable without internet after successful installation and local activation, subject to the licensing policy approved for the product.

### 2.2 LAN Host/Client profile

```text
Clinic private LAN / Wi-Fi
       │
       ├── Host Windows computer
       │    ├── Electron desktop client (local operator)
       │    ├── TLS reverse proxy :443
       │    │       │ private upstream
       │    │       ▼
       │    ├── Django/DRF service (loopback only)
       │    │       │
       │    │       ▼
       │    ├── PostgreSQL (Host-local/private only)
       │    └── Private document storage + backups
       │
       ├── Client computer 1: Electron app ── HTTPS :443 ──┐
       ├── Client computer 2: Electron app ── HTTPS :443 ──┤
       └── Client computer N: Electron app ── HTTPS :443 ──┘
```

- The Host is the only authoritative writer for the clinic.
- Every desktop client, including the client running on the Host itself, uses the same versioned API and server-side authorization rules.
- Remote clients never connect directly to PostgreSQL, the Django upstream listener, or the Host's document directory.
- The Host must have a stable LAN address (DHCP reservation or managed static address) and a documented clinic-local DNS name or configured Host address.
- No router port-forwarding or public internet exposure is part of this LAN profile.

## 3. Network and port contract

| Component | Standalone | LAN Host/Client | Exposure rule |
|---|---|---|---|
| Electron UI | Local process | Local process on each computer | No listening network port |
| Django API upstream | Loopback only | Loopback only behind TLS proxy | Never exposed directly to LAN |
| TLS reverse proxy | Not required for loopback-only calls | Host TCP 443 | Allow only on Windows Private network profile and clinic LAN |
| PostgreSQL | Loopback/private service network | Host-local/private service network | Never open to client devices or guest Wi-Fi |
| Document storage | Local private directory | Host private directory | Never expose as SMB share or direct client filesystem access |
| Administration | Local Windows administration | Host administration restricted to authorized administrator | Not a clinic-client API |

The exact internal service ports and Windows service identities are implementation details for DR-09-02. They must be recorded in the installer/runbook before release. Development ports in `compose.yaml` (8000 and 5433) are not production port requirements and must not be copied into a production firewall rule.

## 4. TLS, identity, and authorization boundary

### LAN profile

- All client-to-Host traffic carrying credentials, patient data, documents, or mutations uses HTTPS with certificate and hostname validation.
- The TLS endpoint is the Host reverse proxy. The proxy forwards only to the loopback-bound Django service.
- The certificate lifecycle (issuance, trust bootstrap on each client, renewal, expiry warning, and recovery after certificate replacement) must be implemented and documented in the installer/runbook. A production client must not silently disable certificate validation or accept arbitrary certificates.
- Authentication is server-side. Every request is checked for an active user session, clinic membership, operation permission, resource scope, and applicable field-level restrictions.
- Host-local and remote clients receive no privileged authorization shortcut.
- Client enrollment/revocation and device trust must be enforced by the target identity/licensing implementation before LAN production is accepted. A device identifier alone is not proof of identity.
- Session cookies/tokens must be protected in transit and stored using OS-protected mechanisms; credentials and database secrets must never be embedded in the renderer bundle or client configuration.

### Standalone profile

- The API listener is loopback-only. Local OS account access and the application's authentication/authorization still apply.
- No network listener is opened for other computers in Standalone mode.
- Enabling LAN mode is an explicit Host setup action that also provisions TLS, firewall policy, Host identity, and client enrollment. It is not achieved by changing the API bind address alone.

## 5. Data and file ownership

- PostgreSQL on the Host is the single source of truth for clinic records, schedules, clinical facts, financial ledgers, permissions, audit records, and application configuration.
- The Host's private document directory owns uploaded documents and generated protected files. Clients request files through authorized API endpoints; storage paths and filesystem credentials are never returned to clients.
- Database and document operations that form one business action must have a defined consistency/recovery strategy. Backups cover both the database and associated document storage.
- No client-side writable SQLite database, peer-to-peer sync, dual-write, or automatic offline mutation queue is allowed.
- A disconnected client must show that the Host is unavailable. A mutation is not reported as successful until the Host confirms its database commit. Retryable mutations must use server-enforced idempotency.
- Backups are created and managed on the Host (or an explicitly configured protected backup target). A backup is not considered valid until an isolated restore and data/file reconciliation have been demonstrated.

## 6. Failure behavior

| Failure | Required behavior |
|---|---|
| Internet unavailable, LAN available | Standalone and LAN Host/Client continue local operation; internet-dependent licensing/update features follow their separately approved policy |
| Host computer is off or asleep | Clients show Host unavailable; no local writable fallback or false success |
| LAN/Wi-Fi interruption | In-flight mutation reports an uncertain/failed result safely; client refreshes authoritative state after reconnection |
| PostgreSQL unavailable | API readiness fails; writes are rejected; no alternate local database is opened |
| TLS certificate invalid/expired | Client refuses the connection and presents a useful recovery message; no insecure bypass |
| Client computer lost | Administrator can revoke its session/device enrollment without changing authoritative clinic data |
| Host disk failure | Restore the database and documents from a verified backup; no claim of recovery until reconciliation succeeds |

## 7. Windows Host security baseline

- Host must run a supported Windows edition with current security updates and disk protection enabled.
- Host Windows account/service identities use least privilege. The API and database services do not run as an interactive administrator.
- Windows Firewall rules are profile- and interface-scoped. In LAN mode, inbound TCP 443 is limited to the clinic's trusted private network; PostgreSQL and Django upstream ports remain inaccessible from client devices.
- Guest Wi-Fi and untrusted networks must be isolated from the clinic LAN. Router port forwarding to the Host is disabled.
- Host sleep/hibernate settings must not suspend services during clinic hours; controlled shutdown and restart behavior is documented.
- Secrets, signing keys, database credentials, backups, and patient documents are stored outside the repository and protected by OS ACLs and encryption at rest where supported.
- Security/audit events record actor, device, operation, resource, and outcome without logging passwords, tokens, private keys, or unnecessary patient data.

## 8. Profile selection and setup flow

1. Install the same signed/validated desktop package on the computer.
2. On first run, choose **Set up this computer as the clinic's Standalone computer** or **Connect to an existing clinic Host**.
3. Standalone setup provisions the local Host services and database, initializes the clinic through the approved first-run workflow, and launches the local desktop client.
4. Host setup provisions the local services, database, TLS endpoint, firewall policy, and clinic Host identity; the local desktop client then connects through the local API endpoint.
5. Client setup requires the Host address, validates its TLS identity, authenticates an authorized user, and completes an administrator-approved device enrollment.
6. Changing an existing clinic between profiles requires a verified backup, a controlled export/import or Host migration procedure, and explicit administrator confirmation. It must never create two active writable Hosts for one clinic.

## 9. Release gates and ownership

This architecture decision does not mean the profiles are implemented. The following evidence is required before customer acceptance:

- **DR-09-02:** Windows installer provisions, upgrades, repairs, and uninstalls the correct Host/Client role without deleting clinic data unexpectedly.
- **DR-09-03 / DR-09-04:** backup, restore, and recovery include PostgreSQL and documents; isolated restore and reconciliation pass.
- **DR-09-05 / identity work:** device enrollment, revocation, session security, permissions, and certificate trust are implemented and tested.
- **DR-09-06:** Host health, monitoring, and operational checks are available.
- **DR-09-07:** runbook covers install, Host addressing, TLS renewal, firewall, backup, restore, upgrade, rollback, and incident response.
- **Windows acceptance:** clean Windows 11 installation; Standalone patient/appointment workflow; Host with at least two remote Clients; concurrent writes; Host restart; LAN loss/recovery; client revocation; backup/restore.
- **Data parity:** the approved feature-parity inventory is implemented or has explicit owner-approved exclusions. The existence of a UI page or a passing unit test is not evidence of an operational API workflow.

### Known implementation gap at this baseline

At the audited repository baseline, the frontend defaults to `VITE_DATA_MODE=mock`; the README describes only Patients and Appointments as API-driven, while other clinical, finance, insurance, workforce, inventory, reporting, document, and settings areas are not yet established as operational API workflows. The repository also has no completed Windows Electron installer/Host service lifecycle evidenced by this task. These are release blockers, not features to conceal with mock data.

## 10. Explicit non-goals

- Public-cloud hosting, remote internet access, or multi-branch synchronization.
- Writable offline clients or conflict-resolution synchronization.
- Multiple active Hosts or database replication for active-active writes.
- Direct PostgreSQL, SMB document-share, or filesystem access from clients.
- Replacing the approved Django/DRF/PostgreSQL backend with the source repository's Node/Electron/SQLite POC.
- Implementing new clinic business features not present in the approved customer requirements.

## 11. Acceptance checklist for DR-09-01

- [x] Standalone and LAN Host/Client profiles are explicitly defined.
- [x] One authoritative Host and one PostgreSQL source of truth are specified.
- [x] Client, API, database, TLS, and document-storage trust boundaries are specified.
- [x] LAN exposure, firewall intent, and forbidden direct database access are specified.
- [x] Network/Host/database/certificate failure behavior is specified.
- [x] Installer, device trust, backup/restore, Windows acceptance, and API parity dependencies are explicit.
- [x] Product owner reviewed and accepted this deployment contract on 2026-12-06.
- [ ] Documentation local checks pass on the candidate commit.
- [ ] PR review and owner acceptance completed.
- [ ] CI only after explicit owner approval; merge only after separate explicit approval.
