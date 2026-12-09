# Docker-based local development

This workflow provides a reproducible Windows-friendly development environment. Docker Desktop supplies the Python 3.14.10 backend runtime and PostgreSQL 18.7; the host does not need a local Python virtual environment or PostgreSQL installation for the documented Docker workflow.

## Prerequisites

- Docker Desktop for Windows, using Linux containers
- Docker Compose v2 (docker compose)
- PowerShell 7 or Windows PowerShell 5.1

## First-time setup

From the repository root:

    .\scripts\dev-setup.ps1
    .\scripts\dev-up.ps1

The setup script creates a local, ignored .env.docker and generates a cryptographically random Django signing key. Existing .env files are never overwritten or used by the Docker Compose service. The compose file supplies a development-only PostgreSQL credential; it is not suitable for production.

The backend is available at http://127.0.0.1:8000. PostgreSQL is exposed only on loopback at 127.0.0.1:5433; inside the Compose network it is available as db:5432.

## Daily commands

    .\scripts\dev-up.ps1
    .\scripts\test-backend.ps1
    .\scripts\verify.ps1
    .\scripts\dev-down.ps1

- dev-up.ps1: build/start API and PostgreSQL in the background.
- test-backend.ps1: run pytest in a disposable backend container, using a distinct PostgreSQL test database. It never targets the development database for test writes.
- verify.ps1: run Ruff, mypy, Django system checks, OpenAPI validation, and migration drift checks in the container.
- dev-down.ps1: stop containers while preserving named data volumes.

Closing PowerShell does not stop detached containers. After restarting Windows or Docker Desktop, run dev-up.ps1 again.

## Data and safety

- PostgreSQL data is stored in a named Docker volume.
- Private document development data is stored in a separate named volume.
- docker compose down preserves volumes.
- docker compose down --volumes permanently deletes local database and document volumes. Do not run it unless you intentionally want to erase local development data.
- The API container does not automatically apply migrations. Review python manage.py migrate --plan before applying schema changes deliberately.
- The development server and credentials are for local development only. Never deploy this Compose configuration to production.
- No real patient information may be placed in development databases, fixtures, logs, or test data.

## Troubleshooting

Inspect service state:

    docker compose ps
    docker compose logs --tail 100 db
    docker compose logs --tail 100 api

Validate Compose interpolation:

    docker compose config --quiet

If the Docker daemon is unavailable, start Docker Desktop and retry. If PostgreSQL is unhealthy, inspect its logs before considering any data-reset operation.


## Optional encrypted backup worker

The development setup script provisions a separate random backup-encryption key in the ignored `.env.docker`. To start the optional scheduled worker:

    docker compose --profile scheduled-backups up -d backup-scheduler
    docker compose logs --tail 100 backup-scheduler

The worker creates its first encrypted archive immediately and then waits for `BACKUP_SCHEDULE_INTERVAL_SECONDS` (default 86,400 seconds). It shares the PostgreSQL, private-document and backup volumes with the API. Start only one worker. The backup volume is local development storage, not an off-host disaster-recovery destination. See `docs/operations/ENCRYPTED_BACKUP.md` before using backup commands or moving the archive/key.

To stop the worker without deleting any data:

    docker compose --profile scheduled-backups stop backup-scheduler
