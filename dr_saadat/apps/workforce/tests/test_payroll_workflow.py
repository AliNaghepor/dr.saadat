"""Payroll, shift attendance, adjustments and staged payment workflows."""

from datetime import UTC, date, datetime, time
from typing import Any

import pytest
from django.db import IntegrityError, transaction

from dr_saadat.apps.clinic.models import ClinicProfile, Installation
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.finance.models import CashboxMovement, ClinicExpense, PaymentChannel
from dr_saadat.apps.workforce.application.payroll import (
    add_adjustment,
    create_period,
    issue_advance,
    issue_period,
    record_payment,
    record_shift,
    repay_advance,
    void_shift,
)
from dr_saadat.apps.workforce.models import (
    Doctor,
    PayrollPayment,
    PayrollStatement,
    StaffAdvanceRepayment,
    StaffCompensationTerm,
    StaffMember,
    StaffShift,
    StaffShiftVoidEvent,
)


@pytest.fixture
def payroll_context() -> tuple[Any, StaffMember]:
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(
        username="payroll-workflow-owner",
        password="Strong-test-password-123",
    )
    staff = StaffMember.objects.create(
        full_name="Payroll Assistant",
        position_code="assistant",
        created_by=user,
        updated_by=user,
    )
    return user, staff


@pytest.mark.django_db
def test_shift_payroll_counts_two_doctor_assignments_as_two_shift_units(
    payroll_context: tuple[Any, StaffMember],
) -> None:
    user, staff = payroll_context
    doctor_one = Doctor.objects.create(
        first_name="Doctor", last_name="One", created_by=user, updated_by=user
    )
    doctor_two = Doctor.objects.create(
        first_name="Doctor", last_name="Two", created_by=user, updated_by=user
    )
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.SHIFT,
        base_amount_rial=10_000,
        reason="Per shift compensation",
        created_by=user,
    )
    period = create_period(
        actor=user,
        period_key="2026-02",
        start_date=date(2026, 2, 1),
        end_date=date(2026, 2, 28),
    )
    shift = record_shift(
        actor=user,
        staff_id=staff.pk,
        work_date=date(2026, 2, 10),
        start_time=time(20, 0),
        end_time=time(22, 0),
        attendance_state=StaffShift.AttendanceState.PRESENT,
        overtime_minutes=0,
        doctor_ids=[doctor_one.pk, doctor_two.pk],
    )

    statements = issue_period(actor=user, period_id=period.pk)

    assert len(statements) == 1
    assert statements[0].attendance_snapshot["paid_shift_units"] == 2
    assert statements[0].gross_amount_rial == 20_000
    assert shift.doctor_assignments.count() == 2


@pytest.mark.django_db
def test_hourly_payroll_uses_actual_minutes_and_fixed_overtime_uses_separate_rate(
    payroll_context: tuple[Any, StaffMember],
) -> None:
    user, staff = payroll_context
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.HOURLY,
        base_amount_rial=6_000,
        reason="Hourly compensation",
        created_by=user,
    )
    period = create_period(
        actor=user,
        period_key="2026-03",
        start_date=date(2026, 3, 1),
        end_date=date(2026, 3, 31),
    )
    record_shift(
        actor=user,
        staff_id=staff.pk,
        work_date=date(2026, 3, 5),
        start_time=time(8, 0),
        end_time=time(9, 30),
        attendance_state=StaffShift.AttendanceState.LATE,
    )
    statement = issue_period(actor=user, period_id=period.pk)[0]
    assert statement.gross_amount_rial == 9_000

    other_user = user
    other_staff = StaffMember.objects.create(
        full_name="Overtime Assistant",
        position_code="assistant",
        created_by=other_user,
        updated_by=other_user,
    )
    StaffCompensationTerm.objects.create(
        staff=other_staff,
        effective_from=date(2026, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED_OVERTIME,
        base_amount_rial=100_000,
        overtime_rate_rial=1_200,
        reason="Fixed salary and overtime rate",
        created_by=user,
    )
    second_period = create_period(
        actor=user,
        period_key="2026-04",
        start_date=date(2026, 4, 1),
        end_date=date(2026, 4, 30),
    )
    record_shift(
        actor=user,
        staff_id=other_staff.pk,
        work_date=date(2026, 4, 5),
        start_time=time(8, 0),
        end_time=time(16, 0),
        attendance_state=StaffShift.AttendanceState.PRESENT,
        overtime_minutes=30,
    )
    statements = issue_period(actor=user, period_id=second_period.pk)
    overtime_statement = next(item for item in statements if item.staff_id == other_staff.pk)
    assert overtime_statement.gross_amount_rial == 100_600


@pytest.mark.django_db
def test_adjustments_are_included_in_issued_payroll_snapshot(
    payroll_context: tuple[Any, StaffMember],
) -> None:
    user, staff = payroll_context
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
        base_amount_rial=100_000,
        reason="Monthly compensation",
        created_by=user,
    )
    period = create_period(
        actor=user,
        period_key="2026-05",
        start_date=date(2026, 5, 1),
        end_date=date(2026, 5, 31),
    )
    add_adjustment(
        actor=user,
        staff_id=staff.pk,
        period_key=period.period_key,
        direction="addition",
        category_code="bonus",
        amount_rial=10_000,
        reason="Performance bonus",
    )
    add_adjustment(
        actor=user,
        staff_id=staff.pk,
        period_key=period.period_key,
        direction="deduction",
        category_code="penalty",
        amount_rial=5_000,
        reason="Documented deduction",
    )

    statement = issue_period(actor=user, period_id=period.pk)[0]

    assert statement.gross_amount_rial == 110_000
    assert statement.deduction_amount_rial == 5_000
    assert statement.net_amount_rial == 105_000
    assert len(statement.lines_snapshot) == 4


