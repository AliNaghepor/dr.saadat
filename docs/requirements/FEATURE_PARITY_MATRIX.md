# DR-01-01 — Feature Parity Matrix

**Status:** Initial source-traced matrix; review required  
**Prepared:** 2026-12-05  
**Target:** `AliNaghepor/dr.saadat` — `main`  
**Reference:** `DarkNightmare325/dr` — audited application baseline plus PostgreSQL Host/POC design  
**Purpose:** Track business capability parity without copying the legacy desktop architecture into the Django API.

## 1. Immutable evidence baseline

| Evidence | Exact ref | Role in this matrix |
|---|---|---|
| Audited source application | `feature/treatment-picker-per-user-permissions-currentbase-20261125` @ `6b0d00ab303bf1d6dd79fdd41510ea0b91cb7b50` | Source application behavior audited by the source rewrite documents; version 1.0.18; SQLite schema v26 |
| Source PostgreSQL/Host implementation and analysis | `implementation/postgresql-production-20261128` @ `20ea6a9e880ca7463098caddd2f995055b8d05cb` | Host POC, relational migration design, command/query catalogue, deployment and execution checklist |
| Source default branch (not the audited baseline) | `main` @ `1daeca35418e6ad9bb7860cee957e343f5121003` | Older application baseline; must not silently replace the audited 1.0.18 source |
| Target application | `main` @ `72d32d99d13e4ac48fbc2204955fc9b7332f96fb` | Django REST Framework modular monolith, PostgreSQL |

**Important source distinction:** source document 37 identifies the audited application commit above and explicitly warns that source `main` is an older baseline. The source PostgreSQL Host branch is a disposable POC/implementation evidence branch, not proof that the whole rewrite is production-ready. Source document 37 says production rewrite and live-clinic migration are not authorized by that document. Source document 35 is an implementation/release checklist, not a declaration that all gates passed.

**Target architecture:** Django REST Framework modular monolith; PostgreSQL is the source of truth. Target module ownership is defined in `docs/architecture/MODULE_BOUNDARIES.md`. This is intentionally not a port of Electron IPC, SQLite storage, or a Node Host service.

## 2. Status vocabulary

- **Backend/API — Present:** target code paths exist for the capability. This does not imply full acceptance.
- **Backend/API — Partial:** some entities/use-cases/endpoints exist; source behavior, edge cases, permissions, or integration still need parity verification.
- **Backend/API — Missing:** no corresponding implemented target module/feature was found in the pinned target tree.
- **Frontend — Unverified:** the target contains a frontend, but this task did not audit every route/component against this capability.
- **Tests — Present / Partial / Unverified:** test files exist, but only executed results tied to an exact commit count as a pass.
- **Production — Not accepted:** no row is production-accepted solely because source POC code or target code exists.

A feature may be closed only when its API contract, authorization and data scope, persistence/invariants, frontend integration where applicable, automated tests, local evidence, CI result, and owner acceptance are all addressed by the corresponding task(s).

## 3. Feature parity matrix

