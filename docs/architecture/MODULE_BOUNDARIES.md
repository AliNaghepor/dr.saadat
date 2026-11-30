# Backend module boundaries

- **Status:** Accepted baseline for CORE-02
- **Date:** 2026-11-29
- **Applies to:** Django REST Framework modular monolith; PostgreSQL is the single source of truth.

## 1. Layer dependency rules

Every business module follows the same direction:

```text
HTTP / DRF API
      |
      v
Application use-cases -----> Domain model and policies
      |                              ^
      v                              |
Infrastructure adapters -------------+
      |
      v
PostgreSQL / protected storage / OS services
```

Rules:

1. `api` may depend on `application`; it must not contain business decisions or direct ORM workflows.
2. `application` coordinates use-cases, authorization context, transaction boundaries, and domain policies.
3. `domain` contains deterministic entities, value objects, policies, and domain events. It must not import Django, DRF, HTTP, ORM, filesystem, or network code.
4. `infrastructure` implements persistence and external-system ports. It may depend on domain/application contracts, never the reverse.
5. A module must not import another module's ORM models or write to its tables directly.
6. Cross-module writes go through the owning module's application service. Cross-module reads use explicit query services/contracts.
7. Shared code is limited to stable primitives (IDs, money, dates, clock, result/error types). Do not create a generic shared "models" package.
8. Do not introduce asynchronous messaging or microservices until a measured requirement justifies them. Within the modular monolith, use explicit application orchestration and transactional outbox only where cross-module event delivery requires it.

## 2. Bounded contexts and ownership

| Module | Owns | May expose to other modules |
|---|---|---|
| `clinic` | Installation identity, clinic profile, settings, feature configuration | Clinic/install identity and configuration queries |
| `identity` | Users, credentials, roles, permissions, sessions, device trust, resource scopes | Authenticated actor and authorization decisions |
| `patients` | Patient identity, file number, contacts, medical history, allergies, patient-facing profile | Patient ID and approved patient summary/medical warning query |
| `scheduling` | Doctor schedules, exceptions, appointments, status/follow-up history, calendar package versions | Appointment ID, schedule availability, appointment events |
| `clinical` | Treatment sessions/items, dental chart, FDI tooth/surface identifiers, clinical history | Treatment IDs and immutable clinical/tariff snapshots |
| `insurance` | Insurers, contracts, tariff versions, service mappings, referrals, claims, insurer receivables, and the four treatment/insurance modes A/B/C/D | Coverage decisions, mode snapshots, claim state and insurer settlement facts |
| `finance` | Patient ledger, obligations, receipts, discounts, credits, allocations, installments, cash/card accounts | Patient balance, receipt and allocation facts |
| `workforce` | Doctors, staff, contracts, shifts, payroll, advances, doctor commissions/settlements | Provider/staff IDs and compensation/commission facts |
| `inventory` | Items, warehouses, stock movements, reservations, balance projections | Availability and immutable stock movement facts |
| `workday` | Working-day lifecycle, close/reopen events, immutable daily snapshots | Open/closed state and signed-off totals |
| `documents` | File metadata, ownership links, storage adapters, retention and integrity metadata | Authorized document reference and download capability |
| `reporting` | Read-only reporting queries, projections, export orchestration | Reports only; never owns or mutates source-of-truth business records |
| `audit` | Append-only security and business audit events | Audit writer contract and authorized audit queries |
| `backup` | Backup/restore jobs, manifests, integrity verification, recovery history | Backup status and restore operation contracts |
| `licensing` | Device fingerprint, signed license, activation/transfer/support challenges | License validation and device entitlement |

## 3. Ownership and cross-module rules

- A patient is created/edited only by `patients`; appointments reference a patient ID and do not duplicate or mutate patient identity.
- `scheduling` owns appointment lifecycle and its immutable status/follow-up history. A treatment references an appointment but does not change appointment state directly.
- `clinical` owns the actual treatment and the clinical record. It snapshots the tariff/service facts used at treatment time; it does not create patient ledger entries directly.
- `insurance` owns insurer-side coverage, the A/B/C/D treatment modes, actual-to-insurer service mapping, claim submission, acceptance/rejection, and insurer receivables. A claim rejection cannot silently rewrite clinical history or patient debt.
- `clinical` always records the actual performed service; an insurance replacement service is a separate insurer-facing mapping and never replaces the clinical fact. `finance` applies the approved patient-liability policy from the immutable mode snapshot.
- In Mode D, patient liability is exactly zero. Deductible, over-limit, and rejected amounts must not become patient debt, clinic revenue, or clinic discount; only the net claim amount allowed by the insurer limit may become an insurer receivable. Rejection disposition cannot silently transfer the balance to the patient.
- `finance` owns patient debt/credit and all receipts/allocations/installments. Clinical and insurance modules request financial postings through explicit application commands; they never write ledger tables.
- Mode D insurance-only treatments must be filtered by the owning clinical/insurance query policy before any receptionist-facing response, export, report, or document is produced. Finance must enforce zero patient liability independently; hiding a UI row is not a security control.
- `workforce` owns doctor/staff and compensation. Clinical treatment references provider IDs; commission accrual is generated through an explicit application use-case using immutable treatment/claim/payment facts.
- `inventory` owns stock balances and immutable movement records. Clinical treatment can request consumption; it cannot edit stock balances.
- `workday` closes only after the participating modules provide consistent totals and confirm that no incomplete financial treatment remains. Its close snapshot is immutable.
- `documents` owns bytes and document metadata. Other modules store document IDs and ownership relationships, never raw filesystem paths.
- `reporting` is read-only. Corrections are made in the owning module, not through a report or export.
- `audit` receives actor, action, resource, before/after summary, reason, correlation ID, and timestamp. It must not store passwords, tokens, private keys, or unnecessary medical details.

## 4. Transaction and consistency boundaries

- Each command has one explicit application-service transaction boundary.
- Use PostgreSQL constraints for uniqueness and referential integrity; do not rely on preflight validation alone.
- Use `transaction.atomic()` and `select_for_update()`/advisory locks only for identified race conditions.
- Financial and inventory writes are append-only ledgers with immutable correction/reversal records.
- Idempotency keys are required for retryable external/client write commands.
- Where one user action spans modules (e.g. post treatment + create patient obligation), an application-level orchestrator owns the transaction and invokes module services; modules do not import each other's ORM models.
- Cross-process notifications or background delivery, if later needed, must use an outbox written in the same transaction as the business change.

## 5. Installation and clinic scope

The initial product is deployed for one clinic per installation. The installation identity is still an explicit security/data scope in every use-case. A future multi-clinic database must be an explicit architecture decision with tenant-key constraints and isolation tests; it must not be inferred from a clinic ID field alone.

## 6. Implementation policy

- Create each real Django app when its implementation phase begins; do not install empty placeholder apps.
- Each module uses the same package layout: `domain/`, `application/`, `infrastructure/`, `api/`, and `tests/`.
- Add an app to `INSTALLED_APPS` only when it has a concrete model/configuration need.
- Module ownership changes require an ADR and a migration plan.
- The first schema migration for a module must include constraints, indexes, deletion policy, audit policy, and tests.