@pytest.mark.django_db
def test_payroll_statement_accepts_multiple_partial_payments_and_rejects_overpayment(
    payroll_context: tuple[Any, StaffMember], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "dr_saadat.apps.workdays.application.commands.clinic_localdate",
        lambda: date(2027, 6, 25),
    )
    user, staff = payroll_context
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
        base_amount_rial=30_000,
        reason="Monthly compensation",
        created_by=user,
    )
    period = create_period(
        actor=user,
        period_key="2027-06",
        start_date=date(2027, 6, 1),
        end_date=date(2027, 6, 30),
    )
    statement = issue_period(actor=user, period_id=period.pk)[0]

    first, first_balance = record_payment(
        actor=user,
        statement_id=statement.pk,
        amount_rial=10_000,
        payment_method=PayrollPayment.Method.CASH,
        payment_date=date(2027, 6, 20),
    )
    bank_channel = PaymentChannel.objects.create(
        name="Payroll Bank Account",
        channel_type=PaymentChannel.ChannelType.BANK_ACCOUNT,
        bank_name="Test Bank",
        created_by=user,
        updated_by=user,
    )
    second, second_balance = record_payment(
        actor=user,
        statement_id=statement.pk,
        amount_rial=15_000,
        payment_method=PayrollPayment.Method.TRANSFER,
        payment_date=date(2027, 6, 25),
        tracking_reference="BANK-REF-02",
        payment_channel_id=bank_channel.pk,
    )

    assert first_balance == 20_000
    assert second_balance == 5_000
    assert statement.payments.count() == 2
    assert first.expense.category_label == "Staff payroll"
    assert first.expense.payee_label == statement.staff_name_snapshot
    assert first.expense.amount_rial == first.amount_rial
    assert CashboxMovement.objects.filter(
        expense=first.expense,
        direction=CashboxMovement.Direction.OUT,
        movement_type=CashboxMovement.MovementType.CLINIC_EXPENSE,
    ).exists()
    assert second.expense.payment_channel_id == bank_channel.pk
    assert second.expense.payment_reference == "BANK-REF-02"
    assert not CashboxMovement.objects.filter(expense=second.expense).exists()
    assert ClinicExpense.objects.filter(source_key=f"staff-payroll-payment:{first.pk}").exists()
    with pytest.raises(Conflict):
        record_payment(
            actor=user,
            statement_id=statement.pk,
            amount_rial=5_001,
            payment_method=PayrollPayment.Method.CASH,
            payment_date=date(2027, 6, 28),
        )


