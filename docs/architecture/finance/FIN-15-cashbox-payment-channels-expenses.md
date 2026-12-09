# FIN-15 — Cashbox, payment channels and clinic expenses

Status: implementation slice on feature/FIN-15-cash-register-card-terminal-expenses.
Scope: finance-domain persistence and application commands; no production database was touched.

## Domain records

- PaymentChannel stores non-secret configuration for a card terminal or bank account. A channel can be deactivated but never deleted. Once referenced by a payment or expense, its identity fields are immutable so historical references remain meaningful.
- PatientPaymentTender stores the exact cash/card/bank-transfer split for one immutable patient receipt ledger entry. Card amounts require an active card-terminal channel and tracking number; transfers require an active bank-account channel and payment reference. Cash-only receipts cannot carry card or bank metadata.
- CashboxMovement is the append-only cash-on-hand ledger. Patient cash receipts and cash-paid expenses create movements in the same transaction as their source records. Expense reversals return cash only when the original expense was paid in cash. Card and bank transfers never inflate physical cash.
- ClinicExpense stores a dated, categorized operating expense with a payment method, optional channel, optional reference, creator and idempotency key.
- ClinicExpenseReversal records partial or full corrections as new rows. Original expenses and reversals are never edited or deleted.

## Invariants enforced in both application services and PostgreSQL

1. All money is a positive whole-Rial integer; no float or decimal money input is accepted.
2. A patient tender exactly equals the amount of its linked receipt ledger entry.
3. Card receipts and card expenses require an active card-terminal channel; patient and clinic bank transfers require an active bank-account channel and reference.
4. Cashbox movements must match the cash component of the source receipt/expense/reversal. A direct ORM or SQL write cannot fabricate a mismatched movement.
5. A reversal cannot exceed the remaining amount of its original expense. The original expense row is locked during reversal to serialize concurrent corrections.
6. Financial records and cashbox movements are append-only at the model and database layers.
7. Retryable commands require source keys. Duplicate source keys, duplicate expense payment references and duplicate patient bank-transfer references within one destination account are rejected.
8. Channel deactivation preserves historical references; channel identity cannot be rewritten after use.
9. Expense reversal requires an active manager role (code manager) and finance.expense.reverse. The application service and PostgreSQL trigger both enforce this; active superusers that pass clinic-account access checks retain the explicit administrative bypass. The migration creates/reuses the manager role and grants the permission; an administrator must assign only authorized staff profiles to it.
10. Expense-register reads include each reversal's date, amount, reason, actor and timestamp, not only aggregate reversed/net amounts.

## Cashbox semantics

The current cashbox balance is derived from the immutable movement ledger:

cash inflows - cash outflows.

An opening balance is an explicit, reasoned opening_balance movement. Manual corrections are explicit, reasoned adjustment movements. There is intentionally no editable balance column.

Historical patient receipt ledger entries created before FIN-04/FIN-15 are not assigned fabricated tender breakdowns or cashbox movements by this migration. Before operational use, the clinic must reconcile the physical cash and record a documented opening balance; historical card/bank splits remain unknown unless supported by source records.

Expense and reversal dates are stored as canonical Gregorian DateField values, following the approved target architecture. The Jalali presentation/conversion contract belongs in the shared calendar layer; it is not duplicated as a second writable date column.

This slice does not introduce daily cashbox sessions or close/reopen workflows. The workday bounded context is not yet implemented/registered in the Django project. Consequently, the current services do not yet enforce an open-workday gate. That is a known integration dependency: before operational release, DAY-01 must introduce the workday model and DAY-02 must wire its open-day guard into expense, reversal and cashbox commands. Daily close snapshots must consume the cashbox ledger rather than duplicate it.

## Application entry points

- create_payment_channel / deactivate_payment_channel / list_payment_channels
- record_patient_payment / list_patient_payment_tenders — record and reconcile cash/card/bank-transfer patient receipts with explicit destinations.
- record_clinic_expense / reverse_clinic_expense / list_clinic_expenses
- record_cashbox_adjustment / get_cashbox_balance

HTTP endpoints are mounted under /api/v1/finance/:

- GET/POST payment-channels/; POST payment-channels/{channel_id}/deactivate/
- GET/POST patient-payments/
- GET cashbox/; GET cashbox/movements/; POST cashbox/adjustments/
- GET/POST expenses/; POST expenses/{expense_id}/reversals/

Every endpoint uses explicit finance permission codes and strict serializers. API endpoints call these application services and must not write finance tables directly.

## Audit and privacy

Successful channel, payment, expense, reversal and cashbox-adjustment commands write structured audit events in the same database transaction. Audit snapshots contain amounts, record IDs and operational classifications only; free-text descriptions, reasons, notes and payment references remain on their source records and are not copied into audit metadata. The schema has no dedicated fields for card PAN, PIN, CVV, merchant passwords or bank credentials. These secrets must never be entered into free-text notes, descriptions or references.


## Daily physical cash reconciliation (DR-03-09)

The immutable workday close snapshot now distinguishes the ledger-derived expected
cash balance from the operator's physical cash count. The close request may include
`cash_counted_rial`. A balanced count is recorded as `balanced`; a shortage or
overage is recorded as a signed `cashbox_variance_rial` with status `short` or
`over`. A non-zero variance cannot close without a reason (3–500 characters).
The reason, counted amount, signed variance and reconciliation status are retained
inside the hashed immutable snapshot and summarized in the workday audit event.

For compatibility, a close request that omits the physical count remains accepted,
but its snapshot explicitly records `not_counted`; this is not evidence of physical
cash reconciliation and must not be treated as a reconciled close by operations.
Reopening and closing again creates a new versioned snapshot; previous reconciliation
evidence remains immutable. No variance is silently posted as a cashbox adjustment.
