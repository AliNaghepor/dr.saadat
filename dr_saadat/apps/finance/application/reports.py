"""Read-only, source-reconciled finance summaries for bounded date ranges."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from django.db.models import Count, Q, QuerySet, Sum
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from dr_saadat.apps.finance.models import (
    ClinicExpense,
    ClinicExpenseReversal,
    PatientLedgerEntry,
    PatientPaymentTender,
    PatientZeroReceipt,
)
from dr_saadat.apps.insurance.models import InsuranceReceipt, InsuranceReceiptAllocation
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession


REPORT_SOURCE_PERMISSIONS = (
    "finance.ledger.read",
    "finance.patient_payment.view",
    "finance.expense.view",
    "insurance.receipts.read",
    "patients.read",
    "treatments.read",
    "treatments.insurance_only.read",
)


def _date_bounds(date_from: date, date_to: date) -> tuple[datetime, datetime]:
    """Build an inclusive local-date range as an index-friendly UTC-aware interval."""
    if isinstance(date_from, datetime) or isinstance(date_to, datetime):
        raise ValueError("Report dates must be calendar dates.")
    if date_from > date_to:
        raise ValueError("date_from must not be later than date_to.")
    current_tz = timezone.get_current_timezone()
    start = timezone.make_aware(datetime.combine(date_from, time.min), current_tz)
    end = timezone.make_aware(
        datetime.combine(date_to + timedelta(days=1), time.min),
        current_tz,
    )
    return start, end


def _integer_sum(queryset: QuerySet[Any], field_name: str) -> int:
    value = queryset.aggregate(total=Sum(field_name))["total"]
    return int(value or 0)


def _decimal_sum(queryset: QuerySet[Any], field_name: str) -> Decimal:
    value = queryset.aggregate(total=Sum(field_name))["total"]
    return Decimal(value) if value is not None else Decimal("0.00")


def get_finance_report_summary(
    *,
    actor: Any,
    date_from: date,
    date_to: date,
) -> dict[str, Any]:
    """Aggregate operational source records without adding receipts to service value.

    Treatment discounts and patient-ledger discounts remain separate measures.
    Patient receipt tenders are a breakdown of receipt ledger entries, not extra
    receipts. Insurer receipt allocations are a breakdown of insurer receipts,
    not additional income. No combined revenue total is intentionally exposed.
    """
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied("An authenticated actor is required to view finance reports.")
    missing_permissions = [
        code for code in REPORT_SOURCE_PERMISSIONS if not actor.has_perm(code)
    ]
    if missing_permissions:
        raise PermissionDenied("Required source-data permissions are missing.")

    start, end = _date_bounds(date_from, date_to)

    treatment_items = (
        TreatmentItem.objects.filter(session__session_date__range=(date_from, date_to))
        .exclude(status=TreatmentItem.Status.CANCELLED)
        .exclude(session__status=TreatmentSession.Status.CANCELLED)
    )
    treatment_totals = treatment_items.aggregate(
        count=Count("pk"),
        gross=Sum("treatment_price_snapshot"),
        patient_share=Sum("patient_share"),
        insurance_share=Sum("insurance_share"),
        discount=Sum("discount_amount"),
        insurance_only_waiver=Sum("insurance_only_waiver_amount"),
    )

    receipt_entries = PatientLedgerEntry.objects.filter(
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        created_at__gte=start,
        created_at__lt=end,
    )
    discount_entries = PatientLedgerEntry.objects.filter(
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        created_at__gte=start,
        created_at__lt=end,
    )
    zero_receipts = PatientZeroReceipt.objects.filter(created_at__gte=start, created_at__lt=end)

    tenders = PatientPaymentTender.objects.filter(created_at__gte=start, created_at__lt=end)
    tender_totals = tenders.aggregate(
        count=Count("pk"),
        cash=Sum("cash_amount_rial"),
        card=Sum("card_amount_rial"),
        transfer=Sum("transfer_amount_rial"),
    )
    patient_receipts_total = _integer_sum(receipt_entries, "amount_rial")
    payment_cash = int(tender_totals["cash"] or 0)
    payment_card = int(tender_totals["card"] or 0)
    payment_transfer = int(tender_totals["transfer"] or 0)
    classified_tenders_total = payment_cash + payment_card + payment_transfer
    unclassified_receipts = max(patient_receipts_total - classified_tenders_total, 0)
    tender_reconciliation_delta = classified_tenders_total - patient_receipts_total

    insurer_receipts = InsuranceReceipt.objects.filter(received_date__range=(date_from, date_to))
    insurer_allocations = InsuranceReceiptAllocation.objects.filter(
        receipt__received_date__range=(date_from, date_to)
    )
    insurance_received = _integer_sum(insurer_receipts, "amount_rial")
    insurance_allocated = _integer_sum(insurer_allocations, "amount_rial")
    insurance_unallocated = max(insurance_received - insurance_allocated, 0)
    insurance_allocation_delta = insurance_allocated - insurance_received

    expenses = ClinicExpense.objects.filter(expense_date__range=(date_from, date_to))
    reversals = ClinicExpenseReversal.objects.filter(
        reversal_date__range=(date_from, date_to)
    )

    def net_expense_for(method: str) -> int:
        gross = _integer_sum(expenses.filter(payment_method=method), "amount_rial")
        reversed_amount = _integer_sum(
            reversals.filter(expense__payment_method=method), "amount_rial"
        )
        return gross - reversed_amount

    expenses_total = _integer_sum(expenses, "amount_rial") - _integer_sum(
        reversals, "amount_rial"
    )

    return {
        "date_from": date_from,
        "date_to": date_to,
        "treatment_count": int(treatment_totals["count"] or 0),
        "treatment_gross_rial": treatment_totals["gross"] or Decimal("0.00"),
        "treatment_patient_share_rial": treatment_totals["patient_share"] or Decimal("0.00"),
        "treatment_insurance_share_rial": treatment_totals["insurance_share"] or Decimal("0.00"),
        "treatment_discount_rial": treatment_totals["discount"] or Decimal("0.00"),
        "insurance_only_waiver_rial": treatment_totals["insurance_only_waiver"]
        or Decimal("0.00"),
        "patient_receipt_count": receipt_entries.count(),
        "patient_receipts_total_rial": patient_receipts_total,
        "payment_cash_rial": payment_cash,
        "payment_card_rial": payment_card,
        "payment_transfer_rial": payment_transfer,
        "unclassified_patient_receipts_rial": unclassified_receipts,
        "patient_receipt_tender_delta_rial": tender_reconciliation_delta,
        "patient_ledger_discount_count": discount_entries.count(),
        "patient_ledger_discount_rial": _integer_sum(discount_entries, "amount_rial"),
        "zero_receipt_count": zero_receipts.count(),
        "payment_count": receipt_entries.count() + zero_receipts.count(),
        "real_payment_count": receipt_entries.count(),
        "discount_payment_count": discount_entries.count() + zero_receipts.count(),
        "insurance_receipt_count": insurer_receipts.count(),
        "insurance_received_rial": insurance_received,
        "insurance_allocated_rial": insurance_allocated,
        "insurance_unallocated_rial": insurance_unallocated,
        "insurance_allocation_delta_rial": insurance_allocation_delta,
        "expense_count": expenses.count(),
        "expense_reversal_count": reversals.count(),
        "expenses_total_rial": expenses_total,
        "expenses_cash_rial": net_expense_for(ClinicExpense.PaymentMethod.CASH),
        "expenses_card_rial": net_expense_for(ClinicExpense.PaymentMethod.CARD),
        "expenses_transfer_rial": net_expense_for(ClinicExpense.PaymentMethod.TRANSFER),
        "expenses_other_rial": net_expense_for(ClinicExpense.PaymentMethod.OTHER),
    }
