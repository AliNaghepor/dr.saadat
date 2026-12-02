# FIN-05–06 — Patient payment allocation

## Scope

This batch verifies the allocation cardinalities supported by the patient ledger core:

- FIN-05: one receipt/credit may be split across multiple patient obligations.
- FIN-06: multiple receipts/credits may settle one patient obligation, including partial payments.

## Domain rules

- A receipt or patient-credit ledger entry is the allocation source.
- An obligation ledger entry is the allocation target.
- Both entries must belong to the same patient account.
- The source must be a `receipt` or `credit`; the target must be an `obligation`.
- The sum allocated from a source cannot exceed its original amount.
- The sum allocated to a target cannot exceed its original amount.
- Every allocation is an immutable settlement relationship. It does not create another ledger posting and must not change the patient balance projection.
- Allocation operations serialize on the patient account row before locking the ledger entries. PostgreSQL also validates the relationship and remaining capacities in a trigger.

## Regression coverage

The finance ledger test suite now explicitly covers both allocation directions:

1. One 6,000 Rial receipt is split into 3,000 Rial allocations against each of two separate obligations.
2. Two receipts of 2,500 and 4,500 Rial are allocated to one 7,000 Rial obligation.

Both scenarios assert that the allocation totals reconcile and that the balance projection remains unchanged by allocation itself. Existing tests continue to cover partial allocation, over-allocation rejection, cross-entry validation, append-only enforcement, and source-key idempotency.

## Boundaries and dependencies

This batch does not add payment capture APIs or cashbox/bank-account destinations. FIN-04 requires a durable destination model and should be coordinated with FIN-15 (cashbox, POS terminal, and expense accounts) rather than inventing a temporary free-text destination. Payment capture and allocation APIs remain separate follow-up work.

No schema migration is required for FIN-05–06.
