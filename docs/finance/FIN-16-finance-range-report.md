# FIN-16 — Source-reconciled finance range summary

## API contract

- Method: `GET`
- URL: `/api/v1/finance/reports/summary/`
- Required query parameters:
  - `date_from`: inclusive Gregorian date, `YYYY-MM-DD`
  - `date_to`: inclusive Gregorian date, `YYYY-MM-DD`
- Authentication: the existing Django REST Framework authentication configuration.
- Required permissions:
  - `finance.reports`
  - `finance.ledger.read`
  - `finance.patient_payment.view`
  - `finance.expense.view`
  - `insurance.receipts.read`
  - `patients.read`
  - `treatments.read`
  - `treatments.insurance_only.read`
- Unknown query parameters, missing dates, invalid dates and reversed ranges return HTTP 400.
- Missing report or source permissions return HTTP 403.
- The response is aggregate-only; it contains no patient identifiers or free-text notes.

## Response fields

All fields ending in `_rial` are Rial amounts.

- Treatment activity: `treatment_count`, `treatment_gross_rial`,
  `treatment_patient_share_rial`, `treatment_insurance_share_rial`,
  `treatment_discount_rial`, `insurance_only_waiver_rial`.
- Patient receipts: `patient_receipt_count`, `patient_receipts_total_rial`,
  `payment_cash_rial`, `payment_card_rial`, `payment_transfer_rial`,
  `unclassified_patient_receipts_rial`, `patient_receipt_tender_delta_rial`.
- Patient discounts/zero receipts: `patient_ledger_discount_count`,
  `patient_ledger_discount_rial`, `zero_receipt_count`, `payment_count`,
  `real_payment_count`, `discount_payment_count`.
- Insurer receipts: `insurance_receipt_count`, `insurance_received_rial`,
  `insurance_allocated_rial`, `insurance_unallocated_rial`,
  `insurance_allocation_delta_rial`.
- Expenses: `expense_count`, `expense_reversal_count`, `expenses_total_rial`,
  `expenses_cash_rial`, `expenses_card_rial`, `expenses_transfer_rial`,
  `expenses_other_rial`.

## Accounting and date semantics

1. The date range is inclusive and interpreted in the configured clinic timezone
   (`Asia/Tehran`) for timestamped records. Date-only records use their stored
   Gregorian business date.
2. Treatment rows are selected by `TreatmentSession.session_date`. Cancelled
   treatment items and cancelled sessions are excluded. Current saved treatment
   allocations are reported; this is not an immutable historical valuation snapshot.
3. `treatment_gross_rial` is gross clinical service value, not recognized revenue.
   Treatment discounts and patient-ledger discounts are separate fields. An
   insurance-only waiver is also separate and is never represented as a patient
   discount, patient liability, cash collection or clinic income.
4. Patient receipt total comes from `PatientLedgerEntry` receipt events.
   Cash/card/transfer values are a breakdown from the one-to-one
   `PatientPaymentTender`; they are not added a second time. Historical receipt
   entries without tender metadata appear in
   `unclassified_patient_receipts_rial`.
5. `patient_receipt_tender_delta_rial` is classified tenders plus explicitly
   unclassified legacy receipts minus receipt-ledger total. Zero means every
   receipt is accounted for; a positive value flags tenders exceeding the ledger.
6. Insurer received total comes from `InsuranceReceipt.amount_rial`.
   Allocations are shown separately and are not added to receipts. Unallocated
   value is the positive remainder; `insurance_allocation_delta_rial` is
   allocated plus unallocated minus received, and flags over-allocation.
7. Expense totals use expenses dated in the range minus reversals dated in the
   range. A reversal of an older expense therefore appears as a negative expense
   in the period in which the reversal was recorded. Payment-method breakdowns
   follow the original expense method.
8. `discount_payment_count` counts zero-value receipt records only;
   patient-ledger discount entries have their own count and amount. These may
   describe related workflow events and are deliberately not added together.
9. No combined `total_income` or `total_revenue` is exposed. Service value,
   patient collections, insurer collections, discounts and allocations are
   different accounting facts and must not be summed as if they were independent
   income events.

## FIN-17–20 verification status

- FIN-17: PostgreSQL transaction/concurrency tests for competing patient
  discounts, obligation allocations and expense reversals already exist in
  `finance/tests/test_financial_concurrency.py`.
- FIN-18: the ledger-authoritative balance projection/rebuild test already exists
  in `finance/tests/test_ledger_reconciliation.py`; this report adds explicit
  receipt/tender and insurer receipt/allocation reconciliation deltas.
- FIN-19: the Mode D zero-patient-liability API regression already exists in
  `treatments/tests/test_finance_mode_d.py`; this report exposes its
  insurance-only waiver separately from patient share and discounts.
- FIN-20: report regressions prove patient tender components are not counted
  again on top of the receipt ledger and insurer allocations are not counted
  again on top of insurer receipts.

These items remain subject to the required local verification and the normal
PR → owner-approved merge → successful CI workflow before Notion is updated.
