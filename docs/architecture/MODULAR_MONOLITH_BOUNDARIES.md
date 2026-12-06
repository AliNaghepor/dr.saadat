# Modular Monolith Boundary Audit

**Baseline:** `main` at `e72f41e7cfc6ed88b7ff7a66423e16ae56cf6b76`  
**Scope:** `dr_saadat/apps` and `dr_saadat/config`  
**Status:** Initial static audit; findings require remediation and regression guards before this task is complete.

## Intended dependency direction

Each bounded context owns its models, migrations, application commands, and API transport. The preferred direction is:

```text
HTTP / DRF API -> application use cases -> owning context models
                              |
                              +-> published application reference contracts of other contexts
domain rules -> no Django ORM, DRF, HTTP, or infrastructure imports
infrastructure -> adapters; never imported by domain rules
```

The existing `core/domain/README.md`, `core/application/README.md`, and `core/infrastructure/README.md` establish these layer rules. Cross-context identifiers should remain scalar UUID references unless a deliberate database-level ownership relationship is documented.

## Context ownership map

| Context | Owns |
|---|---|
| identity | Authentication identity, roles, permissions, login throttling |
| clinic | Installation singleton, clinic profile and timezone |
| patients | Patient identity, file number, demographics, medical history |
| workforce | Doctors, staff, compensation, attendance and payroll |
| appointments | Appointment lifecycle, schedules, calendar packages and appointment history |
| treatments | Treatment sessions/items, tooth chart and treatment history |
| insurance | Insurers, contracts, tariffs, referrals, claims and insurer receipts |
| finance | Patient ledger, allocations, patient receipts, cashbox and clinic expenses |
| inventory | Units, warehouses, catalogue, stock movements and balances |
| workdays | Business-day lifecycle, close snapshots and treatment financial snapshots |
| documents | Private patient document metadata, source ownership checks and storage orchestration |
| organizations | Organization directory and patient-organization assignment history |
| audit | Append-only audit events and recording contract |
| core | Shared API primitives and cross-cutting infrastructure |

## Confirmed boundary violations

The following are source-level findings on the baseline commit, not hypothetical risks.

| Location | Current dependency | Why it violates the boundary | Required direction |
|---|---|---|---|
| `documents/application/uploads.py` | Imports ORM models from appointments, insurance, patients and treatments | Documents queries four other contexts' tables directly to validate source ownership | Publish narrow `belongs_to_patient` / `get_patient` reference contracts from the owning contexts; documents calls those contracts |
| `documents/api/views.py` | Imports and queries `patients.Patient` directly | The documents transport layer reaches into another context's persistence model | Resolve the patient through a patients application reference contract |
| `finance/application/ledger.py` | Imports and queries `patients.Patient` directly | Ledger posting bypasses the patients context's reference boundary | Use a patient lookup/lock contract while preserving the FK assignment required by `PatientAccount` |
| `workdays/application/commands.py` | Imports `identity.IdentityProfile` directly | Workday policy depends on identity persistence details | Expose an active-manager/actor authorization contract from identity |
| `treatments/application/commands.py` | Imports insurance ORM models directly | Treatment commands couple to tariff/referral persistence rather than insurance contracts | Publish tariff snapshot and referral validation contracts from insurance |

## Intentional scalar references already in place

- Appointments stores `patient_id` and `doctor_id` as UUIDs, not cross-context ORM foreign keys.
- Treatment sessions store patient and appointment UUID references.
- Insurance claim lines store `treatment_item_id` as a UUID, avoiding a reverse ORM dependency on treatments.
- Document source references are stored as `source_type` + `source_id`; source ownership must still be validated through provider contracts.

These are useful patterns to standardize, not a reason to remove every FK. Intra-context FKs and explicit platform-owned relationships remain appropriate.

## Additional structural risks to resolve

1. **Workday/treatment persistence coupling:** `workdays.TreatmentFinancialSnapshot` has direct FKs to `treatments.TreatmentItem` and `TreatmentSession`. Decide whether the snapshot is an owned workday record with scalar source IDs or an explicitly shared relational aggregate. Document the decision before changing schema.
2. **Thin layer coverage:** several contexts have application modules, while others still concentrate most behavior in API views. Audit views/serializers for writes, transactions, state transitions and domain validation; move only business operations, not request parsing/response mapping, into application commands.
3. **No enforced import policy:** current layer rules are README guidance. Add a deterministic static architecture test with a small explicit allowlist after the existing imports are classified; do not introduce a blanket rule that breaks legitimate provider contracts.
4. **No declared context dependency graph:** add a machine-readable or test-verified graph so new reverse dependencies and cycles are reviewed.

## Remediation order

1. Extract provider-owned reference contracts for patient, appointment, treatment, insurance and identity lookups.
2. Refactor documents and finance to use those contracts; retain source ownership checks and transaction/locking behavior.
3. Refactor treatment tariff/referral reads behind insurance application contracts.
4. Refactor workday manager authorization behind identity contracts.
5. Decide the workday/treatment snapshot relationship explicitly.
6. Add static import-layer tests and regression tests for each published contract.
7. Re-run Ruff, mypy, Django checks, OpenAPI validation, migration drift and the complete PostgreSQL test suite.

## Acceptance evidence still required

- No unapproved cross-context model imports in application/API modules.
- No import cycles.
- Business state transitions and transactional writes live in application commands, not API views/serializers.
- A tested dependency graph and documented exceptions.
- Full local verification and PostgreSQL test suite, followed by PR review, merge and successful CI.