@pytest.mark.django_db
def test_advance_repayment_creates_period_deduction_and_preserves_outstanding_balance(
    payroll_context: tuple[Any, StaffMember],
) -> None:
    user, staff = payroll_context
    from uuid import uuid4

    advance_request_id = uuid4()
    deduction_request_id = uuid4()
    advance = issue_advance(
        actor=user,
        staff_id=staff.pk,
        amount_rial=50_000,
        reason="Emergency staff advance",
        issued_date=date(2026, 7, 2),
        request_id=advance_request_id,
    )
    assert advance.pk == advance_request_id
    assert advance.expense is not None
    assert advance.expense.amount_rial == 50_000
    assert advance.expense is not None
    assert advance.expense.category_label == "Staff advance"
    assert (
        CashboxMovement.objects.filter(
            expense=advance.expense, direction="out", amount_rial=50_000
        ).count()
        == 1
    )
    with pytest.raises(Conflict, match="already recorded"):
        issue_advance(
            actor=user,
            staff_id=staff.pk,
            amount_rial=50_000,
            reason="Emergency staff advance",
            issued_date=date(2026, 7, 2),
            request_id=advance_request_id,
        )
    assert ClinicExpense.objects.filter(source_key=f"staff-advance:{advance.pk}").count() == 1
    period = create_period(
        actor=user,
        period_key="2026-07",
        start_date=date(2026, 7, 1),
        end_date=date(2026, 7, 31),
    )

    first, remaining = repay_advance(
        actor=user,
        advance_id=advance.pk,
        amount_rial=20_000,
        period_key=period.period_key,
        repayment_date=date(2026, 7, 20),
        request_id=deduction_request_id,
    )

    with pytest.raises(Conflict, match="already recorded"):
        repay_advance(
            actor=user,
            advance_id=advance.pk,
            amount_rial=20_000,
            period_key=period.period_key,
            repayment_date=date(2026, 7, 20),
            request_id=deduction_request_id,
        )
    assert remaining == 30_000
    assert first.period_key == period.period_key
    assert StaffAdvanceRepayment.objects.filter(advance=advance).count() == 1
    assert advance.staff.payroll_adjustments.get().category_code == "advance_repayment"
    with pytest.raises(Conflict):
        repay_advance(
            actor=user,
            advance_id=advance.pk,
            amount_rial=30_001,
            period_key=period.period_key,
            repayment_date=date(2026, 7, 21),
        )


@pytest.mark.django_db
def test_shift_correction_is_a_void_event_not_an_update(
    payroll_context: tuple[Any, StaffMember],
) -> None:
    user, staff = payroll_context
    shift = record_shift(
        actor=user,
        staff_id=staff.pk,
        work_date=date(2026, 8, 10),
        start_time=time(8, 0),
        end_time=time(16, 0),
        attendance_state=StaffShift.AttendanceState.PRESENT,
    )

    event = void_shift(actor=user, shift_id=shift.pk, reason="Incorrect attendance entry")

    assert event.shift_id == shift.pk
    assert StaffShiftVoidEvent.objects.filter(shift=shift).exists()
    with pytest.raises(Conflict):
        void_shift(actor=user, shift_id=shift.pk, reason="Second correction")


@pytest.mark.django_db
def test_payroll_statements_are_database_append_only(
    payroll_context: tuple[Any, StaffMember],
) -> None:
    user, staff = payroll_context
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
        base_amount_rial=10_000,
        reason="Monthly compensation",
        created_by=user,
    )
    period = create_period(
        actor=user,
        period_key="2026-09",
        start_date=date(2026, 9, 1),
        end_date=date(2026, 9, 30),
    )
    statement = issue_period(actor=user, period_id=period.pk)[0]

    with pytest.raises(IntegrityError), transaction.atomic():
        PayrollStatement.objects.filter(pk=statement.pk).update(staff_name_snapshot="Tampered")


@pytest.mark.django_db
def test_payroll_issue_rejects_missing_or_mid_period_compensation(
    payroll_context: tuple[Any, StaffMember],
) -> None:
    user, staff = payroll_context
    period = create_period(
        actor=user,
        period_key="2026-10",
        start_date=date(2026, 10, 1),
        end_date=date(2026, 10, 31),
    )
    with pytest.raises(Conflict):
        issue_period(actor=user, period_id=period.pk)

    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 10, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
        base_amount_rial=20_000,
        reason="Initial October terms",
        created_by=user,
    )
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 10, 15),
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
        base_amount_rial=25_000,
        reason="Mid-period change",
        created_by=user,
    )
    with pytest.raises(Conflict):
        issue_period(actor=user, period_id=period.pk)