| ID | Source capability / business behavior | Source evidence (pinned branch) | Target ownership / evidence on pinned target main | Backend/API | Frontend | Tests | Production |
|---|---|---|---|---|---|---|---|
| ID-01 | First-run clinic installation identity and clinic profile | Host foundation migrations; source docs 30, 32, 39 | `clinic/models/installation.py`, `clinic/models/profile.py`, provisioning command and tests | Partial | Unverified | Present, scope partial | Not accepted |
| ID-02 | User accounts, password lifecycle, first login password change, active/inactive accounts | `host/src/commands/user-account-lifecycle.mjs`, `user-password.mjs`; source docs 37, 48 | `identity/models/profile.py`, identity API and migrations 0001–0004 | Partial | Unverified | Partial | Not accepted |
| ID-03 | Role presets and individually assignable permissions | `user-permissions.mjs`, `user-role-presets.mjs`; source permission catalogue and docs 22–25, 48 | `identity/models/role.py`, `permission_code.py`, management API | Partial | Unverified | Partial | Not accepted |
| ID-04 | Independent resource scopes for patient/doctor/staff/insurer and server-side authorization | Source doc 48; source Host security/query authorization | Target identity permission model, patients/appointments/insurance/workforce permission code; inspect exact scope coverage per operation | Partial; full source operation matrix not yet proven | Unverified | Partial; exhaustive allow/deny and concurrency proof outstanding | Not accepted |
| ID-05 | Device enrollment, device-bound sessions, trust bundle, TLS identity, revocation and offline support proof | Host migrations 0002–0005; `host/src/security/*`; source docs 30, 37, 48 | No equivalent device registry/enrollment/trust subsystem found in target apps | Missing | Unverified | Missing parity evidence | Not accepted |
| ID-06 | Login throttling, lockout, session invalidation and logout | Source auth service; Host identity and security modules | `identity/infrastructure/authentication.py`, `login_throttle.py`, identity API | Partial | Unverified | Partial | Not accepted |
| ID-07 | Append-only audit of security and business changes with actor, reason and request correlation | Source Host audit/idempotency foundation; docs 31, 32, 48 | `audit/models/event.py`, `audit/application/record.py`, audit API; core request context/middleware | Partial | Unverified | Partial | Not accepted |
| PAT-01 | Patient profile creation, editing, file number, identity/contact fields and validation | `patient-profile.mjs`, `patient-profile-edit.mjs`; migrations 0009–0013 | `patients/models/patient.py`, patient serializers/views, number allocator and migrations | Partial | Unverified | Present, coverage partial | Not accepted |
| PAT-02 | Patient search/directory with bounded projections, pagination and permission scope | `host/src/queries/patient-directory.mjs`, `patient-profile.mjs` | Patient list/detail APIs and filters; verify parity of every source filter and projection | Partial | Unverified | Partial | Not accepted |
| PAT-03 | Patient archive/deactivation and history preservation | `patient-profile-archive.mjs`; migration 0013 | Current target migration 0004 explicitly removes patient archiving; no parity implementation found | Missing / deliberate divergence requiring product decision | Unverified | Missing parity tests | Not accepted |
| PAT-04 | Medical history, allergies and clinical warnings | `patient-medical-history.mjs`; migration 0014 | No dedicated target medical-history model/API found in pinned target app tree | Missing | Unverified | Missing | Not accepted |
| PAT-05 | Primary doctor and patient-to-organization links | Source patient profile and resource-scope model | `patients/application/primary_doctor.py`, `organizations` app and migrations | Present, verify complete workflows | Unverified | Present, partial | Not accepted |
| PAT-06 | Patient dental chart, FDI tooth/surface status and history | `patient-dental-chart.mjs`; migration 0015 | Treatment models/API and treatment migrations include tooth statuses; inspect chart read/write parity | Partial | Unverified | Partial | Not accepted |
| PAT-07 | Patient documents/attachments, secure upload and authorized retrieval | Source permanent files and migration 0028; source docs 12, 32 | `documents` app, upload application, storage adapter, permissions and API | Partial | Unverified | Present, partial | Not accepted |
| APT-01 | Doctor schedules, working hours and schedule exceptions | `appointments.mjs`, schedule policy; migrations 0035–0037 | `appointments` API/application/models; schedule serializers/views and migrations | Present, verify source parity | Unverified | Present | Not accepted |
| APT-02 | Appointment create/edit/cancel/archive, status and follow-up history | Source appointment commands and queries | `appointments/api/views.py`, commands, workflow migrations | Present, verify all transitions | Unverified | Present | Not accepted |
| APT-03 | Conflict prevention, capacity and concurrent booking | Source appointment policy and transaction plan | `appointments/application/calendar_locks.py`, schedule rules, tests | Partial; PostgreSQL concurrency acceptance still required | Unverified | Present, concurrency scope to verify | Not accepted |
| APT-04 | Jalali calendar arithmetic, official annual calendar package, holidays and clinic closures | `calendar-dataset.mjs`; migrations 0007, 0033; source docs 28, 36, 44, 47 | `appointments/application/calendar_packages.py`, calendar API and tests; target docs APT-03-04 | Partial; signed annual dataset completeness must be verified | Unverified | Present, official vector coverage incomplete until proven | Not accepted |
| APT-05 | Clinic timezone, business date, local time and date-boundary rules | Source docs 28, 36, 41 | Target environment configuration and appointment calendar implementation | Partial | Unverified | Partial | Not accepted |
| CLN-01 | Treatment session with multiple services, teeth/surfaces, doctor, notes and lifecycle | `treatment-create.mjs`, `treatment-clinical-edit.mjs`; migrations 0016–0017 | `treatments` models/API/application and migrations | Partial; multi-item/session lifecycle parity to verify | Unverified | Present, partial | Not accepted |
| CLN-02 | Immutable clinical history, corrections/revisions and no destructive rewrite | Source docs 02, 04, 31, 32; Host treatment commands | Target treatments app and audit; immutable correction semantics need explicit verification | Partial | Unverified | Partial | Not accepted |
| CLN-03 | Actual service vs insurer-facing replacement mapping and tariff/financial snapshots | Source docs 02, 04, 29, 32; migrations 0019, 0049 | Treatments + insurance applications and snapshot migrations | Partial | Unverified | Present, partial | Not accepted |
| CLN-04 | Treatment insurance modes A/B/C/D; Mode D zero patient liability and non-overridable confidentiality | Source docs 02, 04, 37, 48 | Treatments insurance-only migrations 0009–0011, finance mode D tests, insurance app | Partial; full cross-projection confidentiality audit remains | Unverified | Present, not exhaustive | Not accepted |
| INS-01 | Insurer catalogue, contracts, coverage and effective dates | `insurance-catalog.mjs`; migrations 0018, 0064 | `insurance` models, API, contract and service commands | Present, verify contract edge cases | Unverified | Present | Not accepted |
| INS-02 | Versioned tariffs, tariff lines, service mappings and historic snapshots | Source tariff analysis doc 05; migrations 0018–0019 | Insurance tariff-version/mapping APIs; treatments tariff snapshot migrations | Present, verify full version deactivation and historic behavior | Unverified | Present | Not accepted |
| INS-03 | Referrals, expiry, capacity and referral history | Source referral commands and migration 0020 | Insurance referral APIs/application and migrations 0006/0010 | Present, verify capacity and expiry edge cases | Unverified | Present | Not accepted |
| INS-04 | Claim creation, batch submission, review, rejection/correction and insurer settlement | Source insurance and receivable docs; migrations 0023–0026, 0048, 0053 | Insurance claim APIs/application and claim/receipt migrations | Partial; batch/reconciliation parity to verify | Unverified | Present, partial | Not accepted |
| FIN-01 | Patient ledger, obligations, receipts and immutable financial source events | `finance-ledger.mjs`; migrations 0021–0022, 0049 | `finance/application/ledger.py`, models and API | Present, verify complete source reconciliation | Unverified | Present | Not accepted |
| FIN-02 | Payment channels, receipts, partial allocations and installment plans | Source finance docs and payment commands | Finance APIs, installments application and migrations 0002/0005 | Present, verify all source scenarios | Unverified | Present | Not accepted |
| FIN-03 | Discounts, reasoned authorization, zero receipts and no credit from zero receipt | Source docs 02, 04; finance commands | Finance migrations 0003 and discount/zero-receipt tests | Present, verify all role and edge rules | Unverified | Present | Not accepted |
| FIN-04 | Overpayment credit, refunds, reversals and immutable corrections | Source finance ledger and migration map | Finance migration 0004, patient credit/refund application/tests | Present, verify reconciliation | Unverified | Present | Not accepted |
| FIN-05 | Insurer receivable, insurer receipts and settlement reconciliation | Source migrations 0023–0026, 0048, 0053 | Insurance claims/receipts and finance ledger integration | Partial; settlement/date reconciliation must be verified | Unverified | Partial | Not accepted |
| FIN-06 | Cashbox, cash/card accounts, expenses, close totals and variance | `clinic-expenses.mjs`; migrations 0046, 0067–0068 | Finance cashbox/expenses and workdays app | Partial; end-to-end close reconciliation still open | Unverified | Present, partial | Not accepted |
| WRK-01 | Staff directory, staff profiles, doctor identity and contracts | `staff-directory.mjs`; migrations 0039, 0045 | `workforce` staff APIs/models and migrations 0003–0005 | Partial | Unverified | Present | Not accepted |
| WRK-02 | Shifts, attendance, correction events and staff scheduling | Source staff/shift queries and migrations 0042, 0060 | Workforce payroll attendance models/API; appointments schedule references | Partial | Unverified | Present, partial | Not accepted |
| WRK-03 | Payroll periods, statements, revisions, advances and staged payments | `payroll.mjs`; migrations 0039, 0041, 0055–0062 | Workforce payroll application, views, migrations and tests | Partial; full payroll policy parity to verify | Unverified | Present | Not accepted |
| WRK-04 | Doctor commission accrual, effective rates, payout cadence and reversals | `doctor-commission.mjs`, accrual commands; migrations 0040, 0047, 0050–0053 | Workforce doctor commission application and payroll/commission migrations | Partial; source basis and insurer collection edge cases require verification | Unverified | Present, partial | Not accepted |
| INV-01 | Inventory catalogue, stock in/out/adjustment, movement ledger and balance projection | `inventory.mjs`; migrations 0063, 0069 | `inventory` models/API/application and migrations 0001–0002 | Partial; immutable movement and projection invariants to verify | Unverified | Present | Not accepted |
| INV-02 | Treatment-linked material consumption, reversals and stock reconciliation | Source inventory command and domain docs 10, 31, 32 | Inventory and treatments exist; complete atomic cross-module consumption not proven | Partial / integration gap | Unverified | Partial | Not accepted |
| WD-01 | Workday open/close/reopen lifecycle, close snapshots and operation guards | `workdays.mjs`; migrations 0066–0067 | `workdays` API/application/models and tests | Present, verify full cross-module close contract | Unverified | Present | Not accepted |
| RPT-01 | Dashboard widgets and cross-module summary queries with independent authorization | `host/src/queries/dashboard.mjs`; source doc 19 | Finance clinic reports and target frontend dashboard; no dedicated reporting app | Partial | Unverified | Partial | Not accepted |
| RPT-02 | Patient, appointment, treatment, insurance, finance, payroll and inventory reports | Source report queries and docs 12, 19 | Finance reports exist; other domain report coverage is fragmented; `reporting` app absent | Partial / missing domains | Unverified | Partial | Not accepted |
| RPT-03 | Export, print and preview with operation-specific permission and redacted projections | Source doc 12 and source authorization contract | Documents and finance APIs exist; full export/print authorization matrix not found | Partial | Unverified | Partial | Not accepted |
| CFG-01 | Clinic settings, profile, timezone, configurable options and branding | Source settings/clinic identity and doc 32 | Clinic profile/installation and patient form options; generic clinic settings app not found | Partial | Unverified | Partial | Not accepted |
| CFG-02 | Base data packages, insurer/tariff catalog import and versioned updates | Source base-data package and signed calendar package | Target calendar packages and insurer tariff APIs; general signed base-data import not found | Partial | Unverified | Partial | Not accepted |
| DOC-01 | Secure documents, private storage, integrity, malware/content validation and retention | Source permanent files; docs 12, 32 | Documents upload/storage APIs; malware scanning, encryption-at-rest and retention acceptance not established | Partial | Unverified | Partial | Not accepted |
| BAK-01 | Encrypted backup archive, manifests, integrity verification and restore | Source `electron/automatic-backups.cjs`, `portable-backup.cjs`; Host docs 32, 35 | No target `backup` app or backup/restore job implementation found | Missing | Unverified | Missing | Not accepted |
| BAK-02 | Recovery bundle, restore authorization, recovery history and tested RPO/RTO | Source docs 11, 30, 32, 39 | No target recovery subsystem found | Missing | Unverified | Missing | Not accepted |
| LIC-01 | Offline license activation, device binding, transfer, expiry/revocation and support unlock | Source `electron/license-service.cjs`, `device-security.cjs`; Host security docs | No target `licensing` app found | Missing | Unverified | Missing | Not accepted |
| DEP-01 | Single-PC, LAN Host and client deployment profiles; service lifecycle and TLS | Source docs 15, 30, 39; Host service and installer scripts | Target Django WSGI/Waitress production runtime and environment docs; no equivalent Host Windows installer/service/client provisioning | Partial; deployment architecture differs and requires owner decision | Unverified | Partial | Not accepted |
| MIG-01 | Safe SQLite v26 to relational PostgreSQL migration, mapping, issue resolution, reconciliation and rollback | Source doc 34; Host migrations and migration checklist docs 35, 37 | Django migrations manage target schema only; no source SQLite v26 importer or migration reconciliation subsystem found | Missing | Not applicable / unverified | Missing | Not accepted |
| API-01 | Versioned API contracts, validation, stable error envelope, OpenAPI and health/readiness | Source typed Host command/query envelopes; docs 30, 31, 48 | Core API exceptions/serializers/health, DRF routes and OpenAPI docs | Present, verify endpoint-wide conformance | Unverified | Present, endpoint coverage to verify | Not accepted |
| API-02 | Idempotency, bounded pagination, request IDs, safe logging and retry semantics | Source docs 31, 37, 48; Host idempotency/query executor | Target core request context, middleware, pagination, finance/appointment command paths | Partial; global mutation coverage not proven | Unverified | Partial | Not accepted |
| DB-01 | Fully relational PostgreSQL model, constraints, indexes, immutable ledgers and least-privilege runtime | Source docs 26, 31, 32, 41, 43 | Target Django models/migrations and PostgreSQL pool/timeout docs | Partial; schema parity and runtime privilege proof remain | Not applicable | Partial | Not accepted |
| QA-01 | Domain, API, permission, scope, concurrency, migration, E2E and recovery test matrix | Source docs 18, 31, 35, 40, 48 | Target per-app pytest suites and frontend test suites; no single complete parity evidence bundle | Partial | Unverified | Partial; actual local results required | Not accepted |

