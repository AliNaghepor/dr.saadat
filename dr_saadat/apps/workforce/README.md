# Workforce

The workforce bounded context owns doctor and operational staff profiles.

- Doctor profiles and active status are owned here. Patients store UUID references only and call workforce application contracts for validation and display data; they do not import workforce ORM models.
- Primary-doctor assignment history is owned by the patients context and is distinct from historical treating-doctor records.
- Staff profiles represent the clinic's operational directory. A staff member's `position_code` is an operational job classification, not an authentication role or permission.
- A staff profile may optionally link to one authentication user. Deleting that user preserves the staff profile and clears only the link.
- Staff lifecycle is represented by `active`, `inactive`, `on_leave`, and `terminated`; profiles are retained rather than deleted.
- Staff directory reads require `staff.directory.view`; creating or updating profiles requires `staff.directory.manage`. Mutations are audited.

## Staff directory API

- `GET /api/v1/staff/` — paginated list; optional `q`, `status`, and `position_code` filters.
- `POST /api/v1/staff/` — create a profile.
- `GET /api/v1/staff/{staff_id}/` — retrieve a profile.
- `PATCH /api/v1/staff/{staff_id}/` — update a profile.

Employment dates use ISO Gregorian dates in the API. An end date cannot precede a start date. National identifiers, compensation terms, shifts, and payroll are intentionally outside this directory contract.

## Staff compensation terms

- `StaffCompensationTerm` stores effective-dated compensation agreements separately from the staff directory profile; OPS-03 defines the contract only and does not calculate payroll.
- Supported staff pay models are fixed monthly, fixed plus overtime, hourly, and per shift. Doctor percentage commission is a separate doctor-compensation concern and is not a staff-member pay model.
- `base_amount_rial` stores the model's base amount/rate in integer IRR; zero is valid when explicitly agreed. `overtime_rate_rial` stores the independent hourly overtime amount for fixed-plus-overtime terms.
- Effective dates are inclusive. An explicit `effective_to` closes a term on that date. A null `effective_to` means the term remains effective until a later term for the same staff member starts; the later insert supersedes it without modifying historical rows. If no later term exists, it remains current.
- The database trigger serializes inserts by locking the staff row and rejects overlapping effective periods. A later open-ended term may supersede an earlier open-ended term while preserving append-only history; a bounded term cannot supersede an open-ended term because that would make the older agreement ambiguously resume after the bounded term ends.
- Terms are append-only: existing rows cannot be updated or deleted. Corrections and renewals are represented by new records.
- The permission codes `payroll.compensation.view` and `payroll.compensation.manage` protect the compensation read/create endpoints documented below. Contract history remains append-only.


## Staff shifts and attendance (OPS-05)

- `GET /api/v1/staff/shifts/` lists shifts. Filters: `staff_id`, paired `start_date`/`end_date`, and `attendance_state`. Staff without the manager permission can only read their own linked staff profile.
- `POST /api/v1/staff/shifts/` records a shift with ISO date/time, attendance state, optional overtime minutes and up to two doctor profile assignments. An overnight shift is supported when the end time is earlier than the start time.
- `POST /api/v1/staff/shifts/{shift_id}/void/` records an immutable correction event with a reason. The original shift is never edited or deleted; a corrected replacement is recorded as a new shift.
- PostgreSQL serializes shift inserts per staff member and rejects overlapping intervals, including overnight overlaps. Shifts in an issued payroll period cannot be added or corrected.
- Attendance states are `present`, `absent`, `late`, `leave`, and `holiday`. Only present/late time contributes to payable work minutes.

## Compensation terms (OPS-03 API dependency)

- `GET /api/v1/staff/compensation-terms/` lists effective-dated agreements. Linked staff users are restricted to their own terms unless they have compensation management permission.
- `POST /api/v1/staff/compensation-terms/` creates an immutable agreement with effective dates, model, base rate, optional independent overtime rate and reason. Overlapping terms are rejected by the existing PostgreSQL guard.

## Payroll calculation (OPS-04)

- `POST /api/v1/staff/payroll/periods/` creates a draft period with a YYYY-MM key and explicit inclusive Gregorian dates. Period ranges cannot overlap; concurrent period creation is serialized.
- `POST /api/v1/staff/payroll/periods/{period_id}/issue/` calculates and issues immutable statements for active staff. Every active staff member must have one compensation term covering the entire period; a mid-period contract change blocks issue rather than guessing a split.
- Fixed monthly terms pay the base amount; fixed-plus-overtime adds the independent overtime hourly amount; hourly terms multiply the hourly rate by approved present/late minutes; per-shift terms multiply the rate by shift units. A shift assigned to two doctors contributes two payable units.
- Amounts use integer Rial arithmetic. No floating-point money calculations are used. Doctor commission is separate and remains outside staff payroll.
- Issued periods and statement rows are immutable. OPS-08 adds an append-only correction workflow: a corrected statement is a new revision linked to the prior revision, with actor, timestamp and reason. A statement can be corrected only when it is the latest revision and no payment has been recorded against any revision for that staff member and period.

## Payroll adjustments (OPS-06)

- `GET /api/v1/staff/payroll/adjustments/` lists immutable adjustment history with optional `period_key` and `staff_id` filters.
- `POST /api/v1/staff/payroll/adjustments/` records a positive addition or deduction against an existing draft period, with category and reason.
- Adjustments are append-only and included in the issued statement snapshot. Additions increase gross pay; deductions reduce net pay. Issue is rejected if deductions exceed gross pay.

