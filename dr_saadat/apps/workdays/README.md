# Workdays

The workday domain stores a clinic-local business date independently from the calendar's
implicit current date. The first read or permitted daily operation creates an open workday
and an append-only `system_opened` event. A close is a manager-only command that creates
a versioned, immutable totals snapshot. Reopening requires a manager, a reason, and an
append-only transition event; previous close snapshots are preserved.

Completed treatment items receive an immutable `TreatmentFinancialSnapshot` containing
the gross amount, patient share, insurer share, and any insurance-only waiver. A workday
cannot close while any completed treatment item for that date lacks this snapshot. Existing
completed treatment items are backfilled during the initial migration from their stored
price and allocation fields.

## API

- `GET /api/v1/workdays/current/` — current clinic-local workday state and latest close snapshot.
- `GET /api/v1/workdays/YYYY-MM-DD/` — an existing workday and its latest snapshot.
- `POST /api/v1/workdays/close/` — close the current date or a supplied past/current `business_date`.
- `POST /api/v1/workdays/reopen/` — reopen a closed date with `business_date` and a mandatory reason.

Permissions: `workday.date.view`, `workday.close`, and `workday.reopen`.
Close and reopen additionally require an active manager role (or active superuser); grant
`workday.close` and `workday.reopen` to the manager role in the role-permission matrix.
Daily mutation commands serialize against the workday row lock so close waits for in-flight
writes and subsequent writes observe the closed state. The guard is applied to appointment
changes (future bookings remain allowed), treatment sessions/items and tooth-chart updates,
inventory openings/movements/transfers/consumption, patient ledger and cashbox postings,
clinic expenses/reversals, shift attendance and payroll cash operations, and insurer receipts.
Master-data maintenance and read-only reporting are not blocked by a daily close.
