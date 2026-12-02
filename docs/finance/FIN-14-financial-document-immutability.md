# FIN-14 — Prevent deletion or mutation of posted financial documents

## Existing protection

The finance migrations already install PostgreSQL BEFORE UPDATE OR DELETE triggers for:

- Patient ledger entries and allocations.
- Zero-value receipts.
- Installment plan identities, revisions, schedule rows, and installment-payment mappings.

The corresponding Django models also reject updates/deletes through their instance methods. The patient account balance is intentionally mutable because it is a rebuildable projection, not a posted document.

## This task

Adds one integration regression test that creates a valid example of every append-only finance record and attempts direct database UPDATE and DELETE operations. UPDATE uses queryset.update(); DELETE uses parameterized raw SQL to bypass Django's deletion collector and prove that the PostgreSQL trigger itself rejects the mutation. Each operation is isolated in its own transaction so a trigger error cannot contaminate the next assertion.

## Acceptance

- Every posted document table rejects direct UPDATE.
- Every posted document table rejects direct DELETE.
- Failed mutations leave the original records present.
- The mutable patient-account projection is not incorrectly treated as an immutable source document.

The test uses synthetic records and pytest's isolated PostgreSQL test database only. No clinic database is migrated or modified.