## 4. Cross-cutting gaps and architecture decisions

1. **Do not copy the source Host stack into the Django target.** The source Host POC uses Node/HTTPS/Windows service/DPAPI and is valuable as a requirements and threat-model reference. The target's accepted architecture is a Django modular monolith with PostgreSQL and Waitress. Translate invariants and workflows, not process topology or implementation language.
2. **No source-to-target data migration is present.** Django schema migrations are not a SQLite v26 data importer. A separate migration design, synthetic fixtures, reconciliation report, rollback and owner approval are required before any clinic data is touched.
3. **Backup, recovery and licensing are real parity gaps.** Target module registry lists these as planned contexts, but the pinned target tree has no implemented `backup` or `licensing` app.
4. **Reporting is incomplete as a bounded context.** Finance reporting exists, but the target `reporting` app is not present and domain-wide report/export/print scopes need explicit implementation.
5. **Medical history is a source capability requiring explicit target ownership.** The current target patient tree does not show a dedicated medical-history model/API. Do not silently drop allergies, warnings or medical history.
6. **Patient archive is a deliberate mismatch, not an automatic bug.** Target migration `0004_remove_patient_archiving.py` removes archiving. Product/owner decision is required to accept the divergence or restore a safe lifecycle.
7. **Security scope must be operation-level.** A role/permission model alone does not establish parity with the source's resource scopes, device trust, projection isolation and non-overridable Mode D confidentiality.
8. **Source operation catalogue count:** source doc 48 corrects the canonical command/query matrix to 162 operations. The older 159 count in earlier source documents is historical. This is a source requirement catalogue, not proof that 162 target operations are implemented.
9. **Tests are evidence, not filenames.** A test file in GitHub is not a pass. Local test results must be tied to the exact candidate commit; CI remains opt-in under the current workflow and must not be triggered without owner approval.

