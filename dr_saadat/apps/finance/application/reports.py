"""Read-only financial summaries built from authoritative financial records."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast

from django.core.exceptions import PermissionDenied
from django.db.models import Count, Sum
from django.db.models.functions import TruncDate

from dr_saadat.apps.clinic.application.timezone import clinic_timezone
from dr_saadat.apps.finance.application.cashbox import active_patient_payment_tenders
from dr_saadat.apps.finance.models import PatientLedgerEntry
from dr_saadat.apps.insurance.models import InsuranceReceipt, InsuranceReceiptAllocation
from dr_saadat.apps.treatments.models import TreatmentItem


class FinanceReportInputInvalid(ValueError):
    """A financial report filter or source amount violates its input contract."""


def _validate_report_date(value: Any, *, label: str) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime) or not isinstance(value, date):
        raise FinanceReportInputInvalid(f"{label} must be a calendar date.")
    return value


def _whole_rial(value: Decimal | None, *, label: str) -> int:
    amount = value or Decimal("0")
    if amount != amount.to_integral_value():
        raise FinanceReportInputInvalid(f"{label} contains a fractional Rial amount.")
    return int(amount)


def get_payment_breakdown_report(
    *,
    actor: Any,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    """Summarize patient tenders, discounts, waivers and insurer receipts separately.

    Patient tender amounts are counted once from the immutable tender record.
    Treatment discounts come only from completed treatment items; account discounts
    come from the append-only patient ledger. Mode D waivers remain a separate
    category and are never presented as patient discounts or patient receipts.
    Insurance receipt allocations are reconciliation details, not extra receipts.
    """
    if not getattr(actor, "is_authenticated", False) or not actor.has_perm("finance.reports"):
        raise PermissionDenied("The finance report permission is required.")

    start_date = _validate_report_date(date_from, label="Start date")
    end_date = _validate_report_date(date_to, label="End date")
    if start_date is not None and end_date is not None and start_date > end_date:
        raise FinanceReportInputInvalid("The start date cannot be after the end date.")

    tenders = active_patient_payment_tenders()
    ledger_discounts = PatientLedgerEntry.objects.filter(
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT
    )
    unclassified_receipts = PatientLedgerEntry.objects.filter(
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        payment_tender__isnull=True,
    )
    treatment_discounts = TreatmentItem.objects.filter(
        status=TreatmentItem.Status.COMPLETED,
        insurance_only=False,
        discount_amount__gt=0,
    )
    insurance_only_waivers = TreatmentItem.objects.none()
    if actor.has_perm("treatments.insurance_only.read"):
        insurance_only_waivers = TreatmentItem.objects.filter(
            status=TreatmentItem.Status.COMPLETED,
            insurance_only=True,
            insurance_only_waiver_amount__gt=0,
        )
    # Insurer receipts can include Mode D allocations. Hide this aggregate entirely
    # unless the caller has the explicit permission to view insurance-only treatment data.
    receipts = (
        InsuranceReceipt.objects.all()
        if actor.has_perm("treatments.insurance_only.read")
        else InsuranceReceipt.objects.none()
    )

    if start_date is not None or end_date is not None:
        clinic_zone = clinic_timezone()
        tenders = tenders.annotate(clinic_created_date=TruncDate("created_at", tzinfo=clinic_zone))
        ledger_discounts = ledger_discounts.annotate(
            clinic_created_date=TruncDate("created_at", tzinfo=clinic_zone)
        )
        unclassified_receipts = unclassified_receipts.annotate(
            clinic_created_date=TruncDate("created_at", tzinfo=clinic_zone)
        )
    if start_date is not None:
        tenders = cast(Any, tenders).filter(clinic_created_date__gte=start_date)
        ledger_discounts = cast(Any, ledger_discounts).filter(clinic_created_date__gte=start_date)
        unclassified_receipts = cast(Any, unclassified_receipts).filter(
            clinic_created_date__gte=start_date
        )
        treatment_discounts = treatment_discounts.filter(session__session_date__gte=start_date)
        insurance_only_waivers = insurance_only_waivers.filter(
            session__session_date__gte=start_date
        )
        receipts = receipts.filter(received_date__gte=start_date)
    if end_date is not None:
        tenders = cast(Any, tenders).filter(clinic_created_date__lte=end_date)
        ledger_discounts = cast(Any, ledger_discounts).filter(clinic_created_date__lte=end_date)
        unclassified_receipts = cast(Any, unclassified_receipts).filter(
            clinic_created_date__lte=end_date
        )
        treatment_discounts = treatment_discounts.filter(session__session_date__lte=end_date)
        insurance_only_waivers = insurance_only_waivers.filter(session__session_date__lte=end_date)
        receipts = receipts.filter(received_date__lte=end_date)

    tender_totals = tenders.aggregate(
        count=Count("pk"),
        cash=Sum("cash_amount_rial"),
        card=Sum("card_amount_rial"),
        transfer=Sum("transfer_amount_rial"),
        salary=Sum("salary_amount_rial"),
    )
    ledger_discount_totals = ledger_discounts.aggregate(
        count=Count("pk"),
        amount=Sum("amount_rial"),
    )
    unclassified_receipt_totals = unclassified_receipts.aggregate(
        count=Count("pk"),
        amount=Sum("amount_rial"),
    )
    treatment_discount_totals = treatment_discounts.aggregate(
        count=Count("pk"),
        amount=Sum("discount_amount"),
    )
    waiver_totals = insurance_only_waivers.aggregate(
        count=Count("pk"),
        amount=Sum("insurance_only_waiver_amount"),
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
    salary_amount = tender_totals["salary"] or 0
    unclassified_receipt_count = unclassified_receipt_totals["count"]
    unclassified_receipt_amount = unclassified_receipt_totals["amount"] or 0
    receipt_amount = receipt_totals["amount"] or 0
    ledger_discount_amount = ledger_discount_totals["amount"] or 0
    treatment_discount_amount = _whole_rial(
        treatment_discount_totals["amount"],
        label="Completed treatment discounts",
    )
    waiver_amount = _whole_rial(
        waiver_totals["amount"],
        label="Insurance-only waivers",
    )

    return {
        "date_from": start_date,
        "date_to": end_date,
        "patient_receipts": {
            "count": tender_totals["count"] + unclassified_receipt_count,
            "cash_amount_rial": cash_amount,
            "card_amount_rial": card_amount,
            "bank_transfer_amount_rial": transfer_amount,
            "salary_amount_rial": salary_amount,
            "unclassified_count": unclassified_receipt_count,
            "unclassified_amount_rial": unclassified_receipt_amount,
            "total_amount_rial": (
                cash_amount
                + card_amount
                + transfer_amount
                + salary_amount
                + unclassified_receipt_amount
            ),
        },
        "discounts": {
            "treatment_item_count": treatment_discount_totals["count"],
            "treatment_amount_rial": treatment_discount_amount,
            "ledger_entry_count": ledger_discount_totals["count"],
            "ledger_amount_rial": ledger_discount_amount,
            "total_amount_rial": treatment_discount_amount + ledger_discount_amount,
        },
        "insurance_only_waivers": {
            "count": waiver_totals["count"],
            "amount_rial": waiver_amount,
        },
        "insurance_receipts": {
            "count": receipt_totals["count"],
            "amount_rial": receipt_amount,
            "allocated_amount_rial": allocated_amount,
            "unallocated_amount_rial": receipt_amount - allocated_amount,
        },
    }
