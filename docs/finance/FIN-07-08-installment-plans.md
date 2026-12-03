# FIN-07 / FIN-08 — Patient installment plans

## Scope

This change adds a revisioned installment schedule over an existing patient obligation. It does not create a second receivable or alter the patient ledger balance.

## Rules

- A plan references exactly one positive patient obligation and the same patient account.
- A plan has one or more immutable revisions. Revision 1 creates the original schedule; every later change creates a new revision with an actor and a mandatory reason.
- A non-zero down payment must already exist as a ledger allocation against the exact obligation. The schedule never creates a receipt or a ledger movement.
- The installment principal is the obligation amount less the recorded down payment.
- The principal is split into whole Rial amounts. Any remainder is distributed one Rial at a time to the earliest installments; the installment sum must equal the principal exactly.
- Due dates must be calendar dates in strictly increasing order. The schedule supports at most 120 installments.
- Every installment has a stable ID within its revision, a sequence, an amount, and a due date.
- Payments are mapped from existing ledger allocations. The mapping is append-only, cannot exceed the source allocation, and cannot exceed the installment's remaining amount.
- Installment payment status is derived: unpaid, partial, paid, or overdue. A payment mapping does not post another ledger entry or change the balance projection.
- Revising a plan preserves the total already-paid amount as carried paid value in the new revision. Previous revisions and their payment mappings remain available for audit.
- Creation, revision, and payment mapping require the corresponding Django permissions: `finance.create_installment_plan`, `finance.revise_installment_plan`, and `finance.allocate_installment_payment`.

## Boundaries / follow-up

- This is the domain and application foundation; HTTP endpoints and read/report APIs are separate work.
- Cashbox, POS, and destination-account metadata remain deferred to FIN-15. The plan only consumes already-recorded ledger allocations.
- The source repository's PostgreSQL Host preview does not implement a complete installment module; this design follows the owner requirements in section 29 and reuses the destination's append-only ledger/allocation invariants rather than copying the legacy implementation.
- No production database was migrated. The new Django migration is applied only by the isolated test database during pytest.