## 5. Priority follow-up work

| Priority | Gap / follow-up | Proposed task area |
|---|---|---|
| Critical | Approve the audited source baseline, target divergence decisions, patient medical-history ownership and patient archive policy | Requirements / owner decisions |
| Critical | Operation-by-operation permission and resource-scope crosswalk against the 162 source operation IDs | Backend security |
| Critical | Complete clinical, insurance and financial invariants including Mode D confidentiality, ledger reconciliation and concurrent posting | Backend core/modules |
| Critical | SQLite v26 migration design, fixture rehearsal, reconciliation and rollback | Migration / release |
| Critical | Backup/restore, recovery and licensing architecture and implementation | Operations / release |
| High | Complete staff/payroll/commission and inventory consumption parity | Backend modules |
| High | Complete reports, dashboard, print/export authorization and clinic settings | Backend / frontend |
| High | Verify signed official calendar datasets, timezone and Jalali boundary rules | Scheduling / calendar |
| High | Cross-route frontend-to-API mapping and E2E workflows | Frontend / integration |
| Critical | Production deployment, clean-machine upgrade/recovery, security, performance and owner Go/No-Go | Production gate |

## 6. Reproducible local verification (documentation-only change)

Run from the target repository after fetching the task branch:

```powershell
Set-Location "D:\dr.saadat"
git fetch origin
git switch docs/DR-01-01-feature-parity-matrix
git pull --ff-only origin docs/DR-01-01-feature-parity-matrix

# Verify exact branch and changed paths
git status --short
git rev-parse HEAD
git diff --check origin/main...HEAD
git diff --stat origin/main...HEAD

# Confirm the matrix exists and contains all required domains
$matrix = Get-Content ".\docs\requirements\FEATURE_PARITY_MATRIX.md" -Raw
$required = @(
  "Identity", "Patient", "Appointment", "Treatment", "Insurance",
  "Finance", "Staff", "Inventory", "Workday", "Reports",
  "Settings", "backup", "licensing", "SQLite v26"
)
$missing = $required | Where-Object { $matrix -notmatch [regex]::Escape($_) }
if ($missing) { throw "Missing matrix coverage: $($missing -join ', ')" }
Write-Host "Feature parity matrix coverage check passed." -ForegroundColor Green
```

