# FIN-09–12 — Discounts and zero-value receipts

## Scope and business rules

- FIN-09: patient discounts are immutable ledger postings with a required, trimmed reason. A discount requires the dedicated `finance.apply_patient_discount` permission.
- FIN-10: a zero-value receipt is a separate immutable audit record. Cash, card, and net amounts are always exactly zero; a non-empty reason is mandatory.
- FIN-11: a zero-value receipt is not a payment and must never create a receipt/credit ledger entry or change the patient balance.
- FIN-12: a discount is capped at the patient's current positive outstanding balance. The account row is locked inside the posting transaction, and a PostgreSQL trigger repeats the debt-cap and reason checks at the database boundary.

## Design decisions

The owner requirements explicitly require a reason for discounts and zero receipts, and state that a zero receipt must not be treated as real money received. No numeric discount percentage/amount policy or per-role approval threshold has been finalized. Therefore this batch uses the existing positive outstanding debt as the enforceable upper bound and does not invent an arbitrary percentage cap. More restrictive approval limits can be added once the clinic policy is approved.

A zero receipt is deliberately modeled outside `PatientLedgerEntry`: the ledger rejects zero-amount postings, and recording a zero receipt as a receipt/credit would incorrectly manufacture patient credit. `PatientZeroReceipt` records the event and audit metadata only.

## Permissions

- `finance.apply_patient_discount`
- `finance.create_zero_receipt`
- `finance.view_zero_receipt`

Corresponding identity permission codes are registered by migration. The application services enforce authentication and permission checks; database constraints/triggers protect the financial invariants and append-only history.

## Regression coverage

Tests cover required reasons, permission denial, exact-debt discount, rejection of discount beyond debt, database-level rejection of invalid discounts, all-zero cash/card/net amounts, no ledger or balance side effects for zero receipts, source-key idempotency, and immutable zero-receipt history.

## Boundaries

This batch does not add payment destination/cashbox/POS models (FIN-04/FIN-15), discount approval thresholds, treatment-level discount calculations, or a full receipt numbering/printing API. Those require the treatment workflow and cashbox model.
