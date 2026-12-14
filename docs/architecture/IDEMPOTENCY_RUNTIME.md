# Idempotency runtime rollout

- **Status:** Runtime foundation and initial endpoint enrollment; local PostgreSQL verification required.
- **Header:** `Idempotency-Key`, 1–128 printable ASCII characters.
- **Scope:** authenticated user + HTTP method + stable command identifier + normalized route arguments + key.
- **Payload binding:** SHA-256 digest of canonicalized parsed JSON request data. The raw body and credentials are not stored.
- **Atomicity:** reservation, command handler, audit writes, and completed response are in one PostgreSQL transaction. A command exception rolls back the reservation with its business writes.
- **Replay:** a completed same-key/same-payload request returns the stored status and JSON body with `Idempotency-Replayed: true`; the original response has `Idempotency-Replayed: false`.
- **Conflict:** reuse of a key with a different payload returns HTTP 409 and does not execute the command.
- **Authorization:** DRF authentication and endpoint permission checks run before the command handler, including replay.
- **Compatibility rollout:** the header is currently optional. Requests without it preserve the existing endpoint behavior so deployed clients are not broken before frontend migration. Do not treat this compatibility stage as full production enforcement.
- **Retention:** records are retained indefinitely in this first cut. No automatic cleanup is enabled because deleting a key too early could permit a duplicate financial or clinical operation. A bounded retry window and safe cleanup policy require an explicit operational decision.
- **Initial enrollment:** all POST commands in the appointments API views (create, cancel, patient linking, and reschedule) and finance API views (payment-channel create/deactivate, patient payment, cashbox adjustment, expense create, and expense reversal).
- **Not enrolled yet:** treatment commands and any patient-credit refund write endpoint if/when one is exposed; no such refund endpoint was found in the inspected finance API.
- **Validation required:** PostgreSQL tests for sequential and concurrent same-key retries, different payload conflict, user/command isolation, rollback, replay after fresh client, and permission revocation. No local test or CI result is claimed.