## Advances and staged salary payments (OPS-07)

- `GET|POST /api/v1/staff/payroll/advances/` lists outstanding staff advances or issues a new advance.
- `POST /api/v1/staff/payroll/advances/{advance_id}/repayments/` records a partial or full repayment against an existing draft payroll period. It creates a matching payroll deduction in the same transaction and cannot exceed the remaining advance balance.
- `GET /api/v1/staff/payroll/statements/` lists statements; linked staff users are restricted to their own statement records unless they have payroll period management permission.
- `POST /api/v1/staff/payroll/statements/{statement_id}/payments/` records one payment installment. Multiple installments are supported; each payment is immutable and the statement is row-locked while the server recomputes the outstanding balance. Overpayment and payments after full settlement are rejected.
- Payment methods are `cash`, `card`, `transfer`, and `other`. Each installment atomically creates a linked `ClinicExpense` under `Staff payroll`; cash installments also create a `CashboxMovement` outflow. Card payments require an active card-terminal channel; transfers require an active bank-account channel and a unique transfer reference. The payroll payment permission authorizes this single command; no separate finance-expense permission is required. Each payment stores its own date and optional tracking reference; payment dates cannot precede statement issuance. Statement reads include the full installment and linked expense/channel history.
- Advance repayments are recorded per draft payroll period as a corresponding deduction; the remaining advance balance is derived from immutable repayment records.

## Permission codes

- `staff.shift.view`, `staff.shift.manage`, `staff.shift.correct`
- `payroll.compensation.view`, `payroll.compensation.manage`
- `payroll.adjustment.manage`, `payroll.period.manage`, `payroll.statement.view`
- `payroll.payment.record`, `payroll.advance.manage`

All write endpoints are permission-protected and audit-logged. Payroll, shift, adjustment, advance, repayment and payment records are append-only at the database layer; correction uses a separate event.


## Payroll statement revisions (OPS-08)

- `POST /api/v1/staff/payroll/statements/{statement_id}/corrections/` accepts `direction` (`addition` or `deduction`), positive `amount_rial`, and a required reason.
- A correction appends a new `PayrollStatement` revision and a `PayrollStatementRevisionEvent`; the previous statement and its snapshots remain unchanged. The new revision carries the correction as a separate line.
- Only the latest revision can be corrected. If any payment installment exists against any revision for that staff member and payroll period, correction is rejected. Payment reversal/recovery is deliberately not inferred by this workflow.
- `GET /api/v1/staff/payroll/statements/` returns the revision number, predecessor ID, and whether a newer revision supersedes the statement. All revisions remain queryable.

## Doctor commission (OPS-09 and OPS-10)

- Doctor commission is separate from staff salary terms and is linked to the workforce `Doctor` profile, not `StaffMember`.
- `GET|POST /api/v1/staff/payroll/doctor-commission/rates/` reads or appends effective-dated rate history. Each rate has independent free, franchise and insurance percentages plus independent monthly, quarterly or manual payout cadence for each bucket. Rate rows are append-only.
- Rate effective dates are inclusive. The PostgreSQL insert guard locks the doctor row and rejects overlapping ranges. A later open-ended rate may supersede an earlier open-ended rate without rewriting history; bounded ranges must be explicitly non-overlapping.
- `POST /api/v1/staff/payroll/doctor-commission/accruals/` generates accruals for a `period_key` and optional `doctor_id`; `GET` on the same path lists accrued amounts and paid/outstanding balances. Generation is idempotent by doctor, bucket, period and source version.
- Only completed, non-insurance-only treatment items are considered. A fully discounted treatment contributes its gross treatment value to the free bucket; patient share contributes to franchise; insurance share contributes to insurance. Each accrual snapshots treatment, effective rate, calculation basis and cadence.
- Insurance basis `performed_value` uses the treatment's recorded insurance share and service month. `insurer_received` uses immutable insurer receipt allocations and the receipt month. The destination currently has no treatment-level patient-receipt allocation, so `patient_received` is intentionally not offered rather than approximated from the patient share.
- `GET|POST /api/v1/staff/payroll/doctor-commission/payments/` lists payment/reversal history or records a payment with explicit accrual allocations. An allocation cannot exceed its outstanding amount. A payment must contain one bucket and one cadence; monthly payments require a closed month, quarterly payments require the closed quarter, and manual payments are period-specific.
- Each original commission payment creates a linked immutable `ClinicExpense` under `Doctor commission`; cash payments also create a cashbox outflow. Card and transfer payments use the same active channel validation as payroll expenses.
- `POST /api/v1/staff/payroll/doctor-commission/payments/{payment_id}/reversals/` appends a partial/full reversal payment and reversal allocations. The original payment and allocations remain untouched; the reversal is linked to a `ClinicExpenseReversal`. The reversal endpoint requires the commission reversal permission and the existing finance expense-reversal authorization (manager and `finance.expense.reverse`).
- Commission rates, accruals, payments and allocations are append-only at the PostgreSQL layer. Corrections are represented by new records, never updates or deletes.

### Commission permission codes

- `payroll.statement.correct`
- `payroll.doctor.commission.view`
- `payroll.doctor.commission.manage`
- `payroll.doctor.commission.pay`
- `payroll.doctor.commission.reverse`
