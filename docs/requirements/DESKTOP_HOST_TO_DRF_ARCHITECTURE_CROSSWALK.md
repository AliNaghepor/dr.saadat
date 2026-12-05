# DR-01-05 — Desktop/Host to DRF Architecture Crosswalk

**Status:** Source/target architecture audit; implementation decisions and owner approvals remain open
**Source application baseline:** `DarkNightmare325/dr` — `feature/treatment-picker-per-user-permissions-currentbase-20261125` @ `6b0d00ab303bf1d6dd79fdd41510ea0b91cb7b50` (v1.0.18, SQLite schema v26)
**Source Host POC:** `implementation/postgresql-production-20261128` @ `20ea6a9e880ca7463098caddd2f995055b8d05cb`
**Target baseline:** `AliNaghepor/dr.saadat` — `main` (Django REST Framework modular monolith, PostgreSQL)
**Related baseline:** `docs/requirements/FEATURE_PARITY_MATRIX.md`

## 1. Executive decision

The source repository contains two materially different systems and neither may be mistaken for a complete production replacement:

1. **Desktop application (v1.0.18):** Electron + React, a trusted local renderer/Main-process IPC boundary, and encrypted SQLite v26 scoped to one Windows user/device. The inspected product documentation explicitly says simultaneous multi-computer synchronization is not implemented.
2. **PostgreSQL/Host POC:** a separate, disposable technical proof-of-concept on the source implementation branch. Its analysis is closed only for a bounded POC. It is not a production-ready rewrite, a completed installer, or authorization to migrate a live clinic.
3. **Target DR SaaS/clinic backend:** Django REST Framework modular monolith with PostgreSQL as the only source of truth. This is the approved target architecture. The source Host's Node service, Electron IPC, SQLite storage and Windows-specific implementation are evidence for requirements and threat models, not code to port.

**Decision:** preserve business behavior and security invariants; reimplement them through target-owned Django application services, API contracts, PostgreSQL constraints and target deployment adapters. Do not copy the source process topology or persistence implementation into the target.

## 2. Source runtime paths and trust boundaries

| Concern | Audited Desktop v1.0.18 | Source Host POC | Target DR.saadat |
|---|---|---|---|
| UI/client | Trusted local Electron BrowserWindow + React | No production Client implementation | Client is a separate consumer of versioned DRF API |
| Process boundary | Electron Main/preload IPC; sender bound to local webContents and expected renderer | Separate Node Host skeleton | Django/DRF application boundary |
| Persistence | Encrypted local SQLite schema v26 | PostgreSQL foundation/POC | PostgreSQL authoritative database |
| Credentials | Local Windows/Electron safeStorage and DPAPI protect DB key | POC-specific server-side secrets | Only backend/Host receives DB credentials |
| Authentication | Local account/session associated with Electron renderer | Partial POC security foundation | Server-side identity, session, device and authorization services |
| Network | No LAN API found in inspected Main path | POC localhost-bound; not a LAN-ready service | Standalone, LAN and dedicated-host profiles use same API |
| Offline behavior | Local single-PC application can operate locally | POC has no approved offline client replica | No writable client fallback; network/Host failure is explicit |
| Migration | SQLite v26 is current desktop persistence | Disposable migration/Host design evidence | Separate controlled SQLite v26 import/reconciliation work is required |
| Backup/recovery | Desktop encrypted portable backup plus local recovery behavior | POC architecture/checklist only | Target backup/restore/recovery modules are planned, not accepted as complete |
| Licensing/device | Desktop device security/license/support unlock | Host device-trust concepts and POC | Target licensing/device trust are planned bounded contexts; not yet implemented |

The local Electron sender identity is not a remote authentication mechanism. Generic collection replacement or broad persistence IPC must not be exposed as an HTTP endpoint. Remote clients must never receive PostgreSQL credentials, DB files, encryption keys or an independent writable clinic database.

## 3. Deployment profile translation

The source deployment analysis describes three product profiles. The target ADR adopts the same user-visible topology while keeping one API and one data authority:

| Product profile | Target topology | Required invariant |
|---|---|---|
| A — Standalone | Django API + PostgreSQL + Client on one clinic computer | Client still uses the API; PostgreSQL is loopback-only |
| B — Primary laptop + remote Clients | Host/API + PostgreSQL on primary clinic computer; all local and remote Clients use HTTPS API | Host-local UI has no privileged shortcut; remote devices are enrolled and revocable |
| C — Dedicated Host | Django API + PostgreSQL + backup/maintenance on dedicated Host; remote Clients only | Exactly one writable Host; no direct client-to-PostgreSQL access |

