# FIN-13 — Refunds limited to available patient credit

## Owner-approved business rule

A refund is allowed only from a patient's positive credit (the clinic owes the patient). The signed account balance convention is unchanged:

- Positive balance: patient owes the clinic; refund is forbidden.
- Zero balance: no debt and no credit; refund is forbidden.
- Negative balance: the absolute value is the maximum refundable credit.

Examples:

- 10,000,000 Rial obligation and 6,000,000 Rial receipt leaves 4,000,000 Rial debt; no refund is allowed.
- 10,000,000 Rial obligation and 12,000,000 Rial receipt leaves 2,000,000 Rial credit; at most 2,000,000 Rial may be refunded.
- After allocating the receipt to obligations, only the remaining account credit may be refunded.
- If a treatment/service was recorded incorrectly, it must first be corrected or voided through its own authorized treatment workflow. A refund never edits or reverses a treatment or settled allocation.

## Implementation

- Add the immutable `refund` ledger entry type with a positive balance delta, moving the account toward zero.
- Require the existing `payments.refund` permission, a non-empty reason, and a positive whole-Rial amount.
- Lock the patient account and cap the refund by the current negative balance in one transaction.
- Add a PostgreSQL trigger that locks the account, reconciles the cached balance against the authoritative ledger, and repeats the available-credit and reason checks at the database boundary.
- Keep source-key idempotency and append-only ledger protections.
- No allocation reversal, debt cancellation, treatment correction, cashbox, POS, or payout-destination workflow is introduced by this task.

## Acceptance criteria

- Debt/zero-balance accounts cannot be refunded.
- Partial and exact-full refunds are accepted; over-refunds are rejected.
- Allocation of receipts to obligations is respected because only the remaining negative account balance is refundable.
- Unauthorized actors and missing reasons are rejected.
- Duplicate source keys cannot create a second refund.
- Direct database inserts cannot bypass the credit cap; refund ledger rows cannot be updated or deleted.
- Local tests run only against the isolated test database.
