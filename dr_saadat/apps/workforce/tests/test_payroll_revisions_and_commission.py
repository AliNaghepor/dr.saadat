"""Payroll statement revision and doctor commission ledger tests."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from django.utils import timezone

from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.insurance.models import (
    InsuranceClaimBatch,
    InsuranceClaimLine,
    InsuranceReceipt,
    InsuranceReceiptAllocation,
    InsuranceReferral,
    Insurer,
)
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession
from dr_saadat.apps.workforce.application.doctor_commission import (
    _accrual_paid,
    create_doctor_commission_rate,
    generate_doctor_commission_accruals,
    record_doctor_commission_payment,
    reverse_doctor_commission_payment,
)
from dr_saadat.apps.workforce.application.payroll import (
    create_period,
    issue_period,
    record_payment,
    revise_payroll_statement,
)
from dr_saadat.apps.workforce.models import (
    Doctor,
    DoctorCommissionAccrual,
    DoctorCommissionPayment,
    PayrollPayment,
    StaffCompensationTerm,
    StaffMember,
)


@pytest.fixture
def payroll_owner() -> Any:
    from django.contrib.auth import get_user_model

    user = get_user_model().objects.create_user(
        username=f"payroll-commission-{uuid4().hex[:8]}",
        password="Strong-test-password-123",
    )
    return user


@pytest.mark.django_db
def test_unpaid_payroll_statement_correction_creates_immutable_revision(
    payroll_owner: Any,
) -> None:
    staff = StaffMember.objects.create(
        full_name="Revision Assistant",
        position_code="assistant",
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2027, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
        base_amount_rial=100_000,
        reason="Monthly terms",
        created_by=payroll_owner,
    )
    period = create_period(
        actor=payroll_owner,
        period_key="2027-02",
        start_date=date(2027, 2, 1),
        end_date=date(2027, 2, 28),
    )
    original = issue_period(actor=payroll_owner, period_id=period.pk)[0]

    previous, corrected = revise_payroll_statement(
        actor=payroll_owner,
        statement_id=original.pk,
        direction="addition",
        amount_rial=15_000,
        reason="Approved omitted allowance",
    )

    assert previous.pk == original.pk
    assert corrected.revision == 2
    assert corrected.supersedes_id == original.pk
    assert corrected.gross_amount_rial == 115_000
    assert corrected.net_amount_rial == 115_000
    assert corrected.revision_source_event.reason == "Approved omitted allowance"
    with pytest.raises(Conflict):
        record_payment(
            actor=payroll_owner,
            statement_id=original.pk,
            amount_rial=1_000,
            payment_method=PayrollPayment.Method.CASH,
            payment_date=date(2027, 2, 20),
        )
    with pytest.raises(Conflict):
        revise_payroll_statement(
            actor=payroll_owner,
            statement_id=original.pk,
            direction="addition",
            amount_rial=1_000,
            reason="Second correction",
        )


@pytest.mark.django_db
def test_payroll_statement_correction_is_rejected_after_partial_payment(
    payroll_owner: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "dr_saadat.apps.workdays.application.commands.clinic_localdate",
        lambda: date(2027, 3, 20),
    )
    staff = StaffMember.objects.create(
        full_name="Paid Assistant",
        position_code="assistant",
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2027, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.FIXED,
        base_amount_rial=100_000,
        reason="Monthly terms",
        created_by=payroll_owner,
    )
    period = create_period(
        actor=payroll_owner,
        period_key="2027-03",
        start_date=date(2027, 3, 1),
        end_date=date(2027, 3, 31),
    )
    statement = issue_period(actor=payroll_owner, period_id=period.pk)[0]
    record_payment(
        actor=payroll_owner,
        statement_id=statement.pk,
        amount_rial=1_000,
        payment_method=PayrollPayment.Method.CASH,
        payment_date=date(2027, 3, 20),
    )

    with pytest.raises(Conflict, match="any recorded payment"):
        revise_payroll_statement(
            actor=payroll_owner,
            statement_id=statement.pk,
            direction="deduction",
            amount_rial=500,
            reason="Correction after payment",
        )


@pytest.mark.django_db
def test_doctor_commission_accruals_are_idempotent_and_bucketed(
    payroll_owner: Any,
) -> None:
    doctor = Doctor.objects.create(
        first_name="Commission",
        last_name="Doctor",
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    session = TreatmentSession.objects.create(
        session_number=f"TR-{uuid4().hex[:8]}",
        patient_id=uuid4(),
        session_date=date(2027, 4, 12),
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Fully discounted procedure",
        treatment_price_snapshot=Decimal("10000"),
        discount_amount=Decimal("10000"),
        discount_reason="Full discount",
        patient_share=Decimal("0"),
        insurance_share=Decimal("0"),
        doctor_id=doctor.pk,
        status=TreatmentItem.Status.COMPLETED,
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Franchise procedure",
        treatment_price_snapshot=Decimal("10000"),
        discount_amount=Decimal("2000"),
        discount_reason="Promotional discount",
        patient_share=Decimal("8000"),
        insurance_share=Decimal("0"),
        doctor_id=doctor.pk,
        status=TreatmentItem.Status.COMPLETED,
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Insured procedure",
        treatment_price_snapshot=Decimal("10000"),
        discount_amount=Decimal("0"),
        patient_share=Decimal("2000"),
        insurance_share=Decimal("8000"),
        doctor_id=doctor.pk,
        status=TreatmentItem.Status.COMPLETED,
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    create_doctor_commission_rate(
        actor=payroll_owner,
        doctor_id=doctor.pk,
        effective_from=date(2027, 1, 1),
        effective_to=None,
        free_rate="10.00",
        franchise_rate="20.00",
        insurance_rate="30.00",
        insurance_basis="performed_value",
        free_payout_cadence="monthly",
        franchise_payout_cadence="monthly",
        insurance_payout_cadence="monthly",
    )

    first = generate_doctor_commission_accruals(actor=payroll_owner, period_key="J1406-01")
    second = generate_doctor_commission_accruals(actor=payroll_owner, period_key="J1406-01")

    assert first["inserted_count"] == 3
    assert second["inserted_count"] == 0
    assert second["already_generated_count"] == 3
    totals = {"free": 0, "franchise": 0, "insurance": 0}
    for row in DoctorCommissionAccrual.objects.filter(period_key="J1406-01", doctor=doctor):
        totals[row.bucket] += row.calculated_amount_rial
    assert totals == {"free": 800, "franchise": 400, "insurance": 2_400}


@pytest.mark.django_db
def test_doctor_commission_payment_and_partial_reversal_preserve_allocation_history(
    payroll_owner: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "dr_saadat.apps.workdays.application.commands.clinic_localdate",
        lambda: date(2027, 6, 3),
    )
    payroll_owner.is_superuser = True
    payroll_owner.is_staff = True
    payroll_owner.save(update_fields=["is_superuser", "is_staff"])
    doctor = Doctor.objects.create(
        first_name="Settlement",
        last_name="Doctor",
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    session = TreatmentSession.objects.create(
        session_number=f"TR-{uuid4().hex[:8]}",
        patient_id=uuid4(),
        session_date=date(2027, 5, 5),
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Franchise procedure",
        treatment_price_snapshot=Decimal("20000"),
        discount_amount=Decimal("0"),
        patient_share=Decimal("20000"),
        insurance_share=Decimal("0"),
        doctor_id=doctor.pk,
        status=TreatmentItem.Status.COMPLETED,
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    create_doctor_commission_rate(
        actor=payroll_owner,
        doctor_id=doctor.pk,
        effective_from=date(2027, 1, 1),
        effective_to=None,
        free_rate="10",
        franchise_rate="10",
        insurance_rate="0",
        insurance_basis="performed_value",
        free_payout_cadence="monthly",
        franchise_payout_cadence="monthly",
        insurance_payout_cadence="monthly",
    )
    generate_doctor_commission_accruals(actor=payroll_owner, period_key="J1406-02")
    accrual = DoctorCommissionAccrual.objects.get(period_key="J1406-02")
    payment, remaining = record_doctor_commission_payment(
        actor=payroll_owner,
        doctor_id=doctor.pk,
        period_key="J1406-02",
        payment_date=date(2027, 6, 1),
        amount_rial=2_000,
        payment_method="cash",
        allocation_items=[{"accrual_id": str(accrual.pk), "amount_rial": 2_000}],
    )
    allocation = payment.allocations.get()
    reversal = reverse_doctor_commission_payment(
        actor=payroll_owner,
        payment_id=payment.pk,
        reversal_date=date(2027, 6, 2),
        amount_rial=500,
        reason="Partial settlement correction",
        allocation_items=[{"allocation_id": str(allocation.pk), "amount_rial": 500}],
    )

    assert remaining == 0
    assert payment.expense is not None
    assert payment.expense.category_label == "Doctor commission"
    assert reversal.expense is None
    assert reversal.expense_reversal is not None
    assert reversal.reverses_payment_id == payment.pk
    assert reversal.allocations.get().reverses_allocation_id == allocation.pk
    assert _accrual_paid(accrual) == 1_500
    assert accrual.calculated_amount_rial - _accrual_paid(accrual) == 500
    assert DoctorCommissionPayment.objects.filter(reverses_payment=payment).count() == 1
    with pytest.raises(Conflict):
        reverse_doctor_commission_payment(
            actor=payroll_owner,
            payment_id=payment.pk,
            reversal_date=date(2027, 6, 3),
            amount_rial=1_501,
            reason="Excess reversal attempt",
            allocation_items=[{"allocation_id": str(allocation.pk), "amount_rial": 1_501}],
        )
    replacement_payment, remaining_after_repayment = record_doctor_commission_payment(
        actor=payroll_owner,
        doctor_id=doctor.pk,
        period_key="J1406-02",
        payment_date=date(2027, 6, 3),
        amount_rial=500,
        payment_method="cash",
        allocation_items=[{"accrual_id": str(accrual.pk), "amount_rial": 500}],
    )
    assert replacement_payment.pk != payment.pk
    assert remaining_after_repayment == 0


@pytest.mark.django_db
def test_doctor_commission_rate_history_is_effective_dated_and_append_only(
    payroll_owner: Any,
) -> None:
    from django.db import IntegrityError, transaction

    doctor = Doctor.objects.create(
        first_name="Rate",
        last_name="History",
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    first = create_doctor_commission_rate(
        actor=payroll_owner,
        doctor_id=doctor.pk,
        effective_from=date(2027, 1, 1),
        effective_to=None,
        free_rate="10",
        franchise_rate="10",
        insurance_rate="10",
        insurance_basis="performed_value",
        free_payout_cadence="monthly",
        franchise_payout_cadence="monthly",
        insurance_payout_cadence="monthly",
    )
    second = create_doctor_commission_rate(
        actor=payroll_owner,
        doctor_id=doctor.pk,
        effective_from=date(2027, 6, 1),
        effective_to=None,
        free_rate="15",
        franchise_rate="15",
        insurance_rate="15",
        insurance_basis="performed_value",
        free_payout_cadence="quarterly",
        franchise_payout_cadence="quarterly",
        insurance_payout_cadence="quarterly",
    )

    assert first.pk != second.pk
    with pytest.raises(Conflict):
        create_doctor_commission_rate(
            actor=payroll_owner,
            doctor_id=doctor.pk,
            effective_from=date(2027, 5, 1),
            effective_to=date(2027, 7, 1),
            free_rate="20",
            franchise_rate="20",
            insurance_rate="20",
            insurance_basis="performed_value",
            free_payout_cadence="monthly",
            franchise_payout_cadence="monthly",
            insurance_payout_cadence="monthly",
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        type(first).objects.filter(pk=first.pk).update(free_rate=Decimal("99.00"))


@pytest.mark.django_db
def test_insurer_received_commission_uses_receipt_month_and_allocated_amount(
    payroll_owner: Any,
) -> None:
    doctor = Doctor.objects.create(
        first_name="Insurance",
        last_name="Doctor",
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    patient_id = uuid4()
    insurer = Insurer.objects.create(
        code=f"INS-{uuid4().hex[:8]}",
        name=f"Insurer {uuid4().hex[:8]}",
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient_id,
        insurer=insurer,
        referral_number=f"REF-{uuid4().hex[:8]}",
        cap_amount_rial=100_000,
        franchise_percent=Decimal("20.00"),
        created_by=payroll_owner,
    )
    session = TreatmentSession.objects.create(
        session_number=f"TR-{uuid4().hex[:8]}",
        patient_id=patient_id,
        session_date=date(2027, 1, 15),
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    item = TreatmentItem.objects.create(
        session=session,
        insurance_referral=referral,
        treatment_name_snapshot="Insured treatment",
        treatment_price_snapshot=Decimal("10000"),
        patient_share=Decimal("2000"),
        insurance_share=Decimal("8000"),
        doctor_id=doctor.pk,
        status=TreatmentItem.Status.COMPLETED,
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    batch = InsuranceClaimBatch.objects.create(
        batch_number=f"CLM-{uuid4().hex[:8]}",
        insurer=insurer,
        submitted_at=timezone.now(),
        submitted_by=payroll_owner,
        created_by=payroll_owner,
    )
    claim_line = InsuranceClaimLine.objects.create(
        batch=batch,
        referral=referral,
        treatment_item_id=item.pk,
        patient_id=patient_id,
        treatment_date=session.session_date,
        claimed_amount_rial=8_000,
        approved_amount_rial=8_000,
        received_amount_rial=8_000,
        status=InsuranceClaimLine.Status.PAID,
    )
    receipt = InsuranceReceipt.objects.create(
        insurer=insurer,
        receipt_number=f"REC-{uuid4().hex[:8]}",
        received_date=date(2027, 3, 10),
        amount_rial=8_000,
        recorded_by=payroll_owner,
    )
    allocation = InsuranceReceiptAllocation.objects.create(
        receipt=receipt,
        claim_line=claim_line,
        amount_rial=5_000,
        allocated_by=payroll_owner,
    )
    create_doctor_commission_rate(
        actor=payroll_owner,
        doctor_id=doctor.pk,
        effective_from=date(2027, 1, 1),
        effective_to=None,
        free_rate="0",
        franchise_rate="0",
        insurance_rate="20",
        insurance_basis="insurer_received",
        free_payout_cadence="monthly",
        franchise_payout_cadence="monthly",
        insurance_payout_cadence="monthly",
    )

    result = generate_doctor_commission_accruals(actor=payroll_owner, period_key="J1405-12")
    accrual = DoctorCommissionAccrual.objects.get(period_key="J1405-12")

    assert result["inserted_count"] == 1
    assert accrual.bucket == DoctorCommissionAccrual.Bucket.INSURANCE
    assert accrual.treatment_item_id == item.pk
    assert accrual.basis_amount_rial == allocation.amount_rial == 5_000
    assert accrual.calculated_amount_rial == 1_000
    assert accrual.source_snapshot["treatment_date"] == "2027-01-15"


@pytest.mark.django_db
def test_jalali_commission_boundaries_and_legacy_period_guard() -> None:
    from dr_saadat.apps.workforce.application.doctor_commission import (
        _month_bounds,
        _next_quarter_start,
        _quarter_start,
    )

    assert _month_bounds("J1405-09") == (date(2026, 11, 22), date(2026, 12, 21))
    assert _quarter_start("J1405-09") == "J1405-07"
    assert _next_quarter_start("J1405-09") == date(2026, 12, 22)
    with pytest.raises(ValueError, match="JYYYY-MM"):
        _month_bounds("2026-12")


@pytest.mark.django_db
def test_new_commission_refuses_unreconciled_legacy_history(payroll_owner: Any) -> None:
    doctor = Doctor.objects.create(
        first_name="Legacy", last_name="Doctor", created_by=payroll_owner, updated_by=payroll_owner
    )
    old = DoctorCommissionAccrual.objects.create(
        doctor=doctor,
        bucket="free",
        period_key="2026-11",
        treatment_item_id=uuid4(),
        source_version="commission-v1:legacy-fixture",
        basis_amount_rial=1000,
        applied_rate=Decimal("10"),
        calculated_amount_rial=100,
        payout_cadence="monthly",
    )
    with pytest.raises(Conflict, match="Legacy commission history"):
        generate_doctor_commission_accruals(
            actor=payroll_owner, period_key="J1405-09", doctor_id=doctor.pk
        )
    old.refresh_from_db()
    assert old.period_key == "2026-11"
    assert old.calculated_amount_rial == 100
    assert DoctorCommissionAccrual.objects.filter(doctor=doctor).count() == 1


@pytest.mark.django_db
def test_commission_rejects_older_period_after_later_payment(
    payroll_owner: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(timezone, "now", lambda: datetime(2027, 7, 5, 12, tzinfo=UTC))
    payroll_owner.is_superuser = True
    payroll_owner.is_staff = True
    payroll_owner.save(update_fields=["is_superuser", "is_staff"])
    doctor = Doctor.objects.create(
        first_name="Chronological",
        last_name="Doctor",
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )

    def accrue(period: str) -> DoctorCommissionAccrual:
        return DoctorCommissionAccrual.objects.create(
            doctor=doctor,
            bucket="free",
            period_key=period,
            treatment_item_id=uuid4(),
            source_version=f"commission-v2:test:{period}",
            basis_amount_rial=10000,
            applied_rate=Decimal("10"),
            calculated_amount_rial=1000,
            payout_cadence="monthly",
        )

    earlier = accrue("J1406-01")
    later = accrue("J1406-02")
    record_doctor_commission_payment(
        actor=payroll_owner,
        doctor_id=doctor.pk,
        period_key=later.period_key,
        payment_date=date(2027, 7, 1),
        amount_rial=500,
        payment_method="cash",
        allocation_items=[{"accrual_id": str(later.pk), "amount_rial": 500}],
    )
    with pytest.raises(Conflict, match="earlier commission period"):
        record_doctor_commission_payment(
            actor=payroll_owner,
            doctor_id=doctor.pk,
            period_key=earlier.period_key,
            payment_date=date(2027, 7, 2),
            amount_rial=500,
            payment_method="cash",
            allocation_items=[{"accrual_id": str(earlier.pk), "amount_rial": 500}],
        )
    assert _accrual_paid(earlier) == 0
    assert _accrual_paid(later) == 500


@pytest.mark.django_db
def test_commission_command_ids_prevent_duplicate_partial_payments_and_reversals(
    payroll_owner: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(timezone, "now", lambda: datetime(2027, 7, 5, 12, tzinfo=UTC))
    payroll_owner.is_superuser = True
    payroll_owner.is_staff = True
    payroll_owner.save(update_fields=["is_superuser", "is_staff"])
    doctor = Doctor.objects.create(
        first_name="Retry",
        last_name="Doctor",
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    accrual = DoctorCommissionAccrual.objects.create(
        doctor=doctor,
        bucket="free",
        period_key="J1406-01",
        treatment_item_id=uuid4(),
        source_version="commission-v2:retry",
        basis_amount_rial=10000,
        applied_rate=Decimal("10"),
        calculated_amount_rial=1000,
        payout_cadence="monthly",
    )
    request_id = uuid4()
    args = {
        "actor": payroll_owner,
        "doctor_id": doctor.pk,
        "period_key": accrual.period_key,
        "payment_date": date(2027, 7, 1),
        "amount_rial": 300,
        "payment_method": "cash",
        "allocation_items": [{"accrual_id": str(accrual.pk), "amount_rial": 300}],
        "request_id": request_id,
    }
    payment, remaining = record_doctor_commission_payment(**args)
    assert payment.pk == request_id
    assert remaining == 700
    with pytest.raises(Conflict, match="already recorded"):
        record_doctor_commission_payment(**args)
    assert _accrual_paid(accrual) == 300
    reversal_id = uuid4()
    reversal_args = {
        "actor": payroll_owner,
        "payment_id": payment.pk,
        "reversal_date": date(2027, 7, 2),
        "amount_rial": 100,
        "reason": "Partial correction",
        "allocation_items": [
            {"allocation_id": str(payment.allocations.get().pk), "amount_rial": 100}
        ],
        "request_id": reversal_id,
    }
    reversal = reverse_doctor_commission_payment(**reversal_args)
    assert reversal.pk == reversal_id
    with pytest.raises(Conflict, match="already recorded"):
        reverse_doctor_commission_payment(**reversal_args)
    assert _accrual_paid(accrual) == 200
    assert DoctorCommissionPayment.objects.filter(doctor=doctor).count() == 2

    from rest_framework.response import Response
    from rest_framework.test import APIClient

    # Use the real route, permission check and aggregate query; the clinic header
    # fixture is independent of the financial calculation.
    monkeypatch.setattr(
        "dr_saadat.apps.workforce.api.payroll_printing._sheet",
        lambda rows: Response({"rows": rows}),
    )
    second_args = {
        **args,
        "request_id": uuid4(),
        "amount_rial": 150,
        "allocation_items": [{"accrual_id": str(accrual.pk), "amount_rial": 150}],
    }
    record_doctor_commission_payment(**second_args)
    client = APIClient()
    client.force_authenticate(user=payroll_owner)
    url = f"/api/v1/staff/payroll/doctor-commission/{doctor.pk}/print/"
    printed = client.get(url, {"period_key": accrual.period_key})
    assert printed.status_code == 200, printed.data
    rows = printed.data["rows"]
    assert rows["پرداخت آزاد (ریال)"] == "450"
    assert rows["برگشت آزاد (ریال)"] == "100"
    assert rows["خالص کل پرداخت (ریال)"] == "350"
    assert client.get(url, {"period_key": "J1406-02"}).status_code == 400


@pytest.mark.django_db
def test_staff_payroll_retries_preserve_adjustment_and_payment_totals(
    payroll_owner: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from dr_saadat.apps.workforce.application.payroll import add_adjustment

    monkeypatch.setattr(timezone, "now", lambda: datetime(2027, 7, 5, 12, tzinfo=UTC))
    payroll_owner.is_superuser = True
    payroll_owner.is_staff = True
    payroll_owner.save(update_fields=["is_superuser", "is_staff"])
    staff = StaffMember.objects.create(
        full_name="Payroll Retry",
        position_code="assistant",
        created_by=payroll_owner,
        updated_by=payroll_owner,
    )
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2027, 1, 1),
        compensation_model="fixed",
        base_amount_rial=10000,
        reason="Monthly compensation",
        created_by=payroll_owner,
    )
    period = create_period(
        actor=payroll_owner,
        period_key="1406-03",
        start_date=date(2027, 5, 22),
        end_date=date(2027, 6, 21),
    )
    adjustment_args = {
        "actor": payroll_owner,
        "staff_id": staff.pk,
        "period_key": period.period_key,
        "direction": "addition",
        "category_code": "bonus",
        "amount_rial": 500,
        "reason": "Approved bonus",
        "request_id": uuid4(),
    }
    adjustment = add_adjustment(**adjustment_args)
    assert adjustment.pk == adjustment_args["request_id"]
    with pytest.raises(Conflict, match="already recorded"):
        add_adjustment(**adjustment_args)
    statement = issue_period(actor=payroll_owner, period_id=period.pk)[0]
    assert statement.net_amount_rial == 10500
    payment_args = {
        "actor": payroll_owner,
        "statement_id": statement.pk,
        "amount_rial": 300,
        "payment_method": "cash",
        "payment_date": date(2027, 7, 5),
        "request_id": uuid4(),
    }
    payment, remaining = record_payment(**payment_args)
    assert payment.pk == payment_args["request_id"]
    assert remaining == 10200
    with pytest.raises(Conflict, match="already recorded"):
        record_payment(**payment_args)
    assert statement.payments.count() == 1

    from rest_framework.response import Response
    from rest_framework.test import APIClient

    monkeypatch.setattr(
        "dr_saadat.apps.workforce.api.payroll_printing._sheet",
        lambda rows: Response({"rows": rows}),
    )
    client = APIClient()
    client.force_authenticate(user=payroll_owner)
    url = f"/api/v1/staff/payroll/statements/{statement.pk}/print/"
    printed = client.get(url)
    assert printed.status_code == 200, printed.data
    assert printed.data["rows"]["خالص (ریال)"] == "10,500"
    assert printed.data["rows"]["پرداخت‌شده (ریال)"] == "300"
    assert printed.data["rows"]["مانده (ریال)"] == "10,200"
    from django.contrib.auth import get_user_model

    unrelated = get_user_model().objects.create_user(username="payroll-print-denied")
    client.force_authenticate(user=unrelated)
    assert client.get(url).status_code == 403
