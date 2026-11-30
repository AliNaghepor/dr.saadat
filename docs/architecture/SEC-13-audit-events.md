# SEC-13 — Audit event foundation

## Scope

This increment introduces an append-only audit event store and a permission-protected read API. It records authentication outcomes and identity-administration changes. It is the shared audit foundation for future patient, appointment, clinical, financial, backup, and migration workflows.

## Event contract

Each event stores a UUID, optional actor, stable action code, module, optional record type/id, timestamp, before/after JSON snapshots, description, outcome, and request ID. Credentials, session cookies, CSRF tokens, and raw request bodies are never copied into audit events.

## Integrity and access

PostgreSQL rejects row updates and deletes through a database trigger. The API exposes read-only paginated results at /api/v1/admin/audit/events/; access requires the existing audit.read permission. Supported filters are user ID, ISO-8601 time bounds, action, module, record type, and record ID.

## Initial event coverage

- Successful and failed login
- Logout
- User creation and profile-name update
- Account lock, unlock, activation, and deactivation
- Administrator password reset (without recording password material)
- User-role assignment
- Role creation and permission changes

## Login throttling

Login attempts are limited using HMAC-derived bucket identifiers, so raw usernames and source IP addresses are not stored. The account/IP bucket allows five failures in 15 minutes; the source-IP bucket allows 20 failures in 15 minutes. A newly locked bucket emits one audit event and returns HTTP 429 with Retry-After for 15 minutes on subsequent attempts without generating an audit row for every blocked request. A successful login clears both matching buckets.

## Remaining work

Future module commands must call the shared audit writer inside the same transaction as the business mutation. Additional work includes audit coverage for patient/clinical/financial operations, retention and export policy, and security-event alerting.
