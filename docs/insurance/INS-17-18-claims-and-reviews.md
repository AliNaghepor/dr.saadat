# INS-17 / INS-18 — Claim batches and insurer reviews

## Scope

The insurance module owns insurer claim submission envelopes, immutable claim snapshots, and append-only review events. This package does not create finance ledger entries, insurer receipts, or commission postings; those belong to later finance/workforce workflows.

## Submission

- A batch belongs to exactly one active insurer and has a server-generated per-insurer number (`CLM-000001`), a submission date, creator, notes, and client idempotency key.
- The batch request contains treatment item IDs. The clinical module exposes a locked read contract; insurance does not import clinical ORM models.
- Every item must be completed, have a positive insurer share, reference a submitted referral belonging to the selected insurer and same patient, and not have been claimed before.
- The whole batch is atomic. One invalid item or duplicate rolls back the batch and all claim rows.
- A claim snapshots patient/session identifiers, referral number, actual treatment code/name/price, selected insurer-tariff service snapshot (including Mode C alternative when present), tooth FDI codes and surfaces, Mode D flag, and insurer share at submission. Future clinical edits or tariff changes do not rewrite the claim.
- The claimed amount is exactly `insurance_share`. The Mode D waiver is never included.

## Review

- Reviews are append-only events with reviewer, sequence, timestamp, accepted amount, rejected amount, and mandatory reason.
- Multiple partial reviews are allowed. The sum of accepted and rejected amounts across all reviews cannot exceed the claim amount.
- The claim row is locked while a review is recorded; aggregate accepted/rejected totals and status update in the same transaction.
- No update/delete endpoint is exposed for review history.

## API

- `GET/POST /api/v1/insurance/claims/batches/`
- `GET /api/v1/insurance/claims/batches/{batch_id}/`
- `GET/POST /api/v1/insurance/claims/{claim_id}/reviews/`

All endpoints require authentication, the dedicated insurance permission, and `patients.read` for patient-linked data. Creating a batch/review also requires `insurance.claims.read` so the response cannot disclose records to a write-only principal.

## Deferred boundaries

INS-19/20 will add insurer receipts and partial settlement allocation. This package deliberately does not alter referral capacity, treatment history, patient liability, revenue, ledger, or payroll.
