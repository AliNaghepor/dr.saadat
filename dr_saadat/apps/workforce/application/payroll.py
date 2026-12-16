"""Transactional workforce payroll operations and immutable ledger services."""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID, uuid4

from django.db import IntegrityError, connection, transaction
from django.db.models import Q, Sum
from django.utils import timezone

from dr_saadat.apps.clinic.application.timezone import clinic_localdate
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.finance.application.cashbox import (
    CashboxDuplicateSource,
    CashboxInputInvalid,
    CashboxReferenceUnavailable,
    record_staff_payroll_expense,
)
from dr_saadat.apps.workdays.application.commands import assert_workday_open
from dr_saadat.apps.workforce.models import (
    Doctor,
    PayrollAdjustment,
    PayrollPayment,
    PayrollPeriod,
    PayrollStatement,
    PayrollStatementRevisionEvent,
    ShiftDoctorAssignment,
    StaffAdvance,
    StaffAdvanceRepayment,
    StaffCompensationTerm,
    StaffMember,
    StaffShift,
    StaffShiftVoidEvent,
)

PERIOD_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_RIAL = 9_223_372_036_854_775_807


def _period_key(value: str) -> str:
    if not isinstance(value, str) or not PERIOD_RE.fullmatch(value):
        raise ValueError("period_key must use YYYY-MM format.")
    return value