This task changes documentation only; no Django code, migrations, frontend code, CI workflow, production database, source repository, or clinic data is modified. No CI workflow is requested or triggered by this commit.

## 7. Closure criteria

- [ ] Owner/agent review confirms the pinned source and target SHAs are the intended baselines.
- [ ] Every source capability has a row, target owner, explicit parity status and evidence path.
- [ ] Every intentional divergence is documented and has an owner decision or linked task.
- [ ] The 162-operation source catalogue is cross-linked to a target operation/permission mapping task; no count is treated as implementation evidence.
- [ ] Local documentation checks pass on the candidate commit.
- [ ] PR is reviewed; no merge occurs until local evidence is accepted and the owner explicitly approves merge.
- [ ] CI is run only after explicit owner approval; after successful CI and merge, update this Notion task to Done.

## 8. Primary source and target references

### Source
- [Audited source application](https://github.com/DarkNightmare325/dr/tree/feature/treatment-picker-per-user-permissions-currentbase-20261125)
- [Source PostgreSQL/Host branch](https://github.com/DarkNightmare325/dr/tree/implementation/postgresql-production-20261128)
- [Source rewrite analysis index](https://github.com/DarkNightmare325/dr/blob/implementation/postgresql-production-20261128/docs/architecture/postgresql-rewrite/README.md)
- [Source SQLite v26 migration map](https://github.com/DarkNightmare325/dr/blob/implementation/postgresql-production-20261128/docs/architecture/postgresql-rewrite/34-sqlite-v26-source-to-postgresql-migration-map-v0.1.md)
- [Source execution checklist](https://github.com/DarkNightmare325/dr/blob/implementation/postgresql-production-20261128/docs/architecture/postgresql-rewrite/40-live-execution-checklist-v0.1.md)
- [Source authorization threat model](https://github.com/DarkNightmare325/dr/blob/implementation/postgresql-production-20261128/docs/architecture/postgresql-rewrite/48-host-authorization-invariants-and-threat-model-v0.1.md)

### Target
- [Target main](https://github.com/AliNaghepor/dr.saadat/tree/main)
- [Target module boundaries](https://github.com/AliNaghepor/dr.saadat/blob/main/docs/architecture/MODULE_BOUNDARIES.md)
- [Target application registry](https://github.com/AliNaghepor/dr.saadat/blob/main/dr_saadat/apps/README.md)
- [Target CI workflow](https://github.com/AliNaghepor/dr.saadat/blob/main/.github/workflows/ci.yml)