The source installer's Electron/Node/Windows-service packaging is not itself the target installer design. Target Windows service lifecycle, installer roles, upgrade/uninstall behavior, TLS termination, firewall configuration and clean-machine verification remain separate release tasks.

## 4. Capability ownership translation

The existing Feature Parity Matrix remains the canonical row-by-row business inventory. This crosswalk records the architecture ownership rule so source code structures are not copied as target module boundaries.

| Source capability family | Target bounded context | Translation rule / acceptance note |
|---|---|---|
| Clinic identity, first-run setup, settings | `clinic` | Installation identity and clinic profile are authoritative server records; no local-only clinic database bootstrap on a Client |
| Users, roles, permissions, sessions, device trust | `identity` | Resolve actor and grants server-side on every request; exact operation permission and resource scope are separate; deny by default |
| Patient profile, medical history, dental chart | `patients` + `clinical` | Patient identity and medical warnings belong to patients; dental chart and performed clinical facts belong to clinical; history is not flattened into a generic JSON blob |
| Appointments, doctor schedules, Jalali calendar | `scheduling` | Server owns lifecycle, capacity, conflict prevention, clinic timezone and calendar package version |
| Treatment sessions, services, teeth/surfaces, clinical revisions | `clinical` | Preserve actual performed service as immutable clinical fact; correction uses explicit revision/compensation, not destructive overwrite |
| Insurers, contracts, tariffs, referrals, claims, modes A/B/C/D | `insurance` | Coverage and insurer-facing replacement mapping are separate from actual performed service; immutable snapshots and Mode D confidentiality remain non-bypassable |
| Patient debt/credit, receipts, allocations, installments, cashbox | `finance` | All money is integer Rial; ledger is authoritative; idempotency, append-only corrections and transactional posting are required |
| Staff, shifts, payroll, doctor commissions | `workforce` | Effective-dated rates, immutable statements/revisions and scoped HR projections |
| Stock, movements and balances | `inventory` | Movement ledger is immutable; balance is a projection; treatment consumption is an orchestrated cross-module command |
| Workday open/close/reopen | `workday` | Immutable close snapshots; close coordinates with finance, clinical and inventory |
| Attachments, patient documents, exports | `documents` + `reporting` | Private object storage, authorization per document/action, integrity and retention; reports are read-only projections |
| Security/business audit | `audit` | Actor, clinic, operation, resource, reason, request correlation and safe before/after summary; no secrets or unnecessary PHI |
| Backup, restore, recovery | `backup` | Encrypted consistent DB + attachments, manifests, integrity checks, recovery history and restore rehearsal |
| License, device binding, support unlock | `licensing` + `identity` | Signed entitlements and revocable device identity; private signing keys remain outside repository and runtime clients |
| SQLite v26 import | Dedicated migration/release workflow | Not a normal Django schema migration; read-only source copy, stable source mapping, issue ledger, reconciliation, rollback and explicit owner gate |

These ownership names follow the target `MODULE_BOUNDARIES.md` and app registry. Planned modules must only be created when their implementation phase begins; no empty placeholder Django apps should be registered just to mirror the source.

## 5. Non-negotiable invariants carried forward

- PostgreSQL is the single source of truth; clients never connect to it directly.
- One active Host is authoritative for a clinic. No dual-writable Host, dual-write, local SQLite fallback or writable offline replica.
- A disconnected Client must not claim a write succeeded before a server commit. Retryable mutations require idempotency.
- Business operations are named, typed commands/queries. No generic set-many/replace-all collection endpoint.
- Every user-invokable operation maps to one canonical operation ID and exact permission ID. Resource scope and field projection are enforced server-side and independently of UI visibility.
- Mode D confidentiality is absolute for prohibited roles and applies to direct reads, aggregates, reports, exports, print and derived projections.
- Money remains integer Rial. Zero receipt does not create credit; overpayment is explicit patient credit. Financial history is corrected through compensating entries.
- Historical clinical and financial facts are immutable; tariff/contract changes do not rewrite old snapshots.
- Migration accepts only verified SQLite schema v26 and contiguous migration history. Original source DB and recovery material remain untouched. No silent drops, guessed links, amount conversion or invented business history.
- Backups include database and associated files and are not accepted until a real isolated restore and reconciliation are demonstrated.
- Synthetic data only in development, tests and CI. No real patient data, secrets, signing keys, DBs or backups in repository or test artifacts.

## 6. Confirmed divergences and owner decisions

