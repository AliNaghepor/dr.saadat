# ADR-001: Backend architecture and technology stack

- **Status:** Accepted
- **Date:** 2026-11-29
- **Scope:** Backend/API only. Client UI is explicitly out of scope for this increment.

## Context

The destination repository was empty. The reference product has a working local SQLite/Electron path and a separate PostgreSQL Host preview path; those paths are not a single production-ready implementation. The clinic product must support one-computer, LAN Host/client, and dedicated-server deployments without allowing clients to connect directly to PostgreSQL.

The product is commercially important and includes clinical history, insurance rules, patient balances, payroll, inventory, audit, licensing, and backup/restore. These domains must remain testable and independently evolvable.

## Decision

Build a **Modular Monolith** using:

- Python 3.14.10
- Django 5.2.19 LTS
- Django REST Framework 3.18.3
- PostgreSQL 18.7
- Psycopg 3.3.9
- drf-spectacular 0.30.0 for OpenAPI

The backend is API-only in this phase. React/Next.js/Electron UI work is a later, separate phase.

### Application boundaries

Each domain module owns its models, migrations, application services, serializers, API views, and tests. Initial module boundaries:

1. clinic installation and configuration
2. identity, users, roles, permissions, sessions, and device trust
3. patients and medical history
4. scheduling and calendar packages
5. clinical treatments and dental chart
6. insurers, contracts, tariffs, referrals, and claims
7. patient finance, payments, installments, and insurer receivables
8. doctors, staff, payroll, and commissions
9. inventory and stock movements
10. working days and operational close
11. documents and protected file storage
12. reporting
13. audit and operational logs
14. backup, restore, and recovery
15. licensing, device binding, and support challenges

### Dependency rules

- API views validate/serialize requests and delegate to application use-cases.
- Application services coordinate domain rules and transaction boundaries.
- Domain code contains deterministic business rules and does not import Django views or transport code.
- Infrastructure owns ORM queries, file storage, cryptography, and external process adapters.
- Cross-module writes go through application services; modules must not create circular imports.
- The database is the source of truth. No desktop/client process receives PostgreSQL credentials.

### Data and transaction rules

- PostgreSQL is the only supported production database. Django uses its built-in psycopg 3 connection pool; pool limits are process-local and must be sized together with the backend worker count.
- When psycopg pooling is enabled, Django `CONN_MAX_AGE` remains `0`; psycopg-pool manages connection lifetime and Django health checks pooled connections on retrieval.
- Use database constraints for uniqueness and referential integrity; application validation is not a substitute.
- Use transaction.atomic() for business operations and select_for_update() or advisory locks for proven concurrency boundaries.
- Sensitive write endpoints must be idempotent and write audit events in the same transaction.
- Store Rial amounts as integer minor units (no binary floating point); use Decimal for rates and percentages.
- Store canonical dates/timestamps in database-native Gregorian types; convert Jalali input/output at the boundary with explicit clinic timezone.
- Store canonical dental tooth identifiers using FDI; display preferences such as Palmer never change persisted identifiers.
- Historical clinical and financial facts are corrected through compensating records, not destructive updates.

### Deployment topology

The same API contract supports:

1. **Standalone:** API and PostgreSQL on the clinic computer.
2. **LAN:** API and PostgreSQL on a Host; desktop clients communicate only with the Host API over authenticated TLS.
3. **Dedicated server:** API and PostgreSQL may run on separate machines in a controlled network.

The PostgreSQL port is never exposed to client machines. Network loss must never be reported as a successful write.

### Quality gates

- PostgreSQL integration tests are required for constraints, row locking, idempotency, and concurrent writes.
- Unit tests cover pure domain calculations and state transitions.
- API tests cover permissions, resource scope, validation, pagination, and projections.
- CI currently runs lint, type checks, Django checks, migration drift checks, and tests on Linux with PostgreSQL service; Windows-specific verification is a separate required release gate.
- No real patient data, secrets, signing keys, databases, or backups are committed.

## Consequences

- A modular monolith is simpler to install and debug than microservices while preserving domain boundaries.
- Django/DRF provides mature ORM, migrations, validation, and API tooling.
- We will not copy the reference Node Host, Electron/SQLite storage, or preview code directly. Validated domain rules and security patterns may be reimplemented after review.
- Exact dependency hashes and the Windows service/packaging approach are separate release-gated tasks.
