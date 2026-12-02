# FIN-17 — Concurrent discount and payment-allocation safety

## Scope

Prove that row-level account locking serializes two simultaneous operations against the same patient account.

## Regression scenarios

1. Two concurrent discounts of 700 Rial against 1,000 Rial debt: exactly one succeeds; the other is rejected; the resulting debt is 300 Rial.
2. Two concurrent 700 Rial allocations against one 1,000 Rial obligation: exactly one succeeds; the other is rejected; the obligation is never over-settled and the ledger balance is unchanged by allocation.

## Test requirements

- PostgreSQL transaction tests, not SQLite approximations.
- Separate database connections per worker.
- A synchronization barrier so both operations contend at the same time.
- Assert persisted ledger/allocation totals after both workers finish.

These tests run only against pytest's isolated test database.
