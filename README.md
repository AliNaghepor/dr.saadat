# dr.saadat — Backend/API

Backend for the Dr. Saadat clinic management system.

## Architecture

The approved backend is a modular monolith built with Django REST Framework and PostgreSQL. This repository is API-only at this stage; client UI is intentionally not included.

Read these documents for the architecture and database rules:

- `docs/architecture/ADR-001-backend-architecture.md`
- `docs/architecture/ADR-003-postgresql-timeout-and-failure-policy.md`
- `docs/architecture/MODULE_BOUNDARIES.md`
- `docs/architecture/POSTGRESQL_CONNECTION_POOL.md`
- `docs/architecture/DJANGO_MIGRATIONS.md`
- `docs/architecture/ENVIRONMENT_CONFIGURATION.md`
- `docs/architecture/SECRET_MANAGEMENT.md`
- `docs/architecture/OPENAPI.md`

## Development environment

Pinned baseline:

- Windows 11 x64 for the primary development/target environment
- Python 3.14.10
- Django 5.2.19 LTS
- Django REST Framework 3.18.3
- PostgreSQL 18.7
- Psycopg 3.3.9 with psycopg-pool support

Install Python 3.14.10 and PostgreSQL 18.7, then from PowerShell:

    py -3.14 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    python -m pip install -e ".[dev]"
    pre-commit install

Set environment variables before running the service. .env.example documents the names; it is not automatically loaded and its signing-key value is an invalid placeholder. Generate a unique signing key rather than copying the example value. Invalid or incomplete configuration fails during Django startup with an actionable `ImproperlyConfigured` error. See `docs/architecture/ENVIRONMENT_CONFIGURATION.md` and `docs/architecture/SECRET_MANAGEMENT.md` for accepted values, provisioning, and rotation rules.

    $env:DJANGO_SECRET_KEY = (python -c "import secrets; print(secrets.token_urlsafe(64))").Trim()
    $env:DATABASE_URL = "postgresql://dr_saadat:YOUR_LOCAL_PASSWORD@127.0.0.1:5432/dr_saadat"
    $env:DJANGO_DEBUG = "0"
    $env:DJANGO_ALLOWED_HOSTS = "127.0.0.1,localhost"
    $env:DB_POOL_MIN_SIZE = "1"
    $env:DB_POOL_MAX_SIZE = "5"
    $env:DB_POOL_TIMEOUT = "10"
    $env:DB_POOL_MAX_LIFETIME = "3600"
    $env:DB_STATEMENT_TIMEOUT_MS = "30000"
    $env:DB_LOCK_TIMEOUT_MS = "5000"
    $env:DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS = "60000"
    python manage.py check
    python manage.py migrate --noinput
    python manage.py runserver 127.0.0.1:8000

The psycopg pool is bounded per backend process. The total possible PostgreSQL connections is approximately `DB_POOL_MAX_SIZE × backend process count`, plus maintenance/admin connections. Size the process count and pool together against PostgreSQL's `max_connections`; do not increase the pool independently.

## Database migrations

Use Django's built-in migration framework. Review the migration plan before applying schema changes; apply migrations once from the designated Host/release process, never automatically from every web worker. Follow the immutable migration, data migration, backup, rollout, and recovery rules in `docs/architecture/DJANGO_MIGRATIONS.md`.

For an existing installation, inspect pending work with:

    python manage.py migrate --plan
    python manage.py showmigrations --plan

After applying a release:

    python manage.py migrate --noinput
    python manage.py migrate --check

Do not edit or delete migrations that have been shared or applied to an installation. Add a new corrective migration instead.

## Initial endpoints

- GET /api/v1/health/live/ — process liveness
- GET /api/v1/health/ready/ — PostgreSQL readiness
- GET /api/schema/ — OpenAPI schema
- GET /api/docs/ — Swagger UI

## Quality checks

Run the local commit hooks after installing the development dependencies:

    pre-commit run --all-files

The hooks run Ruff linting, Ruff formatting validation, and mypy. They are check-only and do not rewrite files.

The complete validation commands are:

    ruff check .
    ruff format --check .
    mypy dr_saadat
    pytest
    python manage.py spectacular --validate --file openapi.yml
    python manage.py check
    python manage.py makemigrations --check --dry-run
    python manage.py migrate --check

CI applies migrations to a disposable PostgreSQL database before running tests. CI uses synthetic test data; never use real patient data in tests or CI.

## Repository workflow

- Work only on task branches such as `feature/CORE-05-environment-config`.
- Open a pull request to main for every task.
- Do not push directly to main after the initial empty-repository bootstrap commit.
- Do not commit secrets, patient data, databases, uploads, logs, or backups.
