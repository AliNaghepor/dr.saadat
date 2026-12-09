# dr.saadat — Backend/API

Backend for the Dr. Saadat clinic management system.

## Architecture

The approved backend is a modular monolith built with Django REST Framework and PostgreSQL. This repository is API-only at this stage; client UI is intentionally not included.

Read these documents for the architecture and database rules:

- `docs/architecture/ADR-001-backend-architecture.md`
- `docs/architecture/ADR-003-postgresql-timeout-and-failure-policy.md`
- `docs/architecture/ADR-004-production-wsgi-runtime.md`
- `docs/architecture/ADR-005-api-versioning-and-compatibility.md`
- `docs/architecture/API_VERSIONING.md`
- `docs/architecture/MODULE_BOUNDARIES.md`
- `docs/architecture/POSTGRESQL_CONNECTION_POOL.md`
- `docs/architecture/DJANGO_MIGRATIONS.md`
- `docs/architecture/ENVIRONMENT_CONFIGURATION.md`
- `docs/architecture/SECRET_MANAGEMENT.md`
- `docs/operations/ENCRYPTED_BACKUP.md`
- `docs/architecture/OPENAPI.md`

## Docker-based local development (recommended on Windows)

The repository includes a reproducible Docker Compose workflow. Docker Desktop supplies Python 3.14.10 and PostgreSQL 18.7, so a host Python virtual environment and local PostgreSQL installation are not required for this workflow.

From PowerShell at the repository root:

    .\scripts\dev-setup.ps1
    .\scripts\dev-up.ps1
    .\scripts\test-backend.ps1
    .\scripts\verify.ps1
    .\scripts\dev-down.ps1

The API listens at http://127.0.0.1:8000. PostgreSQL is available to host tools at 127.0.0.1:5433 and inside Compose at db:5432. Closing PowerShell does not stop detached containers; rerun dev-up.ps1 when Docker Desktop is running again. The database, document and backup volumes survive dev-down.ps1.

The setup script creates a git-ignored .env.docker with independent random Django-signing and backup-encryption keys, leaving any existing .env untouched. The Compose PostgreSQL credential is development-only. Tests use a separate PostgreSQL test database; they do not write to the development database. No migrations are applied automatically. Read docs/development/DOCKER_DEVELOPMENT.md before using this workflow.


## Encrypted backups

The Host can create a portable encrypted PostgreSQL + private-document archive:

    python manage.py create_backup
    python manage.py verify_backup "D:\\ProtectedBackups\\backup.drsb"

For the Docker development environment, the optional scheduled worker is started with:

    docker compose --profile scheduled-backups up -d backup-scheduler

The worker creates a backup immediately, then follows BACKUP_SCHEDULE_INTERVAL_SECONDS (default 86400). Run one worker only per installation. The independent BACKUP_ENCRYPTION_KEY must be provisioned and retained separately; it is never stored in the archive. See docs/operations/ENCRYPTED_BACKUP.md for key, storage, retention, verification and recovery boundaries. Backup verification does not perform a restore; restore acceptance is tracked in DR-09-04.

## Development environment

Pinned baseline:

- Windows 11 x64 for the primary development/target environment
- Python 3.14.10
- Django 5.2.19 LTS
- Django REST Framework 3.18.3
- PostgreSQL 18.7
- Psycopg 3.3.9 with psycopg-pool support
- Waitress 3.0.2 as the initial synchronous WSGI production server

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

For local development only, use Django's development server:

    python manage.py runserver 127.0.0.1:8000

For a production-like local run, use the repository's Waitress launcher:

    python -m dr_saadat.config.waitress --listen=127.0.0.1:8000 --threads=4 dr_saadat.config.wsgi:application

Waitress is the production WSGI server; `runserver` is never used in production. The repository launcher maps Windows Ctrl+Break to Python's graceful interrupt handling before Waitress starts, so the server can close its listeners and worker threads normally. On POSIX, the normal SIGINT/Ctrl+C path is retained. The initial Waitress process uses four request threads and one process, matching the default five-connection process-local PostgreSQL pool with one spare connection. Revisit both values together after load testing. Waitress binds to loopback in the example. A LAN deployment must place it behind a TLS-terminating reverse proxy and restrict direct access to the Waitress listener; Waitress does not provide TLS itself. Wait for the process to exit after a graceful stop; do not force-kill it during normal shutdown.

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
- GET /api/v1/health/ready/ — PostgreSQL and clinic readiness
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