def _positive_amount(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("amount_rial must be a positive integer.")
    try:
        amount = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("amount_rial must be a positive integer.") from exc
    if str(amount) != str(value).strip() or amount <= 0 or amount > MAX_RIAL:
        raise ValueError("amount_rial must be a positive integer within the supported range.")
    return amount


def _non_negative_amount(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("Amount must be a non-negative integer.")
    try:
        amount = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Amount must be a non-negative integer.") from exc
    if str(amount) != str(value).strip() or amount < 0 or amount > MAX_RIAL:
        raise ValueError("Amount must be a non-negative integer within the supported range.")
    return amount


@transaction.atomic
def create_compensation_term(
    *,
    actor: Any,
    staff_id: UUID,
    effective_from: date,
    effective_to: date | None,
    compensation_model: str,
    base_amount_rial: Any,
    overtime_rate_rial: Any,
    reason: str,
) -> StaffCompensationTerm:
    base = _non_negative_amount(base_amount_rial)
    overtime = _non_negative_amount(overtime_rate_rial)
    if effective_to is not None and effective_to < effective_from:
        raise ValueError("effective_to cannot be earlier than effective_from.")
    if compensation_model not in StaffCompensationTerm.CompensationModel.values:
        raise ValueError("Unsupported compensation model.")
    reason = reason.strip()
    if not 3 <= len(reason) <= 500:
        raise ValueError("A reason between 3 and 500 characters is required.")
    affected_periods = PayrollPeriod.objects.select_for_update().filter(
        end_date__gte=effective_from,
    )
    if effective_to is not None:
        affected_periods = affected_periods.filter(start_date__lte=effective_to)
    locked_periods = list(affected_periods.order_by("pk"))
    if any(period.status != PayrollPeriod.Status.DRAFT for period in locked_periods):
        raise Conflict("Compensation terms cannot change a period whose payroll has been issued.")
    staff = (
        StaffMember.objects.select_for_update()
        .filter(
            pk=staff_id,
            status=StaffMember.Status.ACTIVE,
        )
        .first()
    )
    if staff is None:
        raise ValueError("An active staff member is required.")
    try:
        return StaffCompensationTerm.objects.create(
            staff=staff,
            effective_from=effective_from,
            effective_to=effective_to,
            compensation_model=compensation_model,
            base_amount_rial=base,
            overtime_rate_rial=overtime,
            reason=reason,
            created_by=actor,
        )
    except IntegrityError as exc:
        raise Conflict("The compensation term overlaps an existing agreement.") from exc


@transaction.atomic
def record_shift(
    *,
    actor: Any,
    staff_id: UUID,
    work_date: date,
    start_time: time,
    end_time: time,
    attendance_state: str,
    overtime_minutes: int = 0,
    notes: str = "",
    doctor_ids: list[UUID] | None = None,
) -> StaffShift:
    assert_workday_open(work_date)
    locked_periods = list(
        PayrollPeriod.objects.select_for_update()
        .filter(
            start_date__lte=work_date,
            end_date__gte=work_date,
        )
        .order_by("pk")
    )
    if any(period.status != PayrollPeriod.Status.DRAFT for period in locked_periods):
        raise Conflict("Shifts cannot be added after the covering payroll period is issued.")
    staff = StaffMember.objects.select_for_update().filter(pk=staff_id).first()
    if staff is None or staff.status != StaffMember.Status.ACTIVE:
        raise ValueError("An active staff member is required.")
    if staff.start_date is not None and work_date < staff.start_date:
        raise ValueError("Shift date cannot precede the staff employment start date.")
    if staff.end_date is not None and work_date > staff.end_date:
        raise ValueError("Shift date cannot follow the staff employment end date.")
    if end_time == start_time:
        raise ValueError("Shift start and end times must differ.")
    if attendance_state not in StaffShift.AttendanceState.values:
        raise ValueError("Unsupported attendance state.")
    if isinstance(overtime_minutes, bool) or not 0 <= int(overtime_minutes) <= 1440:
        raise ValueError("overtime_minutes must be between 0 and 1440.")
    if attendance_state not in {
        StaffShift.AttendanceState.PRESENT,
        StaffShift.AttendanceState.LATE,
    } and int(overtime_minutes):
        raise ValueError("Overtime can only be recorded for present or late attendance.")
    if len(notes) > 2000:
        raise ValueError("notes cannot exceed 2000 characters.")
    requested_ids = list(doctor_ids or [])
    if requested_ids and attendance_state not in {
        StaffShift.AttendanceState.PRESENT,
        StaffShift.AttendanceState.LATE,
    }:
        raise ValueError("Doctor assignments require present or late attendance.")
    try:
        shift = StaffShift.objects.create(
            staff=staff,
            staff_name_snapshot=staff.full_name,
            work_date=work_date,
            start_time=start_time,
            end_time=end_time,
            attendance_state=attendance_state,
            overtime_minutes=int(overtime_minutes),
            notes=notes,
            created_by=actor,
        )
    except IntegrityError as exc:
        raise Conflict("This shift overlaps another active shift for the staff member.") from exc
    ids = list(dict.fromkeys(requested_ids))
    if len(ids) != len(requested_ids):
        raise ValueError("A doctor can only be assigned once to a shift.")
    if len(ids) > 2:
        raise ValueError("A staff shift can be assigned to at most two doctors.")
    if ids:
        doctors_by_id = {
            doctor.pk: doctor
            for doctor in Doctor.objects.select_for_update().filter(pk__in=ids, is_active=True)
        }
        if len(doctors_by_id) != len(ids):
            raise ValueError("Every assigned doctor must be an active doctor profile.")
        doctors = [doctors_by_id[doctor_id] for doctor_id in ids]
        for order, doctor in enumerate(doctors, start=1):
            ShiftDoctorAssignment.objects.create(
                shift=shift,
                doctor=doctor,
                assignment_order=order,
                doctor_name_snapshot=f"{doctor.first_name} {doctor.last_name}".strip(),
            )
    return shift


@transaction.atomic
def void_shift(*, actor: Any, shift_id: UUID, reason: str) -> StaffShiftVoidEvent:
    shift = StaffShift.objects.select_for_update().filter(pk=shift_id).first()
    if shift is None:
        raise ValueError("Shift not found.")
    assert_workday_open(shift.work_date)
    locked_periods = list(
        PayrollPeriod.objects.select_for_update()
        .filter(
            start_date__lte=shift.work_date,
            end_date__gte=shift.work_date,
        )
        .order_by("pk")
    )
    if any(period.status != PayrollPeriod.Status.DRAFT for period in locked_periods):
        raise Conflict("Shifts cannot be corrected after the covering payroll period is issued.")
    if hasattr(shift, "void_event"):
        raise Conflict("This shift has already been voided.")
    reason = reason.strip()
    if len(reason) < 3 or len(reason) > 1000:
        raise ValueError("A correction reason between 3 and 1000 characters is required.")
    return StaffShiftVoidEvent.objects.create(shift=shift, reason=reason, created_by=actor)


@transaction.atomic
def add_adjustment(
    *,
    actor: Any,
    staff_id: UUID,
    period_key: str,
    direction: str,
    category_code: str,
    amount_rial: Any,
    reason: str,
    request_id: UUID | None = None,
) -> PayrollAdjustment:
    key = _period_key(period_key)
    if direction not in PayrollAdjustment.Direction.values:
        raise ValueError("Unsupported adjustment direction.")
    amount = _positive_amount(amount_rial)
    category_code = category_code.strip()
    reason = reason.strip()
    if not 2 <= len(category_code) <= 80 or not 3 <= len(reason) <= 1000:
        raise ValueError("A valid category and reason are required.")
    period = PayrollPeriod.objects.select_for_update().filter(period_key=key).first()
    if period is None:
        raise ValueError("Create the payroll period before adding adjustments.")
    if period.status != PayrollPeriod.Status.DRAFT:
        raise Conflict("Adjustments cannot be added after payroll has been issued.")
    staff = StaffMember.objects.filter(pk=staff_id).first()
    if staff is None:
        raise ValueError("Staff member not found.")
    adjustment_id = request_id or uuid4()
    if PayrollAdjustment.objects.filter(pk=adjustment_id).exists():
        raise Conflict("Payroll adjustment request already recorded.")
    return PayrollAdjustment.objects.create(
        pk=adjustment_id,
        staff=staff,
        period_key=key,
        direction=direction,
        category_code=category_code,
        amount_rial=amount,
        reason=reason,
        created_by=actor,
    )


@transaction.atomic
def create_period(
    *, actor: Any, period_key: str, start_date: date, end_date: date
) -> PayrollPeriod:
    key = _period_key(period_key)
    if end_date < start_date:
        raise ValueError("end_date cannot be earlier than start_date.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [7_351_204_806])
    if PayrollPeriod.objects.filter(period_key=key).exists():
        raise Conflict("A payroll period with this key already exists.")
    if PayrollPeriod.objects.filter(start_date__lte=end_date, end_date__gte=start_date).exists():
        raise Conflict("Payroll periods cannot overlap; a shift must belong to at most one period.")
    try:
        return PayrollPeriod.objects.create(
            period_key=key,
            start_date=start_date,
            end_date=end_date,
            created_by=actor,
        )
    except IntegrityError as exc:
        raise Conflict("A payroll period with this key already exists.") from exc


def _shift_minutes(shift: StaffShift) -> int:
    start = datetime.combine(shift.work_date, shift.start_time)
    end = datetime.combine(shift.work_date, shift.end_time)
    if end <= start:
        end += timedelta(days=1)
    return int((end - start).total_seconds() // 60)


@transaction.atomic
def issue_period(*, actor: Any, period_id: UUID) -> list[PayrollStatement]:
    period = PayrollPeriod.objects.select_for_update().filter(pk=period_id).first()
    if period is None:
        raise ValueError("Payroll period not found.")
    if period.status != PayrollPeriod.Status.DRAFT:
        raise Conflict("Only a draft payroll period can be issued.")
    existing = PayrollStatement.objects.filter(period=period)
    if existing.exists():
        raise Conflict("This period already has statements; revision workflow is not enabled yet.")
    staff_members = list(
        StaffMember.objects.select_for_update()
        .filter(status=StaffMember.Status.ACTIVE)
        .order_by("pk")
    )
    if not staff_members:
        raise Conflict("There are no active staff members to pay.")
    issued = []
    for staff in staff_members:
        terms = (
            StaffCompensationTerm.objects.filter(
                staff=staff,
                effective_from__lte=period.start_date,
            )
            .filter(models_q_term_valid(period.end_date))
            .order_by("-effective_from", "-created_at")
        )
        term = terms.first()
        if term is None:
            raise Conflict(
                f"Missing compensation term covering the full period for {staff.full_name}."
            )
        if StaffCompensationTerm.objects.filter(
            staff=staff, effective_from__gt=period.start_date, effective_from__lte=period.end_date
        ).exists():
            raise Conflict(f"Compensation changes during the payroll period for {staff.full_name}.")
        shifts = list(
            StaffShift.objects.filter(
                staff=staff,
                status=StaffShift.Status.APPROVED,
                work_date__range=(period.start_date, period.end_date),
            )
            .exclude(void_event__isnull=False)
            .prefetch_related("doctor_assignments")
        )
        present = [
            shift
            for shift in shifts
            if shift.attendance_state
            in {
                StaffShift.AttendanceState.PRESENT,
                StaffShift.AttendanceState.LATE,
            }
        ]
        worked_minutes = sum(_shift_minutes(shift) for shift in present)
        overtime_minutes = sum(shift.overtime_minutes for shift in present)
        shift_units = sum(max(shift.doctor_assignments.count(), 1) for shift in present)
        base = int(term.base_amount_rial)
        overtime = 0
        if term.compensation_model == StaffCompensationTerm.CompensationModel.FIXED:
            base_pay = base
        elif term.compensation_model == StaffCompensationTerm.CompensationModel.FIXED_OVERTIME:
            base_pay = base
            overtime = (int(term.overtime_rate_rial) * overtime_minutes) // 60
        elif term.compensation_model == StaffCompensationTerm.CompensationModel.HOURLY:
            base_pay = (base * worked_minutes) // 60
        elif term.compensation_model == StaffCompensationTerm.CompensationModel.SHIFT:
            base_pay = base * shift_units
        else:
            raise Conflict("Unsupported staff compensation model.")
        adjustments = list(
            PayrollAdjustment.objects.filter(staff=staff, period_key=period.period_key)
        )
        additions = sum(
            x.amount_rial
            for x in adjustments
            if x.direction == PayrollAdjustment.Direction.ADDITION
        )
        deductions = sum(
            x.amount_rial
            for x in adjustments
            if x.direction == PayrollAdjustment.Direction.DEDUCTION
        )
        gross = base_pay + overtime + additions
        if deductions > gross:
            raise Conflict(f"Payroll deductions exceed gross pay for {staff.full_name}.")
        net = gross - deductions
        if max(gross, net, base_pay, overtime, additions, deductions) > MAX_RIAL:
            raise Conflict("Payroll amount exceeds the supported integer range.")
        lines = [
            {"code": "base_pay", "amount_rial": str(base_pay)},
            {"code": "overtime_pay", "amount_rial": str(overtime)},
        ]
        lines.extend(
            {
                "adjustment_id": str(item.pk),
                "code": item.category_code,
                "direction": item.direction,
                "amount_rial": str(item.amount_rial),
                "reason": item.reason,
            }
            for item in adjustments
        )
        statement = PayrollStatement.objects.create(
            period=period,
            staff=staff,
            revision=1,
            staff_name_snapshot=staff.full_name,
            position_snapshot=staff.position_code,
            compensation_snapshot={
                "model": term.compensation_model,
                "effective_from": term.effective_from.isoformat(),
                "effective_to": term.effective_to.isoformat() if term.effective_to else None,
                "base_amount_rial": str(term.base_amount_rial),
                "overtime_rate_rial": str(term.overtime_rate_rial),
            },
            attendance_snapshot={
                "approved_shift_count": len(shifts),
                "paid_shift_units": shift_units,
                "worked_minutes": worked_minutes,
                "overtime_minutes": overtime_minutes,
            },
            lines_snapshot=lines,
            gross_amount_rial=gross,
            deduction_amount_rial=deductions,
            net_amount_rial=net,
            issued_by=actor,
        )
        issued.append(statement)
    period.status = PayrollPeriod.Status.ISSUED
    period.issued_by = actor
    period.issued_at = timezone.now()
    period.save(update_fields=["status", "issued_by", "issued_at"])
    return issued


def models_q_term_valid(end_date: date) -> Q:
    return Q(effective_to__isnull=True) | Q(effective_to__gte=end_date)


@transaction.atomic
def record_payment(
    *,
    actor: Any,
    statement_id: UUID,
    amount_rial: Any,
    payment_method: str,
    payment_date: date,
    tracking_reference: str = "",
    payment_channel_id: UUID | None = None,
    request_id: UUID | None = None,
) -> tuple[PayrollPayment, int]:
    assert_workday_open(payment_date)
    amount = _positive_amount(amount_rial)
    if payment_method not in PayrollPayment.Method.values:
        raise ValueError("Unsupported payment method.")
    reference = tracking_reference.strip()
    if len(reference) > 120:
        raise ValueError("tracking_reference cannot exceed 120 characters.")
    statement = PayrollStatement.objects.select_for_update().filter(pk=statement_id).first()
    if statement is None:
        raise ValueError("Payroll statement not found.")
    if PayrollStatement.objects.filter(supersedes=statement).exists():
        raise Conflict(
            "A superseded payroll statement cannot receive payments; use the latest revision."
        )
    if payment_date < clinic_localdate(statement.issued_at):
        raise ValueError("Payment date cannot precede the payroll statement issue date.")
    paid = statement.payments.aggregate(total=Sum("amount_rial"))["total"] or 0
    outstanding = statement.net_amount_rial - paid
    if outstanding <= 0:
        raise Conflict("This payroll statement is already fully paid.")
    if amount > outstanding:
        raise Conflict("Payment exceeds the outstanding payroll balance.")
    payment_id = request_id or uuid4()
    if PayrollPayment.objects.filter(pk=payment_id).exists():
        raise Conflict("Payroll payment request already recorded.")
    try:
        expense, _movement = record_staff_payroll_expense(
            expense_date=payment_date,
            amount_rial=amount,
            payment_method=payment_method,
            actor=actor,
            source_key=f"staff-payroll-payment:{payment_id}",
            payee=statement.staff_name_snapshot,
            payment_channel_id=payment_channel_id,
            payment_reference=reference,
        )
    except CashboxDuplicateSource as exc:
        raise Conflict(str(exc)) from exc
    except (CashboxInputInvalid, CashboxReferenceUnavailable) as exc:
        raise ValueError(str(exc)) from exc

    payment = PayrollPayment.objects.create(
        pk=payment_id,
        statement=statement,
        expense=expense,
        amount_rial=amount,
        payment_method=payment_method,
        payment_date=payment_date,
        tracking_reference=reference,
        created_by=actor,
    )
    return payment, outstanding - amount


@transaction.atomic
def issue_advance(
    *,
    actor: Any,
    staff_id: UUID,
    amount_rial: Any,
    reason: str,
    issued_date: date,
    request_id: UUID | None = None,
    payment_method: str = "cash",
    payment_channel_id: UUID | None = None,
    tracking_reference: str = "",
) -> StaffAdvance:
    assert_workday_open(issued_date)
    amount = _positive_amount(amount_rial)
    reason = reason.strip()
    if not 3 <= len(reason) <= 500:
        raise ValueError("A reason between 3 and 500 characters is required.")
    staff = StaffMember.objects.select_for_update().filter(pk=staff_id).first()
    if staff is None or staff.status != StaffMember.Status.ACTIVE:
        raise ValueError("An active staff member is required.")
    advance_id = request_id or uuid4()
    if StaffAdvance.objects.filter(pk=advance_id).exists():
        raise Conflict("Staff advance request already recorded.")
    try:
        expense, _movement = record_staff_payroll_expense(
            expense_date=issued_date,
            amount_rial=amount,
            payment_method=payment_method,
            actor=actor,
            source_key=f"staff-advance:{advance_id}",
            payee=staff.full_name,
            payment_channel_id=payment_channel_id,
            payment_reference=tracking_reference,
            expense_category="Staff advance",
            expense_description=reason,
        )
    except CashboxDuplicateSource as exc:
        raise Conflict(str(exc)) from exc
    except (CashboxInputInvalid, CashboxReferenceUnavailable) as exc:
        raise ValueError(str(exc)) from exc
    return StaffAdvance.objects.create(
        pk=advance_id,
        expense=expense,
        staff=staff,
        amount_rial=amount,
        reason=reason,
        issued_date=issued_date,
        created_by=actor,
    )


@transaction.atomic
def repay_advance(
    *,
    actor: Any,
    advance_id: UUID,
    amount_rial: Any,
    period_key: str,
    repayment_date: date,
    request_id: UUID | None = None,
) -> tuple[StaffAdvanceRepayment, int]:
    key = _period_key(period_key)
    assert_workday_open(repayment_date)
    amount = _positive_amount(amount_rial)
    advance = StaffAdvance.objects.select_for_update().filter(pk=advance_id).first()
    if advance is None:
        raise ValueError("Staff advance not found.")
    if advance.expense_id is None:
        raise Conflict(
            "Historical advance requires financial reconciliation before further deductions."
        )
    period = PayrollPeriod.objects.select_for_update().filter(period_key=key).first()
    if period is None or period.status != PayrollPeriod.Status.DRAFT:
        raise Conflict("Advance repayment requires an existing draft payroll period.")
    if (
        repayment_date < advance.issued_date
        or not period.start_date <= repayment_date <= period.end_date
    ):
        raise ValueError(
            "Repayment date must be within the payroll period and after the advance date."
        )
    paid = advance.repayments.aggregate(total=Sum("amount_rial"))["total"] or 0
    outstanding = advance.amount_rial - paid
    adjustment_id = request_id or uuid4()
    if PayrollAdjustment.objects.filter(pk=adjustment_id).exists():
        raise Conflict("Advance deduction request already recorded.")
    if amount > outstanding:
        raise Conflict("Repayment exceeds the outstanding advance balance.")
    repayment = StaffAdvanceRepayment.objects.create(
        advance=advance,
        amount_rial=amount,
        period_key=key,
        repayment_date=repayment_date,
        created_by=actor,
    )
    PayrollAdjustment.objects.create(
        pk=adjustment_id,
        staff=advance.staff,
        period_key=key,
        direction=PayrollAdjustment.Direction.DEDUCTION,
        category_code="advance_repayment",
        amount_rial=amount,
        reason=f"Repayment of staff advance {advance.pk}",
        created_by=actor,
    )
    return repayment, outstanding - amount


@transaction.atomic
def revise_payroll_statement(
    *,
    actor: Any,
    statement_id: UUID,
    direction: str,
    amount_rial: Any,
    reason: str,
) -> tuple[PayrollStatement, PayrollStatement]:
    """Append a corrected revision for an unpaid statement without mutating history."""
    amount = _positive_amount(amount_rial)
    if direction not in {
        PayrollAdjustment.Direction.ADDITION,
        PayrollAdjustment.Direction.DEDUCTION,
    }:
        raise ValueError("Correction direction must be addition or deduction.")
    normalized_reason = reason.strip()
    if not 3 <= len(normalized_reason) <= 1000:
        raise ValueError("A correction reason between 3 and 1000 characters is required.")
    previous = (
        PayrollStatement.objects.select_for_update()
        .select_related("period", "staff")
        .filter(pk=statement_id)
        .first()
    )
    if previous is None:
        raise ValueError("Payroll statement not found.")
    if PayrollStatement.objects.filter(supersedes=previous).exists():
        raise Conflict("Only the latest payroll statement revision can be corrected.")
    if previous.revision >= 32767:
        raise Conflict("The payroll statement revision limit has been reached.")
    if PayrollPayment.objects.filter(
        statement__period_id=previous.period_id, statement__staff_id=previous.staff_id
    ).exists():
        raise Conflict("A payroll statement with any recorded payment cannot be corrected.")
    gross = previous.gross_amount_rial
    deductions = previous.deduction_amount_rial
    if direction == PayrollAdjustment.Direction.ADDITION:
        gross += amount
    else:
        deductions += amount
    if deductions > gross:
        raise Conflict("Payroll corrections cannot make deductions exceed gross pay.")
    if max(gross, deductions) > MAX_RIAL:
        raise Conflict("Corrected payroll amount exceeds the supported integer range.")
    lines = list(previous.lines_snapshot)
    lines.append(
        {
            "code": "statement_correction",
            "direction": direction,
            "amount_rial": str(amount),
            "reason": normalized_reason,
            "supersedes_statement_id": str(previous.pk),
        }
    )
    replacement = PayrollStatement.objects.create(
        period=previous.period,
        staff=previous.staff,
        revision=previous.revision + 1,
        supersedes=previous,
        staff_name_snapshot=previous.staff_name_snapshot,
        position_snapshot=previous.position_snapshot,
        compensation_snapshot=previous.compensation_snapshot,
        attendance_snapshot=previous.attendance_snapshot,
        lines_snapshot=lines,
        gross_amount_rial=gross,
        deduction_amount_rial=deductions,
        net_amount_rial=gross - deductions,
        issued_by=actor,
    )
    PayrollStatementRevisionEvent.objects.create(
        previous_statement=previous,
        replacement_statement=replacement,
        reason=normalized_reason,
        created_by=actor,
    )
    return previous, replacement
