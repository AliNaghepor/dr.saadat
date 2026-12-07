# Backend app dependency audit

- **Audit branch:** `feature/DR-02-01-module-boundaries-mainline`
- **Audited revision:** `e7acb15333c0755d6862ca0b1dcac08ce2e7b4db`
- **Scope:** application-layer imports and the module-boundary changes in DR-02-01.
- **Status:** pragmatic audit snapshot; not a claim that every cross-app ORM dependency has already been removed.

## Intended rule

The accepted architecture in [MODULE_BOUNDARIES.md](MODULE_BOUNDARIES.md) and ADR-002 defines module ownership:
- A module owns its ORM models and migrations.
- Other modules should use the owning module's application contracts for commands and query/reference contracts for reads.
- Cross-module orchestration may coordinate application services, but should not bypass ownership by importing another module's ORM models.
- API views/serializers should delegate business workflows to application services.

## Dependencies observed in the current implementation

The following edges were confirmed by inspecting application modules at the audited revision. This is a focused inventory of the relevant operational paths, not a generated exhaustive graph.

| Consumer | Provider | Current access | Assessment |
|---|---|---|---|
| `finance.application.ledger` | `patients` | `patients.application.references.patient_exists` | **Aligned after DR-02-01**; no Patient ORM import in the ledger service |
| `finance.application.ledger` | `workdays` | `workdays.application.commands.assert_workday_open` | Application contract |
| `appointments.application.commands` | `patients` | `patients.application.appointment_references.lock_patient` | Application contract |
| `appointments.application.commands` | `workforce` | `workforce.application.doctors` | Application contract |
| `appointments.application.commands` | `workdays` | `workdays.application.commands` | Application contract |
| `treatments.application.commands` | `appointments` | `appointments.application.references` | Application contract |
| `treatments.application.commands` | `patients` | `patients.application.references` | Application contract |
| `treatments.application.commands` | `workforce` | `workforce.application.doctors` | Application contract |
| `treatments.application.commands` | `insurance` | Direct imports from `insurance.models` | Legacy ORM coupling; follow-up candidate |
| `treatments.application.commands` | `workdays` | Direct import of `TreatmentFinancialSnapshot` from `workdays.models` | Legacy ORM coupling; follow-up candidate |
| `inventory.application.commands` | `patients` | `patients.application.references.is_visible_patient` | Application contract |
| `inventory.application.commands` | `treatments` | Direct import of `TreatmentItem` | Legacy ORM coupling; follow-up candidate |
| `insurance.application.claims` | `treatments` | Local import of `TreatmentItem` inside claim creation | Legacy ORM coupling; follow-up candidate |
| `finance.application.clinic_reports` | `appointments`, `patients`, `treatments` | Direct ORM reads for aggregate reporting | Read-only reporting coupling; candidate for owner-provided query contracts |
| `finance.application.reports` | `insurance`, `treatments` | Direct ORM reads for financial aggregation | Read-only reporting coupling; candidate for owner-provided query contracts |
| `workdays.application.commands` | `appointments`, `finance`, `insurance`, `inventory`, `treatments`, `workforce` | Direct ORM reads while capturing daily close totals | Cross-module close orchestration currently bypasses query contracts |
| `finance.application.cashbox` | `identity` | Direct import of `IdentityProfile` for actor lock check | Should use an identity authorization/reference contract |

## DR-02-01 change

The patient-existence check in the finance ledger now calls `patients.application.references.patient_exists`. The ledger no longer imports or queries the Patient model directly. Regression tests cover both `post_patient_entry` and `refund_patient_credit` when given an unknown patient ID and verify that no account or ledger entry is created.

## Pragmatic disposition

To keep delivery moving, DR-02-01 addresses the concrete Finance → Patients ownership leak in the ledger path and records the remaining edges above rather than triggering a broad refactor of reporting, workday close, treatment, inventory, and identity workflows in this delivery.

The remaining direct ORM edges are explicit technical debt, not silently accepted as full compliance with ADR-002. They should be handled incrementally when the owning workflows are next changed. Prioritize:
1. Identity authorization/reference contract for actor lock state.
2. Treatment/insurance and treatment/workday command contracts.
3. Inventory/treatment reference contract.
4. Owner-provided read/query contracts for reports and workday close totals.

## Verification limits

- Ruff, Ruff format, mypy, Django checks, OpenAPI generation, migration drift, Finance ledger tests, and the full PostgreSQL-backed backend suite were run locally on the code revision before this documentation-only audit note was added.
- The full backend suite reported 563 passing tests.
- This document does not claim that a repository-wide automated import-cycle or cross-app ORM-import gate has been added. A future lightweight architecture check can enforce these rules without requiring a broad runtime refactor.
