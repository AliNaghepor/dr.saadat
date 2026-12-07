# Command Idempotency

## Appointment creation

The appointment creation endpoint accepts an optional `Idempotency-Key` request
header (1–128 visible ASCII characters). Clients should generate a fresh random
key for each intended booking and reuse that key unchanged for every retry.

The key is scoped to the authenticated actor. The server hashes the validated
request payload using canonical JSON and stores the key and hash on the created
appointment in the same database transaction as the booking and its history.

- Same actor, same key, same validated payload: return the original appointment
  with HTTP 201 and `Idempotency-Replayed: true`; no second appointment,
  history row, or audit event is created.
- Same actor, same key, different validated payload: return HTTP 409; no new
  booking is created.
- First successful request with a key: return HTTP 201 and
  `Idempotency-Replayed: false`.
- Requests without the header retain legacy behavior for backward
  compatibility. New and updated clients should always send the header.

Requests for one actor are serialized while the key is checked and the booking
is created. A conditional database unique constraint on actor and non-empty key
is the final duplicate guard.

## Finance source keys

Patient ledger posting, refund, zero-receipt, and allocation commands already
accept domain-level `source_key` values and enforce duplicate-source rejection
with database uniqueness checks. Reusing a source key cannot post a second
financial entry. These commands return a conflict on duplicate source rather
than replaying a prior HTTP response. Callers must persist and reuse the same
source key for retries.

## Current boundary

This task adds HTTP response replay for appointment creation and documents the
existing finance source-key contract. Idempotent replay for appointment update,
cancel, link-patient, and reschedule operations, and a shared response-replay
contract for finance endpoints, require separate endpoint-specific work; they
must not be inferred from this document.
