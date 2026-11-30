# Django migration policy and operations

- **Status:** Accepted for CORE-04
- **Scope:** Schema and data migrations for the modular Django backend
- **Migration engine:** Django's built-in migration framework, backed by PostgreSQL

## 1. Ownership and layout

Each installed Django app owns its migration history in its own `migrations/` package. The app that owns a model owns schema changes for that model. Cross-app dependencies must be declared in migration `dependencies`; do not rely on migration filename ordering across apps.

Planned domain apps are registered only when their implementation begins. Do not create empty placeholder apps or empty initial migrations. The current project has no clinic-domain models yet; Django's installed framework apps provide the current migration graph.

## 2. Versioning and immutability

- Migration filenames use Django's generated monotonically numbered names (for example, `0001_initial.py`, `0002_add_patient_status.py`). Keep names descriptive and app-local.
- A migration committed to a shared branch or released to any installation is immutable. Never edit, rename, delete, squash, or renumber it.
- Fix an already-applied migration by adding a new migration. If a change has not left a private, unshared branch, it may be amended before publication.
- Every schema change is committed with its migration in the same change. CI must fail on model/migration drift.
- Review generated operations before committing; do not treat `makemigrations` output as automatically safe.

## 3. Schema migration design

- Prefer additive, backward-compatible changes: add nullable/defaulted fields first, deploy code compatible with both shapes, backfill, then enforce constraints or remove obsolete fields in a later release.
- Large table rewrites, column type changes, unique constraints, indexes, and operations that may lock production tables require an explicit impact review and an operational rollout plan.
- Use explicit `default`, `null`, `blank`, and constraint semantics. Avoid permanent model defaults added only to satisfy a one-time migration unless they are actual domain defaults.
- Keep migrations deterministic and self-contained. Do not make network calls, read environment-dependent business data, or invoke application services from migration code.
- Use `atomic = True` (Django's default) unless PostgreSQL operation requirements demand a non-atomic migration; document why and how partial progress is handled.

## 4. Data migrations

- Use `migrations.RunPython` with historical models from the provided `apps` registry. Never import current model classes in a data migration.
- Provide a reverse function when the transformation is genuinely reversible. If it is not reversible, use an explicit irreversible operation and document the consequence and recovery plan.
- Make data migrations idempotent where practical, bounded for large datasets, and safe to resume or operationally recover.
- Do not silently delete or overwrite clinical, financial, audit, or other historical facts. Prefer additive correction records and preserve provenance.
- Do not place patient data or production identifiers in migration source, fixtures, logs, or CI.

## 5. Execution policy

Migrations are a release/deployment operation, not an implicit side effect of importing Django or starting every API worker.

Before applying to a target database:
1. Take and verify a restorable backup according to the deployment backup policy.
2. Confirm the application release and database target; prevent concurrent migration runners.
3. Review `python manage.py migrate --plan` and `python manage.py showmigrations --plan`.
4. Apply from one designated Host/release process with `python manage.py migrate --noinput`.
5. Verify with `python manage.py migrate --check`, health/readiness, and release smoke tests.

For a new installation, provision an empty PostgreSQL database and apply all migrations before serving traffic. For an upgrade, stop or drain incompatible writers, apply the reviewed migration plan once, then start/restore application traffic. Do not run migrations independently on every client or backend worker.

The application must not automatically run `migrate` during web-process startup. This avoids concurrent DDL and makes failures visible to the operator.

## 6. Rollback and recovery

- Prefer a forward corrective migration over reversing a migration that has already been applied to a customer database.
- A reverse migration may be used only after reviewing Django's reverse plan and confirming that it does not destroy or misrepresent clinical, financial, audit, or other historical data.
- Irreversible migrations require a documented recovery plan; database restore is a controlled operational procedure, not an automatic application action.
- Never edit migration history tables manually to make a deployment appear successful. Reconcile actual schema and migration state through a reviewed recovery procedure.

## 7. Required checks

Run these commands against the configured PostgreSQL database:

```powershell
python manage.py makemigrations --check --dry-run
python manage.py migrate --plan
python manage.py showmigrations --plan
python manage.py migrate --noinput
python manage.py migrate --check
pytest -q
```

CI applies migrations to a disposable PostgreSQL service, checks for unapplied migrations, and runs tests that validate migration graph consistency and absence of conflicting leaves. Tests and CI use synthetic data only.
