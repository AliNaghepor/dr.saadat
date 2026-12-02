# FIN-01–03 — Patient ledger core

## Source analysis and owner-approved rules

The reference repository's financial analysis and workflow trace describe a hybrid model: immutable financial postings are authoritative, while patient balances are transactionally maintained projections that must be rebuildable and reconcilable. The signed balance convention is:

- Positive balance: the patient owes the clinic.
- Zero balance: settled.
- Negative balance: patient credit.

All values are whole Rial integers. No implicit Rial/Toman conversion is permitted.

## Implemented foundation

- `PatientAccount` is a one-to-one patient projection with signed `balance_rial`.
- `PatientLedgerEntry` is append-only and distinguishes patient obligations, receipts, discounts/write-offs, and patient credits.
- The service derives the signed balance delta from the entry type; callers cannot choose a contradictory delta.
- `source_key` is a unique optional idempotency key.
- `PatientLedgerAllocation` separately links an existing receipt/credit to an obligation. Allocation does not post a second balance movement.
- Transactional services lock the patient account before posting or allocating.
- The account projection can be rebuilt from immutable ledger entries.
- Model guards and PostgreSQL triggers reject update/delete operations on ledger entries and allocations.

## Boundaries

This batch does not yet create patient payment APIs, cash/card registers, discounts UI, installment plans, insurer receivables, clinic revenue, or doctor commission. Insurance receipts remain insurer-side records and are not posted to patient accounts. Mode D's franchise and cap overflow must never be posted as patient debt, discount, credit, revenue, or commission. Those integrations require their own explicit tasks and tests.

## Validation

Migration creation is part of the source change only. Apply migrations only to the isolated test database during pytest; do not run migrations against a clinic/production database.
