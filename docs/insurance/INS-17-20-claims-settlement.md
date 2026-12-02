# INS-17–20 — Insurance claims, review, and receipt allocation

## Scope and boundaries

This batch implements insurer-facing claims and receipt allocation. It does not create patient payments, patient debt, clinic revenue, provider commission, or a general financial ledger. All claim and receipt amounts are whole Rial integers; no Rial/Toman conversion is performed.

A claim batch belongs to one insurer and contains completed treatment items from submitted referrals. Each treatment item can be submitted only once. The batch stores a service snapshot so later tariff or treatment edits cannot rewrite the submitted claim.

Insurance-only (Mode D) treatment items are claimable only for their actual insurance_share. Their patient share remains zero and the separately recorded waiver is not added to the claim amount.

## API

- GET /api/v1/insurance/claims/batches/
- POST /api/v1/insurance/claims/batches/
  - Body: insurer_id, referral_ids, optional note.
  - Creates and submits a numbered batch (IC-00000001 sequence), recording submitter and timestamp.
  - All referrals must belong to the insurer and already be submitted.
  - Only completed treatment items with a positive whole-Rial insurer share are included.
- GET /api/v1/insurance/claims/batches/{batch_id}/
- POST /api/v1/insurance/claims/batches/{batch_id}/review/
  - Body: decisions[] with claim_line_id, approved_amount_rial, rejected_amount_rial, optional rejection_reason and note.
  - Approved plus rejected must equal the submitted claim amount. Any rejected amount requires a reason.
  - Each line is reviewed once; decisions are append-only.
- GET /api/v1/insurance/receipts/
- POST /api/v1/insurance/receipts/
  - Body: insurer, receipt number/date/amount, optional reference/note, and one or more claim-line allocations.
  - One insurer receipt can be allocated across several claims. A claim can receive multiple partial receipts.
  - Allocations cannot exceed the receipt amount or the outstanding approved amount for a claim line.

## Permissions

- insurance.claims.read
- insurance.claims.create
- insurance.claims.review
- insurance.receipts.read
- insurance.receipts.create

All endpoints that expose patient-linked claim details also require patients.read.

## Integrity and concurrency

- Batch numbers are allocated under a locked singleton sequence row.
- Referrals and treatment items are locked while creating a batch.
- A unique treatment-item reference prevents duplicate submissions across batches.
- Claim lines retain claimed, approved, rejected, and received amounts separately.
- Claim review records and receipt allocations are append-only records; there are no update/delete endpoints.
- Receipt creation locks affected claim lines before checking outstanding approved amounts and applying allocations.
- Database checks prevent approved/rejected/received amounts from exceeding the claimed/approved amounts; application transactions enforce cross-row receipt totals.

## INS-14 audit

The current main tree has no print, export, or reporting bounded context/endpoints. Treatment API visibility filters already hide Mode D from users without treatments.insurance_only.read, but that is not proof of print/export/report confidentiality. INS-14 remains a release gate until those output paths exist and can be tested end-to-end. Do not mark INS-14 complete based only on the current API filters.

## Validation status

Code, migration, API serializers/views, and regression tests are included in the feature branch. Local validation by the project owner is pending. No database migration has been executed, no CI was triggered, and no merge has been performed.
