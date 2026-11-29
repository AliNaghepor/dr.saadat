# PostgreSQL connection pool policy

- **Status:** Implemented baseline; production sizing remains deployment-specific
- **Date:** 2026-11-29
- **Applies to:** Django 5.2, psycopg 3.3, PostgreSQL 18

## Connection ownership

- PostgreSQL is the only supported application database.
- Only the backend process receives database credentials. Desktop/LAN clients call the backend API and never connect to PostgreSQL.
- Django's PostgreSQL backend uses psycopg 3 with psycopg-pool support.
- Django's built-in psycopg pool is used; PgBouncer is not introduced in this phase.
- `CONN_MAX_AGE` must remain `0` when Django's psycopg pool is enabled. Pool lifetime is controlled by psycopg-pool options.
- `CONN_HEALTH_CHECKS=True` enables health checks when a pooled connection is retrieved.

## Environment configuration

| Variable | Default | Meaning |
|---|---:|---|
| `DB_POOL_MIN_SIZE` | 1 | Minimum warm connections in each process pool |
| `DB_POOL_MAX_SIZE` | 5 | Maximum connections in each process pool |
| `DB_POOL_TIMEOUT` | 10 seconds | Maximum wait for a free connection |
| `DB_POOL_MAX_LIFETIME` | 3600 seconds | Maximum lifetime before a connection is replaced |

All values are parsed and validated at startup. The minimum may be zero; maximum, timeout, and lifetime must be positive; maximum cannot be lower than minimum. Arbitrary URL query parameters cannot override pool sizing.

The PostgreSQL connection timeout defaults to 5 seconds and can be overridden with the standard PostgreSQL `connect_timeout` URL option.

## Capacity planning

Django maintains a separate pool for each database alias in each application process. Therefore the application-side upper bound is:

`DB_POOL_MAX_SIZE × backend process count`

Reserve additional PostgreSQL connections for migrations, backups, monitoring, administration, and any future workers. Do not set the pool maximum without considering the process count and PostgreSQL `max_connections`.

Initial conservative defaults are 1 minimum and 5 maximum connections per process. These are engineering defaults, not a claim that five connections are optimal for every clinic. Load tests and the deployment's worker count must inform production tuning.

## Failure behavior

- Pool exhaustion waits up to `DB_POOL_TIMEOUT`; the request must fail visibly if no connection becomes available.
- PostgreSQL connect timeout is 5 seconds by default.
- Readiness checks execute a real `SELECT 1` through the configured pool.
- Database errors must not be reported as successful writes.
- Retry policy for business writes is a separate task; do not blindly retry non-idempotent transactions.
- The pool is process-local. It does not coordinate capacity across multiple backend processes or machines.

## Verification

- Unit tests validate URL parsing, PostgreSQL-only enforcement, pool bounds, integer parsing, and invalid configurations.
- PostgreSQL-backed CI exercises a real connection through the pool using the readiness endpoint.
- Before production, run concurrency/load tests with the actual number of backend processes and measure active/idle PostgreSQL connections.
