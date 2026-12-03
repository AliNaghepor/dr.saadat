# Application module registry

The backend is organized as bounded-context Django apps. Each app owns its models, migrations, use-cases, API contracts, and tests. The canonical ownership/dependency rules are in [MODULE_BOUNDARIES.md](../../docs/architecture/MODULE_BOUNDARIES.md).

Planned modules, created only when their implementation phase begins:

- clinic
- identity
- patients
- scheduling
- clinical
- insurance
- finance
- workforce
- inventory
- workday
- documents
- reporting
- audit
- backup
- licensing

Every module follows:

- `domain/` — framework-independent entities, value objects, policies, and domain events
- `application/` — use-cases, orchestration, transaction boundaries, and ports
- `infrastructure/` — ORM repositories and external adapters
- `api/` — DRF serializers, permissions, views, and routes
- `tests/` — domain, application, API, and PostgreSQL integration tests

Empty placeholder apps are intentionally not registered in Django. This keeps the installed app registry small and prevents premature schema/migration ownership.
