# Idempotency contract for sensitive commands

- **Status:** Proposed implementation contract for DR-02-07
- **Scope:** Finance and appointment commands first; extend to other externally retried writes after review.

## Problem

A unique business `source_key` prevents a second financial row when a client reuses the same key, but the current API reports a conflict rather than returning the first result. Appointment creation has no request idempotency record, so a client retry with a different available slot can create a second appointment. A unique appointment number and slot constraints do not solve request replay.

## HTTP contract

Sensitive create/command endpoints accept an `Idempotency-Key` request header. Keys are opaque client-generated values, 1–128 printable ASCII characters after trimming; missing keys are rejected on endpoints enrolled in this contract. The key is not a substitute for authorization, business uniqueness, or audit.

The idempotency scope is the authenticated principal + HTTP method + canonical route/command identifier + key. Keys are not shared across users or command types. The server stores a SHA-256 digest of a canonicalized validated request payload, not the raw request body.

For a previously unseen key, the server reserves the scoped key and executes the business command. The idempotency record and business mutation commit in one PostgreSQL transaction.

For a completed key with the same request digest, the server replays the original HTTP status and response body. It must not execute the business command again. Replay must not create another audit event or financial/clinical record.

For a completed key with a different request digest, the server returns HTTP 409 with a stable conflict error. It must not mutate business data.

Concurrent requests with the same scope/key serialize on a database uniqueness boundary. Exactly one executes the command; the others either replay its committed response or receive the same-payload/different-payload behavior above. A failed command rolls back both the business mutation and the idempotency reservation, so a corrected request can retry with a new key.

## Persistence and security requirements

- Use a database unique constraint on (principal, method, command, key); do not rely on an in-process cache or Python lock.
- Store only the key, request digest, completion state, response status/body, timestamps, and a stable command identifier. Do not persist credentials, cookies, CSRF tokens, raw request bodies, or clinical narrative.
- Scope keys to the authenticated user. Anonymous login throttling is outside this command contract.
- Bound response size and key length; reject unsupported content types and malformed keys consistently.
- Retain records for a documented retry window. Expiry cleanup must not delete in-flight records and must not allow a retry within the advertised window to execute twice.
- Audit the business operation once, in the same transaction. Do not audit each replay as a new business event.
- A replay is still subject to current authentication and authorization. Never return a stored response to an unauthenticated or unauthorized caller.

## Initial rollout order

1. Patient payment and other finance writes that currently accept unique `source_key` values: preserve existing business-level uniqueness and add deterministic replay at the API boundary.
2. Appointment creation and rescheduling: add request-level idempotency independent of appointment slot/number constraints.
3. Refunds, expense reversals, cashbox adjustments, treatment commands, and other sensitive writes after endpoint inventory and rollback tests.

## Required PostgreSQL tests

- Sequential same-key/same-payload retry executes once and returns the original response.
- Concurrent same-key/same-payload retry produces one business record and one audit event.
- Same key with a different payload returns 409 and produces no second mutation.
- Different keys remain independent.
- Keys cannot be replayed across users or command types.
- Business validation/exception rolls back the reservation and all business/audit writes.
- Response replay works after a fresh request/client instance.
- Expiry cleanup preserves active reservations and respects the advertised retry window.
- Permission revocation prevents access to a previously stored response.

## Current implementation findings

- Finance ledger, allocation, zero-receipt, expense, reversal, and cashbox records already have unique source-key constraints in their respective models. These reject duplicate persistence but do not by themselves replay the original API response.
- Finance command handlers already translate duplicate source keys to conflict errors.
- Appointment creation uses a locked sequence and business constraints, but has no request idempotency key/result store.
- Existing concurrency tests protect financial balance and reversal invariants; they are not a substitute for same-key HTTP retry tests.

## Acceptance boundary

This document defines the proposed behavior only. It does not claim endpoint enrollment, persistence, replay, retention cleanup, or PostgreSQL concurrency behavior is implemented. Implementation must be delivered separately with migrations, endpoint-level tests, and local PostgreSQL verification.