| ID | Divergence / open decision | Current disposition | Required action |
|---|---|---|---|
| D-01 | Desktop currently runs as one local Windows application; target must support standalone/LAN/dedicated-host profiles | Target ADR accepts three API-based profiles; not yet operationally proven | Implement and test deployment profiles in Release tasks |
| D-02 | Desktop uses SQLite v26; target uses PostgreSQL | Intentional architecture replacement | Separate migration design/import task; no schema-migration conflation |
| D-03 | Source Host POC is Node/HTTPS/Windows service; target is Django/DRF/Waitress | Intentional implementation divergence | Translate API/security/transaction contracts, not source runtime |
| D-04 | Source device enrollment, trust bundle, certificate lifecycle and offline support proof do not exist as complete target subsystem | Target identity/licensing contexts are planned; parity missing | Implement device trust and security tests before LAN production |
| D-05 | Patient archiving is removed by target migration 0004 although source has archive/deactivation behavior | Explicit product divergence; not assumed to be a bug | Owner must accept the divergence or approve a safe lifecycle design |
| D-06 | Source patient medical history/allergies/warnings have no complete dedicated target API/model parity in the audited target baseline | Missing capability | Assign to patients domain and implement with field-level authorization |
| D-07 | Source backup/recovery and licensing/device support flows have no complete target apps | Missing capabilities | Implement backup/recovery and licensing as release-blocking contexts |
| D-08 | Source has 162 canonical Host operations; target operation/permission mapping is not proven exhaustive | Open security parity work | Crosswalk all 162 operation IDs to target endpoint/use-case, permission, scope, projection and tests |
| D-09 | Reports/dashboard/print/export coverage is fragmented in target | Partial | Add reporting ownership and operation-specific authorization |
| D-10 | Source inventory consumption and target inventory/clinical modules lack proven atomic end-to-end integration | Partial integration gap | Implement orchestrated transaction and concurrency/reversal tests |
| D-11 | Windows service/install/upgrade/restore acceptance is not evidenced for target | Not accepted | Clean Windows 11 VM gates and restore rehearsal before production |
| D-12 | Source POC analysis is closed only for disposable technical POC; no production rewrite/live migration authorization is conveyed | Binding source limitation | Keep all production/live-data gates closed until separate explicit owner approval |

No undocumented divergence is accepted by this crosswalk. Where a business policy is unresolved, use only a conservative temporary behavior and leave the task open; do not silently infer a permanent policy from a source implementation detail.

### 6.1 Execution traceability — existing Notion tasks

The divergences below are assigned to existing items in the engineering acceptance tracker. These links establish ownership and sequencing; they do not mean the capabilities are implemented or accepted.

