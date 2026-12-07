# SEC-13 — Audit event foundation

## Scope

This increment provides a shared append-only audit event store and a permission-protected read API. It records authentication outcomes and identity-administration changes, and supplies the common writer contract for sensitive application workflows.

## Event contract

Each event stores a UUID, optional actor, clinic profile identifier, stable action code, module, optional resource type/id, timestamp, before/after JSON snapshots, description, outcome, and validated request/correlation ID. The clinic identifier is resolved through the clinic application's reference contract for the single-clinic installation; callers may pass an explicit trusted clinic identifier when a workflow has already resolved its clinic context.

Credentials, session cookies, CSRF tokens, raw request bodies, national identifiers, phone numbers, addresses, diagnoses, medical history, allergies, medication details, and document/file contents must not be copied into audit events. The shared writer redacts known sensitive keys recursively, bounds snapshot depth/size, and truncates free-text fields. Callers remain responsible for supplying minimal allowlisted business snapshots rather than whole model instances or request payloads.

## Integrity and access

PostgreSQL rejects row updates and deletes through a database trigger. The API exposes read-only paginated results at /api/v1/admin/audit/events/; access requires the existing audit.read permission. Supported filters are user ID, ISO-8601 time bounds, action, module, record type, and record ID. The read serializer includes clinic scope and does not expose a write path.

## Request correlation

The existing RequestIDMiddleware accepts only canonical UUIDv4 request IDs, replaces malformed values, stores the value on the request, and returns it in the X-Request-ID response header. The audit writer persists only a valid UUIDv4 value from that request context.

## Observed event coverage

The repository currently contains audit-writer call sites across identity, patients, appointments, treatments, insurance, finance, inventory, workdays, workforce, documents, and organizations, in addition to the shared audit API and writer. Identity coverage includes authentication outcomes and account/role administration. Business-module call-site presence is not, by itself, proof that every sensitive mutation is covered or that every snapshot and transaction boundary is correct; each workflow still requires behavior-level review and tests.

## Known gaps and follow-up

- Inventory application commands currently call the writer without forwarding the originating HTTP request, so those events do not retain the request/correlation ID. Pass a minimal request context into these commands in a follow-up increment.
- The shared redaction list is key-based. Callers must continue to provide minimal allowlisted snapshots; newly introduced PHI fields must be added to the redaction policy and covered by tests. Medication, medications, medication details, dosage, dose, and prescription keys are explicitly redacted.
- Review transaction boundaries and actor/clinic/request context for each business workflow; verify failed mutations do not leave success events and successful mutations do not commit without their audit event.
- Retention/export policy and security-event alerting remain separate follow-up work.
