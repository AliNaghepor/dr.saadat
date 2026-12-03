# ADR-002: Bounded contexts and module ownership

- **Status:** Accepted
- **Date:** 2026-11-29
- **Decision owner:** Product/engineering
- **Related:** ADR-001, MODULE_BOUNDARIES.md

## Decision

Use bounded-context Django apps with strict layer direction:

`api -> application -> domain`, with infrastructure implementing application/domain ports. No module imports another module's ORM models or writes its tables directly.

The initial ownership map has 15 modules: clinic, identity, patients, scheduling, clinical, insurance, finance, workforce, inventory, workday, documents, reporting, audit, backup, and licensing.

Each module owns its own data and application services. Cross-module writes use explicit application contracts and orchestrators; cross-module reads use query contracts. Reporting is read-only. Finance owns the patient ledger, insurance owns insurer claims/receivables, clinical owns treatment records, and inventory owns stock movements. Mode D privacy and zero-patient-liability are enforced by domain/application query and posting rules, not by UI hiding.

## Why

The system contains clinical, insurance, and financial records with different privacy and correction rules. A single global models/views layer makes those rules easy to bypass and creates circular dependencies. Bounded contexts make ownership explicit while retaining a single deployable service and one PostgreSQL database.

## Implementation constraints

- Create real Django apps when their phase starts; do not register empty placeholders.
- Each app follows `domain/`, `application/`, `infrastructure/`, `api/`, and `tests/`.
- Every cross-module dependency is explicit and reviewed.
- Use PostgreSQL constraints, transactions, locks, idempotency, append-only ledgers, and audit contracts at the owning boundary.
- Do not split into microservices or add an event broker without a measured requirement.
- A single-clinic-per-installation scope is the initial default. Multi-clinic tenancy requires a separate ADR and isolation tests.

See [MODULE_BOUNDARIES.md](MODULE_BOUNDARIES.md) for the full ownership matrix and transaction rules.