| Crosswalk item | Existing execution task(s) | Required outcome / closure evidence |
|---|---|---|
| D-01 deployment profiles | [DR-09-01](https://app.notion.com/p/42d15344d27a810088dde8fcd1adf0eb), [DR-09-02](https://app.notion.com/p/42d15344d27a817f8c46dd1d4cb190d0), [DR-09-07](https://app.notion.com/p/42d15344d27a8170ad29fb30703ecf34) | Supported topology, network/TLS boundary, installer and operational runbook verified |
| D-02 SQLite v26 migration | [DR-08-06](https://app.notion.com/p/42d15344d27a815dba5ec9e8cb0daf4e), [DR-09-07](https://app.notion.com/p/42d15344d27a8170ad29fb30703ecf34) | Separate controlled import/upgrade/rollback workflow; never conflate with Django schema migrations |
| D-03 Host POC runtime divergence | [DR-09-01](https://app.notion.com/p/42d15344d27a810088dde8fcd1adf0eb), [DR-02-01](https://app.notion.com/p/42d15344d27a814096fbd6d9257eef9b) | Preserve target-owned Django/DRF boundaries; do not port Node/Electron/SQLite topology |
| D-04 device trust and authorization | [DR-02-05](https://app.notion.com/p/42d15344d27a8138b00ff629bca190d0), [DR-09-05](https://app.notion.com/p/42d15344d27a8123b7cec7359bae4517), [DR-07-01](https://app.notion.com/p/42d15344d27a81f2af69d0c18b37ed78) | Server-side operation permissions, clinic/resource scope, device enrollment/revocation and threat-model evidence |
| D-05 patient archive/deactivation | [DR-03-01](https://app.notion.com/p/42d15344d27a81878de2f9518e65eafe) — **Owner decision required** | Product owner explicitly accepts the divergence or approves a safe, auditable lifecycle design; implementation must follow that decision |
| D-06 patient history/allergies/warnings | [DR-03-01](https://app.notion.com/p/42d15344d27a81878de2f9518e65eafe), [DR-05-04](https://app.notion.com/p/42d15344d27a8150a726ee2974a536f9) | Dedicated patient subresources, field-level authorization, history/audit behavior and UI parity |
| D-07 backup/recovery/licensing | [DR-09-03](https://app.notion.com/p/42d15344d27a81958b7dfafb1c264a65), [DR-09-04](https://app.notion.com/p/42d15344d27a81a38038dd6a2a88a09c), [DR-09-05](https://app.notion.com/p/42d15344d27a8123b7cec7359bae4517), [DR-09-07](https://app.notion.com/p/42d15344d27a8170ad29fb30703ecf34) | Encrypted DB+attachment backup, isolated restore/reconciliation, signed license and recovery flows |
| D-08 162 canonical Host operations | [DR-02-05](https://app.notion.com/p/42d15344d27a8138b00ff629bca190d0) | Every source operation ID mapped to target endpoint/use-case, permission ID, resource/clinic scope, field projection and positive/negative tests; unresolved items remain explicit |
| D-09 reports/dashboard/print/export | [DR-03-14](https://app.notion.com/p/42d15344d27a8132b596c265af15fe2e), [DR-05-16](https://app.notion.com/p/42d15344d27a813883a5eb1ac603f9b6), [DR-07-02](https://app.notion.com/p/42d15344d27a81139df1d3b7a9022a51) | Reconciled read models and operation-specific authorization across view/export/print |
| D-10 inventory/clinical atomicity | [DR-03-13](https://app.notion.com/p/42d15344d27a810b8d26d2d1b82d375c), [DR-06-05](https://app.notion.com/p/42d15344d27a8148bcfed80189bf304a), [DR-02-08](https://app.notion.com/p/42d15344d27a8148ae18e9d89ed835fe) | Transactional treatment consumption, concurrency, reversal and reconciliation tests |
| D-11 Windows install/upgrade/restore | [DR-09-01](https://app.notion.com/p/42d15344d27a810088dde8fcd1adf0eb), [DR-09-02](https://app.notion.com/p/42d15344d27a817f8c46dd1d4cb190d0), [DR-08-06](https://app.notion.com/p/42d15344d27a815dba5ec9e8cb0daf4e), [DR-09-04](https://app.notion.com/p/42d15344d27a81a38038dd6a2a88a09c) | Clean Windows VM install/upgrade, rollback and isolated restore acceptance |
| D-12 production/live-data restriction | [DR-10-01](https://app.notion.com/p/42d15344d27a819eab5fc18a81760304), [DR-10-02](https://app.notion.com/p/42d15344d27a81efacd3f9167c2bd4af), [DR-10-06](https://app.notion.com/p/42d15344d27a81259cb7e8859a468238), [DR-10-07](https://app.notion.com/p/42d15344d27a8159b282d58a2e29155b) | Production and live-clinic data remain blocked until the explicit legal, security, owner and Go/No-Go gates pass |



## 7. Source evidence and limitations

Primary source evidence:
- Audited desktop baseline: `feature/treatment-picker-per-user-permissions-currentbase-20261125` @ `6b0d00ab303bf1d6dd79fdd41510ea0b91cb7b50`.
- Host POC: `implementation/postgresql-production-20261128` @ `20ea6a9e880ca7463098caddd2f995055b8d05cb`.
- Source architecture index: `docs/architecture/postgresql-rewrite/README.md`.
- Source single-PC/LAN boundary: document 15.
- Source Host security architecture: document 30.
- Source SQLite v26 migration map: document 34.
- Source analysis closure/POC contract: document 37.
- Source deployment profiles/installer contract: document 39.
- Source authorization invariants/threat model: document 48.
- Target architecture: `docs/architecture/ADR-001-backend-architecture.md`, `docs/architecture/MODULE_BOUNDARIES.md`, `dr_saadat/apps/README.md`, and `docs/requirements/FEATURE_PARITY_MATRIX.md`.

The source analysis index explicitly states that the disposable POC is not production-ready and live-clinic migration is unauthorized. Some older source documents retain historical operation counts; document 48 and the current matrix use the corrected canonical count of 162. The count is a requirements inventory, not evidence that target operations are implemented.

## 8. Closure checklist

- [x] Exact source desktop and Host POC baselines distinguished.
- [x] Target DRF/PostgreSQL architecture and module ownership mapped.
- [x] Desktop/Host process and persistence boundaries compared.
- [x] Intentional architecture divergences recorded.
- [ ] Owner decisions recorded for patient archive and any other business-policy divergence.
- [ ] All 162 source operation IDs linked to target operation/permission/scope/projection/test evidence.
- [ ] Linked implementation tasks exist for every missing capability and production gate.
- [ ] Documentation-only local checks pass on the candidate commit.
- [ ] PR review and owner acceptance completed.
- [ ] CI only after explicit owner approval; merge only after separate explicit approval.

## 9. Scope and safety

This is a documentation-only architecture crosswalk. It does not modify source application code, source Host POC, target application code, database schema, migrations, installer, live clinic data, production permissions or deployment configuration. It does not authorize CI, PR creation, merge, production installation or live-clinic migration.
