# ADR-003: PostgreSQL timeout and transient connection failure policy

- **Status:** Accepted
- **Date:** 2026-12-05
- **Scope:** Django API processes and their PostgreSQL connections

## Context

The backend uses Django's built-in psycopg 3 connection pool. Pool acquisition and connection establishment already have finite timeouts, but SQL execution, lock acquisition, and idle transactions also need explicit bounds. A connection failure can occur after a business command has reached PostgreSQL, so replaying a write may duplicate or obscure a committed operation.

## Decisions

1. **Bound database work by default.** Each application connection receives PostgreSQL startup options for:
   - `statement_timeout=30000ms`
   - `lock_timeout=5000ms`
   - `idle_in_transaction_session_timeout=60000ms`

   Operators may override these values with `DB_STATEMENT_TIMEOUT_MS`, `DB_LOCK_TIMEOUT_MS`, and `DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS`. Values are non-negative integers; zero disables that specific timeout. Values are validated before Django starts.

2. **Preserve connection-level bounds.** PostgreSQL `connect_timeout` remains 5 seconds by default, and pool acquisition remains bounded by `DB_POOL_TIMEOUT` (10 seconds by default). Pool capacity and lifetime remain controlled by the existing dedicated settings.

3. **Do not replay application operations automatically.** The API does not retry SQL statements, transactions, or business commands after a database error. An `OperationalError` or `InterfaceError` is surfaced as a generic HTTP 503 response with the request ID; driver details are not returned to the caller. A client may retry only when the endpoint has an explicit idempotency contract/key. After an ambiguous write failure without such a contract, the caller must reconcile the operation before submitting again.

4. **Delegate connection replacement to psycopg-pool.** The pool may recover and replace broken connections according to its own lifecycle. This is connection maintenance and must not be confused with replaying a request or transaction.

5. **Maintenance processes may use reviewed overrides.** A separately controlled migration/maintenance process may set individual PostgreSQL timeouts to zero when a documented operation requires a longer bound. Web workers retain the normal bounded defaults.

## Consequences

- Long-running reports, migrations, or maintenance operations may require an explicit process-specific timeout override.
- A 503 indicates that the API could not reliably complete the database operation; it does not prove that a write rolled back. Callers must honor endpoint idempotency guarantees.
- Pool sizing still requires deployment-specific load and worker-count measurements.
- PostgreSQL integration tests verify that configured timeouts are active in an actual database session.
