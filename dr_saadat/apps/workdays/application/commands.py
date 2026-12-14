"""Transactional workday lifecycle, daily close snapshots and treatment allocation capture."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Max, Q, QuerySet, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from dr_saadat.apps.clinic.application.timezone import (
    clinic_localdate,
    clinic_localtime,
    clinic_timezone,
)
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.identity.models import IdentityProfile
from dr_saadat.apps.workdays.models import (
    TreatmentFinancialSnapshot,
    Workday,
    WorkdayCloseSnapshot,
    WorkdayEvent,
)


class WorkdayInputInvalid(ValueError):
    """A workday command contains invalid input."""


class WorkdayStateConflict(Conflict):
    """A workday state or close precondition prevents the requested operation."""


class WorkdayNotFound(ValueError):
    """The requested workday does not exist."""


class WorkdayDateFuture(WorkdayStateConflict):
    """A workday command cannot target a future business date."""


def _actor_label(actor: Any) -> str:
    label = str(actor.get_full_name() or actor.get_username()).strip()
    if not label:
        raise WorkdayInputInvalid("An actor display name is required.")
    return label[:160]


def _local_clock() -> time:
    return clinic_localtime().time().replace(microsecond=0)


def _require_permission(actor: Any, code: str) -> None:
    if not getattr(actor, "is_authenticated", False) or not getattr(actor, "is_active", False):
        raise PermissionDenied("An active authenticated actor is required.")
    profile = IdentityProfile.objects.filter(user=actor).only("is_locked").first()
    if profile is not None and profile.is_locked:
        raise PermissionDenied("An unlocked actor is required.")
    if not actor.has_perm(code):
        raise PermissionDenied(f"Missing permission: {code}")


def _require_manager(actor: Any, code: str) -> None:
    _require_permission(actor, code)
    if getattr(actor, "is_superuser", False):
        return
    if not IdentityProfile.objects.filter(
        user=actor,
        is_locked=False,
        roles__code="manager",
        roles__is_active=True,
    ).exists():
        raise PermissionDenied("The manager role is required for this workday operation.")


def _append_event(
    *,
    workday: Workday,
    kind: str,
    previous_state: str,
    new_state: str,
    actor: Any,
    actor_label: str,
    reason: str = "",
    snapshot_version: int | None = None,
) -> WorkdayEvent:
    return WorkdayEvent.objects.create(
        workday=workday,
        event_kind=kind,
        previous_state=previous_state,
        new_state=new_state,
        actor=actor,
        actor_label_snapshot=actor_label,
        business_date=workday.business_date,
        local_time=_local_clock(),
        reason=reason,
        snapshot_version=snapshot_version,
    )


@transaction.atomic
def get_or_create_workday(*, business_date: date | None = None) -> Workday:
    """Return a locked workday row, creating a system-opened row on first use."""
    target_date = business_date or clinic_localdate()
    if isinstance(target_date, datetime) or not isinstance(target_date, date):
        raise WorkdayInputInvalid("A valid business date is required.")
    if target_date > clinic_localdate():
        raise WorkdayDateFuture("A future workday cannot be opened.")

    now = timezone.now()
    try:
        workday, created = Workday.objects.get_or_create(
            business_date=target_date,
            defaults={"state": Workday.State.OPEN, "opened_at": now},
        )
    except IntegrityError:
        workday = Workday.objects.get(business_date=target_date)
        created = False

    workday = Workday.objects.select_for_update().get(pk=workday.pk)
    if created:
        _append_event(
            workday=workday,
            kind=WorkdayEvent.Kind.SYSTEM_OPENED,
            previous_state="",
            new_state=Workday.State.OPEN,
            actor=None,
            actor_label="سیستم",
        )
    return workday


def prepare_workday_close(*, actor: Any, business_date: date | None = None) -> Workday:
    """Authorize and persist the open workday before the close transaction begins."""
    _require_manager(actor, "workday.close")
    target_date = business_date or clinic_localdate()
    if isinstance(target_date, datetime) or not isinstance(target_date, date):
        raise WorkdayInputInvalid("A valid business date is required.")
    if target_date > clinic_localdate():
        raise WorkdayDateFuture("A future workday cannot be closed.")
    return get_or_create_workday(business_date=target_date)


@transaction.atomic
def assert_workday_open(
    business_date: date | None = None, *, allow_future: bool = False
) -> Workday | None:
    """Serialize a business mutation against close/reopen and reject closed dates."""
    target_date = business_date or clinic_localdate()
    if target_date > clinic_localdate():
        if allow_future:
            return None
        raise WorkdayDateFuture("Business operations cannot be posted to a future workday.")
    workday = get_or_create_workday(business_date=target_date)
    if workday.state != Workday.State.OPEN:
        raise WorkdayStateConflict(
            "The selected workday is closed; reopen it before changing data."
        )
    return workday


@transaction.atomic
def assert_workdays_open_or_future(dates: list[date]) -> None:
    """Check up to eight distinct appointment dates in deterministic lock order."""
    if len(dates) > 8:
        raise WorkdayInputInvalid("At most eight business dates may be checked at once.")
    for target_date in sorted(set(dates)):
        assert_workday_open(target_date, allow_future=True)


def capture_treatment_financial_snapshot(
    *, treatment_item: Any, actor: Any
) -> TreatmentFinancialSnapshot:
    """Capture immutable treatment pricing/allocation facts after completion."""
    from dr_saadat.apps.treatments.models import TreatmentItem

    if treatment_item.status != TreatmentItem.Status.COMPLETED:
        raise WorkdayStateConflict(
            "Only a completed treatment item can be financially snapshotted."
        )

    gross = treatment_item.treatment_price_snapshot - treatment_item.discount_amount
    patient_share = treatment_item.patient_share
    insurer_share = treatment_item.insurance_share
    waiver = treatment_item.insurance_only_waiver_amount
    if gross != patient_share + insurer_share + waiver:
        raise WorkdayStateConflict("Treatment financial allocation does not balance.")

    snapshot, created = TreatmentFinancialSnapshot.objects.get_or_create(
        treatment_item=treatment_item,
        defaults={
            "treatment_session_id": treatment_item.session_id,
            "service_date": treatment_item.session.session_date,
            "treatment_name_snapshot": treatment_item.treatment_name_snapshot,
            "treatment_code_snapshot": treatment_item.treatment_code_snapshot,
            "gross_amount": gross,
            "patient_share": patient_share,
            "insurer_share": insurer_share,
            "insurance_only_waiver_amount": waiver,
            "insurance_only": treatment_item.insurance_only,
            "captured_by": actor,
        },
    )
    if not created and (
        snapshot.gross_amount != gross
        or snapshot.patient_share != patient_share
        or snapshot.insurer_share != insurer_share
        or snapshot.insurance_only_waiver_amount != waiver
    ):
        raise WorkdayStateConflict("The completed treatment's financial snapshot is immutable.")
    return snapshot


def _sum(queryset: QuerySet[Any], field: str) -> Any:
    return queryset.aggregate(total=Sum(field))["total"] or Decimal("0")


def capture_workday_totals(business_date: date) -> dict[str, int | str]:
    """Build the close snapshot from authoritative domain records, never request data."""
    from dr_saadat.apps.appointments.models import Appointment
    from dr_saadat.apps.finance.extra_models import (
        CashboxMovement,
        ClinicExpense,
        ClinicExpenseReversal,
    )
    from dr_saadat.apps.finance.models import PatientLedgerEntry
    from dr_saadat.apps.insurance.models import InsuranceReceipt
    from dr_saadat.apps.inventory.models import InventoryMovement
    from dr_saadat.apps.treatments.models import TreatmentItem
    from dr_saadat.apps.workforce.models import (
        PayrollPayment,
        ShiftDoctorAssignment,
        StaffAdvance,
        StaffAdvanceRepayment,
        StaffShift,
        StaffShiftVoidEvent,
    )

    appointments = Appointment.objects.filter(appointment_date=business_date)
    completed = TreatmentItem.objects.filter(
        session__session_date=business_date,
        status=TreatmentItem.Status.COMPLETED,
    )
    financial = TreatmentFinancialSnapshot.objects.filter(
        service_date=business_date,
        treatment_item__status=TreatmentItem.Status.COMPLETED,
    )
    clinic_zone = clinic_timezone()
    ledger = PatientLedgerEntry.objects.annotate(
        clinic_date=TruncDate("created_at", tzinfo=clinic_zone)
    ).filter(clinic_date=business_date)
    from dr_saadat.apps.finance.application.cashbox import active_patient_payment_tenders

    tenders = (
        active_patient_payment_tenders()
        .annotate(clinic_date=TruncDate("created_at", tzinfo=clinic_zone))
        .filter(clinic_date=business_date)
    )
    active_receipt_ids = tenders.values("ledger_entry_id")
    active_receipts = ledger.filter(entry_type=PatientLedgerEntry.EntryType.RECEIPT).filter(
        Q(payment_tender__isnull=True) | Q(pk__in=active_receipt_ids)
    )
    cashbox = CashboxMovement.objects.annotate(
        clinic_date=TruncDate("created_at", tzinfo=clinic_zone)
    ).filter(clinic_date=business_date)
    cashbox_before = CashboxMovement.objects.annotate(
        clinic_date=TruncDate("created_at", tzinfo=clinic_zone)
    ).filter(clinic_date__lt=business_date)
    receipts = InsuranceReceipt.objects.filter(received_date=business_date)
    expenses = ClinicExpense.objects.filter(expense_date=business_date)
    reversals = ClinicExpenseReversal.objects.filter(reversal_date=business_date)
    movements = InventoryMovement.objects.filter(movement_date=business_date)
    shifts = StaffShift.objects.filter(
        work_date=business_date,
        void_event__isnull=True,
    )
    voided_shifts = StaffShiftVoidEvent.objects.filter(shift__work_date=business_date)
    doctor_assignments = ShiftDoctorAssignment.objects.filter(shift__work_date=business_date)
    payroll_payments = PayrollPayment.objects.filter(payment_date=business_date)
    advances = StaffAdvance.objects.filter(issued_date=business_date)
    advance_repayments = StaffAdvanceRepayment.objects.filter(repayment_date=business_date)

    opening = movements.filter(kind=InventoryMovement.Kind.OPENING)
    inbound = movements.filter(kind=InventoryMovement.Kind.INBOUND)
    outbound = movements.filter(
        kind__in=(InventoryMovement.Kind.OUTBOUND, InventoryMovement.Kind.CONSUMPTION)
    )
    transfer_in = movements.filter(kind=InventoryMovement.Kind.TRANSFER_IN)
    transfer_out = movements.filter(kind=InventoryMovement.Kind.TRANSFER_OUT)
    adjustment = movements.filter(kind=InventoryMovement.Kind.ADJUSTMENT)
    expenses_cash = expenses.filter(payment_method=ClinicExpense.PaymentMethod.CASH)
    expenses_card = expenses.filter(payment_method=ClinicExpense.PaymentMethod.CARD)
    expenses_transfer = expenses.filter(payment_method=ClinicExpense.PaymentMethod.TRANSFER)
    expenses_other = expenses.filter(payment_method=ClinicExpense.PaymentMethod.OTHER)

    totals: dict[str, int | str] = {
        "appointment_count": appointments.count(),
        "appointment_scheduled_count": appointments.filter(
            status=Appointment.Status.SCHEDULED
        ).count(),
        "appointment_confirmed_count": appointments.filter(
            status=Appointment.Status.CONFIRMED
        ).count(),
        "appointment_attended_count": appointments.filter(
            status=Appointment.Status.ATTENDED
        ).count(),
        "appointment_cancelled_count": appointments.filter(
            status=Appointment.Status.CANCELLED
        ).count(),
        "appointment_no_show_count": appointments.filter(status=Appointment.Status.NO_SHOW).count(),
        "appointment_rescheduled_count": appointments.filter(
            status=Appointment.Status.RESCHEDULED
        ).count(),
        "staff_shift_count": shifts.count(),
        "staff_shift_present_count": shifts.filter(
            attendance_state=StaffShift.AttendanceState.PRESENT
        ).count(),
        "staff_shift_absent_count": shifts.filter(
            attendance_state=StaffShift.AttendanceState.ABSENT
        ).count(),
        "staff_shift_late_count": shifts.filter(
            attendance_state=StaffShift.AttendanceState.LATE
        ).count(),
        "staff_shift_leave_count": shifts.filter(
            attendance_state=StaffShift.AttendanceState.LEAVE
        ).count(),
        "staff_shift_holiday_count": shifts.filter(
            attendance_state=StaffShift.AttendanceState.HOLIDAY
        ).count(),
        "staff_shift_approved_count": shifts.filter(status=StaffShift.Status.APPROVED).count(),
        "staff_shift_pending_count": shifts.filter(status=StaffShift.Status.PENDING).count(),
        "staff_shift_rejected_count": shifts.filter(status=StaffShift.Status.REJECTED).count(),
        "staff_shift_voided_count": voided_shifts.count(),
        "staff_shift_overtime_minutes": int(_sum(shifts, "overtime_minutes")),
        "staff_doctor_assignment_count": doctor_assignments.count(),
        "payroll_payment_count": payroll_payments.count(),
        "payroll_payment_amount_rial": int(_sum(payroll_payments, "amount_rial")),
        "staff_advance_count": advances.count(),
        "staff_advance_amount_rial": int(_sum(advances, "amount_rial")),
        "staff_advance_repayment_count": advance_repayments.count(),
        "staff_advance_repayment_amount_rial": int(_sum(advance_repayments, "amount_rial")),
        "performed_treatment_count": completed.count(),
        "performed_treatment_without_financial_snapshot_count": completed.filter(
            workday_financial_snapshot__isnull=True
        ).count(),
        "treatment_gross_amount": str(_sum(financial, "gross_amount")),
        "treatment_patient_share": str(_sum(financial, "patient_share")),
        "treatment_insurer_share": str(_sum(financial, "insurer_share")),
        "patient_ledger_entry_count": ledger.count(),
        "patient_receipt_count": active_receipts.count(),
        "patient_receipt_amount_rial": int(
            _sum(
                active_receipts,
                "amount_rial",
            )
        ),
        "patient_payment_count": tenders.count(),
        "patient_payment_cash_rial": int(_sum(tenders, "cash_amount_rial")),
        "patient_payment_card_rial": int(_sum(tenders, "card_amount_rial")),
        "patient_payment_transfer_rial": int(_sum(tenders, "transfer_amount_rial")),
        "patient_payment_salary_rial": int(_sum(tenders, "salary_amount_rial")),
        "patient_payment_amount_rial": int(
            _sum(tenders, "cash_amount_rial")
            + _sum(tenders, "card_amount_rial")
            + _sum(tenders, "transfer_amount_rial")
            + _sum(tenders, "salary_amount_rial")
        ),
        "cashbox_in_rial": int(
            _sum(cashbox.filter(direction=CashboxMovement.Direction.IN), "amount_rial")
        ),
        "cashbox_out_rial": int(
            _sum(cashbox.filter(direction=CashboxMovement.Direction.OUT), "amount_rial")
        ),
        "cashbox_opening_balance_rial": int(
            _sum(cashbox_before.filter(direction=CashboxMovement.Direction.IN), "amount_rial")
            - _sum(cashbox_before.filter(direction=CashboxMovement.Direction.OUT), "amount_rial")
        ),
        "cashbox_net_change_rial": int(
            _sum(cashbox.filter(direction=CashboxMovement.Direction.IN), "amount_rial")
            - _sum(cashbox.filter(direction=CashboxMovement.Direction.OUT), "amount_rial")
        ),
        "cashbox_closing_balance_rial": int(
            _sum(cashbox_before.filter(direction=CashboxMovement.Direction.IN), "amount_rial")
            - _sum(cashbox_before.filter(direction=CashboxMovement.Direction.OUT), "amount_rial")
            + _sum(cashbox.filter(direction=CashboxMovement.Direction.IN), "amount_rial")
            - _sum(cashbox.filter(direction=CashboxMovement.Direction.OUT), "amount_rial")
        ),
        "insurance_receipt_count": receipts.count(),
        "insurance_receipt_amount_rial": int(_sum(receipts, "amount_rial")),
        "expense_count": expenses.count(),
        "expense_amount_rial": int(_sum(expenses, "amount_rial")),
        "expense_cash_rial": int(_sum(expenses_cash, "amount_rial")),
        "expense_card_rial": int(_sum(expenses_card, "amount_rial")),
        "expense_transfer_rial": int(_sum(expenses_transfer, "amount_rial")),
        "expense_other_rial": int(_sum(expenses_other, "amount_rial")),
        "expense_reversal_count": reversals.count(),
        "expense_reversal_amount_rial": int(_sum(reversals, "amount_rial")),
        "inventory_movement_count": movements.count(),
        "inventory_opening_quantity": str(_sum(opening, "quantity")),
        "inventory_inbound_quantity": str(_sum(inbound, "quantity")),
        "inventory_outbound_quantity": str(_sum(outbound, "quantity")),
        "inventory_transfer_in_quantity": str(_sum(transfer_in, "quantity")),
        "inventory_transfer_out_quantity": str(_sum(transfer_out, "quantity")),
        "inventory_adjustment_in_quantity": str(
            _sum(adjustment.filter(signed_quantity__gt=0), "quantity")
        ),
        "inventory_adjustment_out_quantity": str(
            _sum(adjustment.filter(signed_quantity__lt=0), "quantity")
        ),
        "inventory_adjustment_signed_quantity": str(_sum(adjustment, "signed_quantity")),
    }
    return totals


@transaction.atomic
def close_workday(
    *,
    actor: Any,
    business_date: date | None = None,
    cash_counted_rial: int | None = None,
    cash_variance_reason: str = "",
) -> tuple[Workday, WorkdayCloseSnapshot]:
    _require_manager(actor, "workday.close")
    target_date = business_date or clinic_localdate()
    if target_date > clinic_localdate():
        raise WorkdayDateFuture("A future workday cannot be closed.")

    workday = get_or_create_workday(business_date=target_date)
    workday = Workday.objects.select_for_update().get(pk=workday.pk)
    if workday.state != Workday.State.OPEN:
        raise WorkdayStateConflict("The workday is already closed.")

    totals = capture_workday_totals(target_date)
    if totals["performed_treatment_without_financial_snapshot_count"] != 0:
        raise WorkdayStateConflict(
            "The workday cannot close while completed treatments have no financial snapshot."
        )
    reconciliation: dict[str, int | str | None]
    if cash_counted_rial is not None:
        if (
            isinstance(cash_counted_rial, bool)
            or not isinstance(cash_counted_rial, int)
            or cash_counted_rial < 0
            or cash_counted_rial > 9_223_372_036_854_775_807
        ):
            raise WorkdayInputInvalid(
                "The physical cash count must be a non-negative whole Rial integer."
            )
        reason = cash_variance_reason.strip() if isinstance(cash_variance_reason, str) else ""
        if len(reason) > 500:
            raise WorkdayInputInvalid("The cash variance reason cannot exceed 500 characters.")
        expected_cash = int(totals["cashbox_closing_balance_rial"])
        variance = cash_counted_rial - expected_cash
        if variance and len(reason) < 3:
            raise WorkdayInputInvalid(
                "A variance reason of at least 3 characters is required when physical cash differs."
            )
        if not variance and reason:
            raise WorkdayInputInvalid(
                "A cash variance reason is not accepted when the count balances."
            )
        reconciliation = {
            "cashbox_counted_rial": cash_counted_rial,
            "cashbox_variance_rial": variance,
            "cashbox_reconciliation_status": (
                "balanced" if variance == 0 else "over" if variance > 0 else "short"
            ),
            "cashbox_variance_reason": reason,
        }
    else:
        if cash_variance_reason:
            raise WorkdayInputInvalid("A physical cash count is required with a variance reason.")
        reconciliation = {
            "cashbox_counted_rial": None,
            "cashbox_variance_rial": None,
            "cashbox_reconciliation_status": "not_counted",
            "cashbox_variance_reason": "",
        }

    latest_version = workday.snapshots.aggregate(latest=Max("version"))["latest"] or 0
    version = latest_version + 1
    snapshot = WorkdayCloseSnapshot.objects.create(
        workday=workday,
        version=version,
        totals={**totals, **reconciliation},
        totals_sha256="",
        captured_by=actor,
    )
    workday.state = Workday.State.CLOSED
    workday.closed_at = timezone.now()
    workday.closed_by = actor
    workday.closed_by_label_snapshot = _actor_label(actor)
    workday.reopened_by = None
    workday.reopen_reason = ""
    workday.save(
        update_fields=(
            "state",
            "closed_at",
            "closed_by",
            "closed_by_label_snapshot",
            "reopened_by",
            "reopen_reason",
            "updated_at",
        )
    )
    _append_event(
        workday=workday,
        kind=WorkdayEvent.Kind.CLOSED,
        previous_state=Workday.State.OPEN,
        new_state=Workday.State.CLOSED,
        actor=actor,
        actor_label=workday.closed_by_label_snapshot,
        snapshot_version=version,
    )
    return workday, snapshot


@transaction.atomic
def reopen_workday(*, actor: Any, business_date: date, reason: str) -> Workday:
    _require_manager(actor, "workday.reopen")
    if not isinstance(reason, str):
        raise WorkdayInputInvalid("A reopening reason is required.")
    normalized_reason = reason.strip()
    if len(normalized_reason) < 3 or len(normalized_reason) > 500:
        raise WorkdayInputInvalid("The reopening reason must contain 3 to 500 characters.")

    workday = Workday.objects.select_for_update().filter(business_date=business_date).first()
    if workday is None:
        raise WorkdayNotFound("The requested workday does not exist.")
    if workday.state != Workday.State.CLOSED:
        raise WorkdayStateConflict("Only a closed workday can be reopened.")
    latest_version = workday.snapshots.aggregate(latest=Max("version"))["latest"]
    if latest_version is None:
        raise WorkdayStateConflict("The closed workday has no immutable close snapshot.")

    workday.state = Workday.State.OPEN
    workday.reopened_by = actor
    workday.reopen_reason = normalized_reason
    workday.save(update_fields=("state", "reopened_by", "reopen_reason", "updated_at"))
    _append_event(
        workday=workday,
        kind=WorkdayEvent.Kind.REOPENED,
        previous_state=Workday.State.CLOSED,
        new_state=Workday.State.OPEN,
        actor=actor,
        actor_label=_actor_label(actor),
        reason=normalized_reason,
        snapshot_version=latest_version,
    )
    return workday