@pytest.mark.django_db
def test_shift_cannot_be_recorded_or_corrected_after_payroll_issue(
    payroll_context: tuple[Any, StaffMember],
) -> None:
    user, staff = payroll_context
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
        base_amount_rial=20_000,
        reason="Monthly compensation",
        created_by=user,
    )
    period = create_period(
        actor=user,
        period_key="2026-11",
        start_date=date(2026, 11, 1),
        end_date=date(2026, 11, 30),
    )
    shift = record_shift(
        actor=user,
        staff_id=staff.pk,
        work_date=date(2026, 11, 3),
        start_time=time(8, 0),
        end_time=time(16, 0),
        attendance_state=StaffShift.AttendanceState.PRESENT,
    )
    issue_period(actor=user, period_id=period.pk)

    with pytest.raises(Conflict):
        record_shift(
            actor=user,
            staff_id=staff.pk,
            work_date=date(2026, 11, 4),
            start_time=time(8, 0),
            end_time=time(16, 0),
            attendance_state=StaffShift.AttendanceState.PRESENT,
        )
    with pytest.raises(Conflict):
        void_shift(actor=user, shift_id=shift.pk, reason="Late correction")


@pytest.mark.django_db
def test_staff_shift_insert_rejects_overlapping_intervals(
    payroll_context: tuple[Any, StaffMember], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "dr_saadat.apps.workdays.application.commands.clinic_localdate",
        lambda: date(2026, 12, 10),
    )
    user, staff = payroll_context
    record_shift(
        actor=user,
        staff_id=staff.pk,
        work_date=date(2026, 12, 10),
        start_time=time(8, 0),
        end_time=time(12, 0),
        attendance_state=StaffShift.AttendanceState.PRESENT,
    )

    with pytest.raises(Conflict):
        record_shift(
            actor=user,
            staff_id=staff.pk,
            work_date=date(2026, 12, 10),
            start_time=time(11, 30),
            end_time=time(15, 0),
            attendance_state=StaffShift.AttendanceState.PRESENT,
        )


@pytest.mark.django_db
def test_compensation_cannot_be_changed_retroactively_after_payroll_issue(
    payroll_context: tuple[Any, StaffMember],
) -> None:
    from dr_saadat.apps.workforce.application.payroll import create_compensation_term

    user, staff = payroll_context
    create_compensation_term(
        actor=user,
        staff_id=staff.pk,
        effective_from=date(2026, 1, 1),
        effective_to=None,
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
        base_amount_rial=20_000,
        overtime_rate_rial=0,
        reason="Initial terms",
    )
    period = create_period(
        actor=user,
        period_key="2026-12",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
    )
    issue_period(actor=user, period_id=period.pk)

    with pytest.raises(Conflict):
        create_compensation_term(
            actor=user,
            staff_id=staff.pk,
            effective_from=date(2026, 12, 15),
            effective_to=None,
            compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
            base_amount_rial=25_000,
            overtime_rate_rial=0,
            reason="Retroactive terms",
        )


@pytest.mark.django_db
def test_payroll_period_definition_is_immutable(
    payroll_context: tuple[Any, StaffMember],
) -> None:
    user, _staff = payroll_context
    period = create_period(
        actor=user,
        period_key="2027-01",
        start_date=date(2027, 1, 1),
        end_date=date(2027, 1, 31),
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        type(period).objects.filter(pk=period.pk).update(end_date=date(2027, 2, 1))
    with pytest.raises(IntegrityError), transaction.atomic():
        period.delete()


@pytest.mark.django_db
def test_payroll_payment_guard_uses_clinic_local_statement_issue_date(
    payroll_context: tuple[Any, StaffMember],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, staff = payroll_context
    installation = Installation.objects.create()
    ClinicProfile.objects.create(
        installation=installation,
        name="Los Angeles payroll clinic",
        timezone="America/Los_Angeles",
    )
    monkeypatch.setattr(
        "dr_saadat.apps.workdays.application.commands.clinic_localdate",
        lambda: date(2026, 12, 5),
    )
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
        base_amount_rial=30_000,
        reason="Monthly compensation",
        created_by=user,
    )
    period = create_period(
        actor=user,
        period_key="2026-12",
        start_date=date(2026, 12, 1),
        end_date=date(2026, 12, 31),
    )
    statement = issue_period(actor=user, period_id=period.pk)[0]
    statement.issued_at = datetime(2026, 12, 6, 2, 0, tzinfo=UTC)
    statement.save(update_fields=["issued_at"])

    payment, remaining = record_payment(
        actor=user,
        statement_id=statement.pk,
        amount_rial=1_000,
        payment_method=PayrollPayment.Method.CASH,
        payment_date=date(2026, 12, 5),
    )

    assert payment.payment_date == date(2026, 12, 5)
    assert remaining == statement.net_amount_rial - 1_000
