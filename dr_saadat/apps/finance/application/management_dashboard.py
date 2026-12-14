"""Read-only, permission-scoped dashboard projections; no patient rows leave the API."""

from datetime import date
from typing import Any

from django.db.models import BigIntegerField, Count, F, OuterRef, Q, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.audit.models.event import AuditEvent
from dr_saadat.apps.documents.models import PatientDocument
from dr_saadat.apps.finance.application.reports import get_payment_breakdown_report
from dr_saadat.apps.finance.application.cashbox import active_patient_payment_tenders
from dr_saadat.apps.finance.models import (
    ClinicExpense,
    PatientAccount,
    PatientInstallment,
    PatientInstallmentPayment,
    PatientInstallmentPlanRevision,
    PatientLedgerEntry,
)
from dr_saadat.apps.insurance.models import (
    InsuranceClaimBatch,
    InsuranceClaimLine,
    InsuranceReceipt,
)
from dr_saadat.apps.inventory.models import InventoryBalance, InventoryItem, InventoryMovement
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import LaboratoryOrder, TreatmentItem
from dr_saadat.apps.workforce.models import Doctor, PayrollStatement, StaffShift


def management_dashboard(actor: Any, start: date, end: date) -> dict[str, Any]:
    """Collect aggregate-only projections over an already validated inclusive interval."""
    today = timezone.localdate()
    span = (start, end)
    snapshots: dict[str, int] = {}
    cards: dict[str, dict[str, int]] = {}

    def has(*codes: str) -> bool:
        return all(actor.has_perm(code) for code in codes)

    payment = get_payment_breakdown_report(actor=actor, date_from=start, date_to=end)
    patient = payment["patient_receipts"]
    can_insurer_cash = has("treatments.insurance_only.read")
    insurance = payment["insurance_receipts"]["amount_rial"] if can_insurer_cash else None
    cards["payment_mix"] = {
        "card": patient["card_amount_rial"],
        "bank": patient["bank_transfer_amount_rial"],
        "salary": patient["salary_amount_rial"],
        "cash": patient["cash_amount_rial"],
        "unclassified": patient["unclassified_amount_rial"],
        "discounts": payment["discounts"]["total_amount_rial"],
    }
    series: dict[str, dict[date, int]] = {"patient": {}, "insurance": {}}
    sources = [
        (
            "patient",
            active_patient_payment_tenders().annotate(
                dashboard_amount=F("cash_amount_rial")
                + F("card_amount_rial")
                + F("transfer_amount_rial")
                + F("salary_amount_rial")
            ),
            "created_at__date",
            "dashboard_amount",
        ),
        (
            "patient",
            PatientLedgerEntry.objects.filter(
                entry_type=PatientLedgerEntry.EntryType.RECEIPT, payment_tender__isnull=True
            ),
            "created_at__date",
            "amount_rial",
        ),
    ]
    if can_insurer_cash:
        sources.append(
            ("insurance", InsuranceReceipt.objects.all(), "received_date", "amount_rial")
        )
    for channel, queryset, day_field, amount_field in sources:
        totals = (
            queryset.filter(**{day_field + "__range": span})
            .order_by()
            .values(day_field)
            .annotate(amount=Sum(amount_field))
        )
        for row in totals:
            key = row[day_field]
            series[channel][key] = series[channel].get(key, 0) + row["amount"]

    doctors = None
    treatments = None
    if has("patients.read"):
        cards["patients"] = {"new": Patient.objects.filter(created_at__date__range=span).count()}
        if has("treatments.read"):
            completed = TreatmentItem.objects.filter(status=TreatmentItem.Status.COMPLETED)
            if not has("treatments.insurance_only.read"):
                completed = completed.filter(insurance_only=False)
            if not has("treatments.hidden.manage"):
                completed = completed.filter(hidden_from_reception=False)
            snapshots["treatments_today"] = completed.filter(session__session_date=today).count()
            selected = completed.filter(session__session_date__range=span)
            cards["patients"]["treated"] = selected.aggregate(
                count=Count("session__patient_id", distinct=True)
            )["count"]
            summary = (
                selected.order_by()
                .annotate(service=Coalesce("tariff_reference__name", "treatment_name_snapshot"))
                .values("service", "treatment_code_snapshot")
                .annotate(count=Count("pk"))
                .order_by("-count", "service", "treatment_code_snapshot")
            )
            ranked = [{"name": row["service"], "count": row["count"]} for row in summary[:5]]
            count = selected.count()
            other = count - sum(row["count"] for row in ranked)
            if other:
                ranked.append({"name": "سایر درمان‌ها", "count": other, "other": True})
            treatments = {"count": count, "rows": ranked}
            if has("doctors.read") or has("workforce.manage"):
                rows = list(
                    selected.order_by()
                    .values("doctor_id")
                    .annotate(
                        count=Count("pk"), patients=Count("session__patient_id", distinct=True)
                    )
                    .order_by("-count", "doctor_id")[:10]
                )
                lookup = Doctor.objects.in_bulk(row["doctor_id"] for row in rows)
                doctors = [
                    {
                        "name": f"{doctor.first_name} {doctor.last_name}"
                        if (doctor := lookup.get(row["doctor_id"]))
                        else "پزشک ثبت‌نشده",
                        "count": row["count"],
                        "patients": row["patients"],
                    }
                    for row in rows
                ]

    if has("appointments.read"):
        appt = Appointment.objects.filter(appointment_date__range=span)
        cards["appointments"] = appt.aggregate(
            total=Count("pk"),
            attended=Count("pk", filter=Q(status="attended")),
            cancelled=Count("pk", filter=Q(status="cancelled")),
            no_show=Count("pk", filter=Q(status="no_show")),
        )
        snapshots["appointments_left"] = Appointment.objects.filter(
            appointment_date=today, status__in=("scheduled", "confirmed")
        ).count()

    if has("patients.read", "finance.view_installment_plan"):
        allocations = PatientInstallmentPayment.objects.filter(created_at__date__range=span)
        cards["payments"] = {
            "receipts": patient["total_amount_rial"],
            **allocations.aggregate(
                count=Count("installment_id", distinct=True), amount=Sum("amount_rial", default=0)
            ),
        }
        latest = (
            PatientInstallmentPlanRevision.objects.filter(plan_id=OuterRef("revision__plan_id"))
            .order_by("-revision_number")
            .values("pk")[:1]
        )
        paid = (
            PatientInstallmentPayment.objects.filter(installment_id=OuterRef("pk"))
            .order_by()
            .values("installment_id")
            .annotate(total=Sum("amount_rial"))
            .values("total")
        )
        due = (
            PatientInstallment.objects.filter(
                revision_id=Subquery(latest), cancellation__isnull=True
            )
            .alias(
                remaining=F("amount_rial")
                - F("carried_paid_amount_rial")
                - Coalesce(Subquery(paid), Value(0), output_field=BigIntegerField())
            )
            .filter(remaining__gt=0)
        )
        snapshots["installments_today"] = due.filter(due_date=today).count()
        cards["organization"] = (
            due.filter(
                due_date__range=span, revision__plan__account__patient__organization__isnull=False
            )
            .annotate(remaining_rial=F("remaining"))
            .aggregate(count=Count("pk"), amount=Sum("remaining_rial", default=0))
        )

    if has("patients.read", "insurance.claims.read", "treatments.insurance_only.read"):
        batches = InsuranceClaimBatch.objects.filter(submitted_at__date__range=span)
        cards["insurance"] = {
            "batches": batches.count(),
            **InsuranceClaimLine.objects.filter(batch__in=batches).aggregate(
                claimed=Sum("claimed_amount_rial", default=0),
                rejected=Sum("rejected_amount_rial", default=0),
            ),
            "received": payment["insurance_receipts"]["amount_rial"],
        }

    if has("finance.expense.view"):
        cards["accounting"] = ClinicExpense.objects.filter(expense_date__range=span).aggregate(
            gross=Sum("amount_rial", default=0), count=Count("pk")
        )
    if has("patients.read"):
        snapshots["receivables"] = PatientAccount.objects.filter(balance_rial__gt=0).aggregate(
            amount=Sum("balance_rial", default=0)
        )["amount"]

    if has("staff.shift.view"):
        shifts = StaffShift.objects.filter(work_date__range=span, void_event__isnull=True)
        if not has("staff.shift.manage"):
            shifts = shifts.filter(staff__linked_user_id=actor.pk)
        cards["staff"] = shifts.aggregate(
            count=Count("pk"), absent=Count("pk", filter=Q(attendance_state="absent"))
        )
        if has("payroll.statement.view", "staff.shift.manage"):
            snapshots["payroll_open"] = (
                PayrollStatement.objects.filter(revisions__isnull=True)
                .alias(paid=Sum("payments__amount_rial", default=0))
                .filter(paid__lt=F("net_amount_rial"))
                .count()
            )

    if has("inventory.stock.view"):
        movements = InventoryMovement.objects.filter(movement_date__range=span)
        cards["inventory"] = movements.aggregate(
            incoming=Count("pk", filter=Q(signed_quantity__gt=0)),
            outgoing=Count("pk", filter=Q(signed_quantity__lt=0)),
        )
        balances = (
            InventoryBalance.objects.filter(item_id=OuterRef("pk"), warehouse__is_active=True)
            .order_by()
            .values("item_id")
            .annotate(total=Sum("current_quantity"))
            .values("total")
        )
        snapshots["low_stock"] = (
            InventoryItem.objects.filter(is_active=True)
            .alias(
                stock=Coalesce(
                    Subquery(balances),
                    0,
                    output_field=InventoryBalance._meta.get_field("current_quantity"),
                )
            )
            .filter(stock__lt=F("reorder_threshold"))
            .count()
        )

    if has("patients.read", "treatments.lab.read"):
        orders = LaboratoryOrder.objects.all()
        cards["lab"] = orders.aggregate(
            sent=Count("pk", filter=Q(sent_on__range=span)),
            received=Count("pk", filter=Q(received_on__range=span)),
        )
        snapshots["lab_overdue"] = orders.filter(status="sent", expected_on__lt=today).count()
    if has("patients.read", "documents.read"):
        cards["documents"] = {
            "uploads": PatientDocument.objects.filter(uploaded_at__date__range=span).count()
        }
    if has("audit.read"):
        cards["audit"] = {
            "events": AuditEvent.objects.filter(occurred_at__date__range=span).count()
        }
    return {
        "patient": patient["total_amount_rial"],
        "insurance": insurance,
        "series": {
            channel: {day.isoformat(): amount for day, amount in days.items()}
            for channel, days in series.items()
        },
        "doctors": doctors,
        "treatments": treatments,
        "cards": cards,
        "snapshots": snapshots,
    }
