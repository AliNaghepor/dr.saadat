"""Read-only financial summaries built from authoritative financial records."""

from datetime import date, datetime
from typing import Any

from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum

from dr_saadat.apps.finance.models import PatientLedgerEntry, PatientPaymentTender
from dr_saadat.apps.insurance.models import InsuranceReceipt, InsuranceReceiptAllocation


class FinanceReportInputInvalid(ValueError):
    """A financial report filter violates its input contract."""


def _validate_report_date(value: Any, *, label: str) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise FinanceReportInputInvalid(f"{label} must be a calendar date.")
    return value


def get_payment_breakdown_report(
    *,
    actor: Any,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    """Summarize patient tenders, ledger discounts and insurer receipts separately.

    Patient tender amounts are counted once from the immutable tender record.
    Insurance receipt allocations are shown as a reconciliation breakdown only;
    they are never added to the receipt amount a second time.
    """
    if not getattr(actor, "is_authenticated", False) or not actor.has_perm("finance.reports"):
        raise PermissionDenied("The finance report permission is required.")

    start_date = _validate_report_date(date_from, label="Start date")
    end_date = _validate_report_date(date_to, label="End date")
    if start_date is not None and end_date is not None and start_date > end_date:
        raise FinanceReportInputInvalid("The start date cannot be after the end date.")

    tenders = PatientPaymentTender.objects.all()
    discounts = PatientLedgerEntry.objects.filter(
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT
    )
    receipts = InsuranceReceipt.objects.all()

    if start_date is not None:
        tenders = tenders.filter(created_at__date__gte=start_date)
        discounts = discounts.filter(created_at__date__gte=start_date)
        receipts = receipts.filter(received_date__gte=start_date)
    if end_date is not None:
        tenders = tenders.filter(created_at__date__lte=end_date)
        discounts = discounts.filter(created_at__date__lte=end_date)
        receipts = receipts.filter(received_date__lte=end_date)

    tender_totals = tenders.aggregate(
        count=Count("pk"),
        cash=Sum("cash_amount_rial"),
        card=Sum("card_amount_rial"),
        transfer=Sum("transfer_amount_rial"),
    )
    discount_totals = discounts.aggregate(
        count=Count("pk"),
        amount=Sum("amount_rial"),
    )
    receipt_totals = receipts.aggregate(
        count=Count("pk"),
        amount=Sum("amount_rial"),
    )
    allocated_amount = (
        InsuranceReceiptAllocation.objects.filter(receipt__in=receipts).aggregate(
            amount=Sum("amount_rial")
        )["amount"]
        or 0
    )

    cash_amount = tender_totals["cash"] or 0
    card_amount = tender_totals["card"] or 0
    transfer_amount = tender_totals["transfer"] or 0
    receipt_amount = receipt_totals["amount"] or 0

    return {
        "date_from": start_date,
        "date_to": end_date,
        "patient_receipts": {
            "count": tender_totals["count"],
            "cash_amount_rial": cash_amount,
            "card_amount_rial": card_amount,
            "bank_transfer_amount_rial": transfer_amount,
            "total_amount_rial": cash_amount + card_amount + transfer_amount,
        },
        "discounts": {
            "count": discount_totals["count"],
            "amount_rial": discount_totals["amount"] or 0,
        },
        "insurance_receipts": {
            "count": receipt_totals["count"],
            "amount_rial": receipt_amount,
            "allocated_amount_rial": allocated_amount,
            "unallocated_amount_rial": receipt_amount - allocated_amount,
        },
    }
