# Environment configuration policy

## Scope

Django settings are configured exclusively from process environment variables. The application does not load `.env` files itself; `.env.example` is documentation for operators and local developers. Deployment tooling or the service manager is responsible for injecting environment values before the Django process starts.

Configuration is parsed while Django settings are imported. Missing or malformed required values raise `django.core.exceptions.ImproperlyConfigured` and prevent the application from starting with a partially valid configuration. Error messages identify the variable or field but must never include credential values or the complete database URL.

## Supported variables

| Variable | Default | Validation / meaning |
|---|---|---|
| `DJANGO_SECRET_KEY` | none | Required; validated for length, printable ASCII format, placeholder values, whitespace/comma and trivial low-diversity values. Generate and provision it per installation; see `SECRET_MANAGEMENT.md`. |
| `DJANGO_SECRET_KEY_FALLBACKS` | empty | Optional comma-separated previous signing keys for a planned rotation; each key is validated and must be unique and different from the current key. |
| `DJANGO_DEBUG` | `0` | Strict boolean: `1/0`, `true/false`, `yes/no`, or `on/off` (case-insensitive). Any other value is rejected. |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma-separated host names; empty entries, URLs, and whitespace are rejected. Duplicates are removed. `*` is allowed only when DEBUG is enabled. |
| `DATABASE_URL` | none | Required PostgreSQL URL (`postgres://` or `postgresql://`) with a host and exactly one database name. Malformed ports, out-of-range ports, fragments, and invalid `connect_timeout` are rejected. |
| `DB_POOL_MIN_SIZE` | `1` | Integer greater than or equal to zero. |
| `DB_POOL_MAX_SIZE` | `5` | Positive integer and greater than or equal to the minimum pool size. |
| `DB_POOL_TIMEOUT` | `10` | Positive integer seconds. |
| `DB_POOL_MAX_LIFETIME` | `3600` | Positive integer seconds. |
| `DB_STATEMENT_TIMEOUT_MS` | `30000` | Non-negative integer milliseconds for PostgreSQL statement timeout; zero disables it. |
| `DB_LOCK_TIMEOUT_MS` | `5000` | Non-negative integer milliseconds for PostgreSQL lock acquisition timeout; zero disables it. |
| `DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS` | `60000` | Non-negative integer milliseconds before PostgreSQL terminates an idle-in-transaction session; zero disables it. |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | empty | Optional comma-separated plain origins; production requires HTTPS, while HTTP is accepted only with DEBUG enabled. Paths, credentials, query strings, fragments, invalid ports, and empty entries are rejected. Keep empty for same-origin clients. |
| `DJANGO_SECURE_SSL_REDIRECT` | `1` when DEBUG is false, otherwise `0` | Strict boolean controlling Django's HTTP-to-HTTPS redirect. Disable only when TLS termination is enforced by a trusted upstream boundary. |
| `DJANGO_SECURE_HSTS_SECONDS` | `31536000` when DEBUG is false, otherwise `0` | Non-negative integer. HSTS is sent only on HTTPS responses. |
| `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` | `0` | Strict boolean; opt in only when every subdomain is HTTPS-capable. |
| `DJANGO_SECURE_HSTS_PRELOAD` | `0` | Strict boolean; opt in only after deliberate preload review. |
| `BACKUP_ENCRYPTION_KEY` | empty | Required only when creating or verifying backups; URL-safe Base64 for exactly 32 random bytes. Must be stored separately from `DJANGO_SECRET_KEY` in the protected Host secret mechanism. |
| `BACKUP_STORAGE_ROOT` | sibling `dr-saadat-data/backups` directory | Absolute path outside the application tree, separate from document storage and preferably on a different physical/off-host destination. |
| `BACKUP_RETENTION_COUNT` | `14` | Positive integer; retain this many newest successful encrypted archives. |
| `BACKUP_DUMP_TIMEOUT_SECONDS` | `7200` | Positive integer timeout for the PostgreSQL dump process. |
| `BACKUP_SCHEDULE_INTERVAL_SECONDS` | `86400` | Positive integer seconds between successful scheduled backups; scheduler refuses intervals below 60 seconds and retries failures within five minutes. |
| `BACKUP_PG_DUMP_PATH` | `pg_dump` | Executable name or absolute path to a PostgreSQL 18-compatible client binary. |

PostgreSQL connection pooling is process-local. Capacity planning must account for `DB_POOL_MAX_SIZE × backend process count`, in addition to administrative and maintenance connections. Pool values are controlled by their dedicated environment variables; a `pool` query parameter in `DATABASE_URL` cannot override them. `connect_timeout` defaults to 5 seconds and, when supplied in the URL query, must be a positive integer. PostgreSQL statement, lock, and idle-in-transaction timeouts are applied through libpq startup options and are controlled by the three `DB_*_TIMEOUT_MS` variables above. Invalid or negative values fail startup. Zero disables an individual timeout.

## Startup and deployment rules

- Set environment values in the service manager, container runtime, or deployment secret store before starting Django.
- Never commit `.env`, credentials, production secret values, or real database URLs.
- Do not print or log `DATABASE_URL`, `DJANGO_SECRET_KEY`, or their parsed credentials.
- Use explicit production host names. A wildcard host is rejected when DEBUG is false.
- Keep DEBUG disabled outside local development.
- Run `python manage.py check` in the deployment validation stage; settings validation occurs before the check can complete.
- Configuration changes require a process restart; do not mutate global settings at request time.

## Local PowerShell example

Generate a fresh key for the current PowerShell process; this does not write the value to a file:

```powershell
$env:DJANGO_SECRET_KEY = (python -c "import secrets; print(secrets.token_urlsafe(64))").Trim()
$env:DJANGO_DEBUG = "0"
$env:DJANGO_ALLOWED_HOSTS = "127.0.0.1,localhost"
$env:DATABASE_URL = "postgresql://clinic_user:YOUR_PASSWORD@127.0.0.1:5432/clinic_db"
$env:DB_POOL_MIN_SIZE = "1"
$env:DB_POOL_MAX_SIZE = "5"
$env:DB_POOL_TIMEOUT = "10"
$env:DB_POOL_MAX_LIFETIME = "3600"
$env:DB_STATEMENT_TIMEOUT_MS = "30000"
$env:DB_LOCK_TIMEOUT_MS = "5000"
$env:DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS = "60000"
python manage.py check
```

Secret generation, provisioning, fallback-key rotation, and incident handling are defined in `docs/architecture/SECRET_MANAGEMENT.md`. This document defines the environment interface and fail-fast validation behavior.
