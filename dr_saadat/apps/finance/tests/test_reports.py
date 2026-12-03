"""FIN-16/18/20 report totals, source reconciliation and no-double-counting tests."""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.finance.application.cashbox import (
    record_clinic_expense,
    record_patient_payment,
    reverse_clinic_expense,
)
from dr_saadat.apps.finance.application.ledger import (
    issue_patient_zero_receipt,
    post_patient_entry,
)
from dr_saadat.apps.finance.application.reports import REPORT_SOURCE_PERMISSIONS
from dr_saadat.apps.finance.models import (
    PatientAccount,
    PatientLedgerEntry,
    PaymentChannel,
)
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.models import (
    InsuranceClaimBatch,
    InsuranceClaimLine,
    InsuranceReceipt,
    InsuranceReceiptAllocation,
    InsuranceReferral,
    Insurer,
)
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession

User = get_user_model()


def _actor(*, superuser: bool = True) -> Any:
    count = User.objects.count() + 1
    if superuser:
        user = User.objects.create_superuser(
            username=f"finance-report-{count}",
            email=f"finance-report-{count}@example.test",
            password="Strong-test-password-123",
        )
        IdentityProfile.objects.create(user=user)
        return user
    return User.objects.create_user(
        username=f"finance-report-{count}",
        email=f"finance-report-{count}@example.test",
        password="Strong-test-password-123",
    )


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"FIN-REPORT-{count}",
        first_name="Report",
        last_name=f"Patient {count}",
        created_by=actor,
        updated_by=actor,
    )


def _client_with_permissions(*codes: str) -> APIClient:
    user = _actor(superuser=False)
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(
        code=f"finance_report_role_{User.objects.count()}",
        name="Finance report test role",
    )
    role.permissions.add(*PermissionCode.objects.filter(code__in=codes))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _create_treatment(
    *,
    actor: Any,
    session: TreatmentSession,
    price: str,
    patient_share: str,
    insurance_share: str,
    discount: str = "0.00",
    waiver: str = "0.00",
    insurance_referral: InsuranceReferral | None = None,
    insurance_only: bool = False,
) -> TreatmentItem:
    return TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Report test treatment",
        treatment_price_snapshot=Decimal(price),
        doctor_id=uuid4(),
        discount_amount=Decimal(discount),
        discount_reason="Approved treatment discount" if Decimal(discount) else "",
        patient_share=Decimal(patient_share),
        insurance_share=Decimal(insurance_share),
        insurance_only_waiver_amount=Decimal(waiver),
        insurance_referral=insurance_referral,
        insurance_only=insurance_only,
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_finance_report_summary_reconciles_tenders_discounts_insurance_and_expenses() -> None:
    actor = _actor()
    patient = _patient(actor)
    today = timezone.localdate()

    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=2_000,
        actor=actor,
        source_key="fin16:patient-obligation",
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        amount_rial=100,
        reason="Approved account discount",
        actor=actor,
        source_key="fin16:patient-discount",
    )

    terminal = PaymentChannel.objects.create(
        name=f"Report POS {uuid4().hex[:8]}",
        channel_type=PaymentChannel.ChannelType.CARD_TERMINAL,
        terminal_identifier=f"REPORT-POS-{uuid4().hex[:8]}",
        created_by=actor,
        updated_by=actor,
    )
    record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=400,
        card_amount_rial=600,
        payment_channel_id=terminal.pk,
        tracking_number="REPORT-CARD-001",
        actor=actor,
        source_key="fin16:patient-payment",
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=50,
        actor=actor,
        source_key="fin16:historical-unclassified-receipt",
    )
    account = PatientAccount.objects.get(patient=patient)
    issue_patient_zero_receipt(
        account_id=account.pk,
        reason="Approved zero-value receipt",
        actor=actor,
        source_key="fin16:zero-receipt",
    )

    session = TreatmentSession.objects.create(
        session_number=f"RPT{uuid4().hex[:9]}",
        patient_id=patient.pk,
        session_date=today,
        created_by=actor,
        updated_by=actor,
    )
    _create_treatment(
        actor=actor,
        session=session,
        price="1500.00",
        patient_share="1400.00",
        insurance_share="0.00",
        discount="100.00",
    )

    insurer = Insurer.objects.create(
        code=f"RPT-{uuid4().hex[:8]}",
        name=f"Report insurer {uuid4().hex[:8]}",
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=insurer,
        referral_number=f"RPT-REF-{uuid4().hex[:8]}",
        cap_amount_rial=2_000,
        franchise_percent=Decimal("10.00"),
        created_by=actor,
    )
    _create_treatment(
        actor=actor,
        session=session,
        price="1200.00",
        patient_share="0.00",
        insurance_share="700.00",
        waiver="500.00",
        insurance_referral=referral,
        insurance_only=True,
    )

    batch = InsuranceClaimBatch.objects.create(
        batch_number=f"RPT-BATCH-{uuid4().hex[:8]}",
        insurer=insurer,
        submitted_at=timezone.now(),
        submitted_by=actor,
        created_by=actor,
    )
    claim_line = InsuranceClaimLine.objects.create(
        batch=batch,
        referral=referral,
        treatment_item_id=uuid4(),
        patient_id=patient.pk,
        treatment_date=today,
        service_snapshot={"name": "Report claim line"},
        claimed_amount_rial=800,
        approved_amount_rial=800,
        received_amount_rial=500,
        status=InsuranceClaimLine.Status.PARTIALLY_PAID,
    )
    receipt = InsuranceReceipt.objects.create(
        insurer=insurer,
        receipt_number=f"RPT-RECEIPT-{uuid4().hex[:8]}",
        received_date=today,
        amount_rial=800,
        recorded_by=actor,
    )
    InsuranceReceiptAllocation.objects.create(
        receipt=receipt,
        claim_line=claim_line,
        amount_rial=500,
        allocated_by=actor,
    )

    expense, _ = record_clinic_expense(
        expense_date=today,
        category="Maintenance",
        description="Report test clinic expense",
        amount_rial=300,
        payment_method="cash",
        actor=actor,
        source_key="fin16:clinic-expense",
    )
    reverse_clinic_expense(
        expense_id=expense.pk,
        reversal_date=today,
        amount_rial=50,
        reason="Partial expense correction",
        actor=actor,
        source_key="fin16:clinic-expense-reversal",
    )

    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.get(
        "/api/v1/finance/reports/summary/",
        {"date_from": today.isoformat(), "date_to": today.isoformat()},
    )

    assert response.status_code == 200, response.data
    data = response.data
    assert data["treatment_count"] == 2
    assert Decimal(data["treatment_gross_rial"]) == Decimal("2700.00")
    assert Decimal(data["treatment_patient_share_rial"]) == Decimal("1400.00")
    assert Decimal(data["treatment_insurance_share_rial"]) == Decimal("700.00")
    assert Decimal(data["treatment_discount_rial"]) == Decimal("100.00")
    assert Decimal(data["insurance_only_waiver_rial"]) == Decimal("500.00")

    assert data["patient_receipt_count"] == 2
    assert data["patient_receipts_total_rial"] == 1_050
    assert data["payment_cash_rial"] == 400
    assert data["payment_card_rial"] == 600
    assert data["payment_transfer_rial"] == 0
    assert data["unclassified_patient_receipts_rial"] == 50
    assert data["patient_receipt_tender_delta_rial"] == -50

    assert data["patient_ledger_discount_count"] == 1
    assert data["patient_ledger_discount_rial"] == 100
    assert data["zero_receipt_count"] == 1
    assert data["payment_count"] == 3
    assert data["real_payment_count"] == 2
    assert data["discount_payment_count"] == 1

    assert data["insurance_receipt_count"] == 1
    assert data["insurance_received_rial"] == 800
    assert data["insurance_allocated_rial"] == 500
    assert data["insurance_unallocated_rial"] == 300
    assert data["insurance_allocation_delta_rial"] == -300

    assert data["expense_count"] == 1
    assert data["expense_reversal_count"] == 1
    assert data["expenses_total_rial"] == 250
    assert data["expenses_cash_rial"] == 250
    assert data["expenses_card_rial"] == 0
    assert data["expenses_transfer_rial"] == 0
    assert data["expenses_other_rial"] == 0


@pytest.mark.django_db
def test_finance_report_does_not_double_count_tenders_or_insurer_allocations() -> None:
    actor = _actor()
    patient = _patient(actor)
    today = timezone.localdate()
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=1_000,
        actor=actor,
        source_key="fin20:obligation",
    )
    terminal = PaymentChannel.objects.create(
        name=f"FIN20 POS {uuid4().hex[:8]}",
        channel_type=PaymentChannel.ChannelType.CARD_TERMINAL,
        terminal_identifier=f"FIN20-POS-{uuid4().hex[:8]}",
        created_by=actor,
        updated_by=actor,
    )
    record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=250,
        card_amount_rial=750,
        payment_channel_id=terminal.pk,
        tracking_number="FIN20-CARD-001",
        actor=actor,
        source_key="fin20:receipt",
    )

    insurer = Insurer.objects.create(
        code=f"FIN20-{uuid4().hex[:8]}",
        name=f"FIN20 insurer {uuid4().hex[:8]}",
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=insurer,
        referral_number=f"FIN20-REF-{uuid4().hex[:8]}",
        cap_amount_rial=1_000,
        franchise_percent=Decimal("0.00"),
        created_by=actor,
    )
    batch = InsuranceClaimBatch.objects.create(
        batch_number=f"FIN20-BATCH-{uuid4().hex[:8]}",
        insurer=insurer,
        submitted_at=timezone.now(),
        submitted_by=actor,
        created_by=actor,
    )
    claim_line = InsuranceClaimLine.objects.create(
        batch=batch,
        referral=referral,
        treatment_item_id=uuid4(),
        patient_id=patient.pk,
        treatment_date=today,
        service_snapshot={"name": "FIN20 claim"},
        claimed_amount_rial=500,
        approved_amount_rial=500,
        received_amount_rial=500,
        status=InsuranceClaimLine.Status.PAID,
    )
    receipt = InsuranceReceipt.objects.create(
        insurer=insurer,
        receipt_number=f"FIN20-RECEIPT-{uuid4().hex[:8]}",
        received_date=today,
        amount_rial=500,
        recorded_by=actor,
    )
    InsuranceReceiptAllocation.objects.create(
        receipt=receipt,
        claim_line=claim_line,
        amount_rial=500,
        allocated_by=actor,
    )

    client = APIClient()
    client.force_authenticate(user=actor)
    response = client.get(
        "/api/v1/finance/reports/summary/",
        {"date_from": today.isoformat(), "date_to": today.isoformat()},
    )

    assert response.status_code == 200, response.data
    data = response.data
    assert data["patient_receipts_total_rial"] == 1_000
    assert (
        data["payment_cash_rial"]
        + data["payment_card_rial"]
        + data["payment_transfer_rial"]
        + data["unclassified_patient_receipts_rial"]
        == data["patient_receipts_total_rial"]
    )
    assert data["insurance_received_rial"] == 500
    assert data["insurance_allocated_rial"] == 500
    assert data["insurance_unallocated_rial"] == 0
    assert "total_revenue_rial" not in data
    assert "total_income_rial" not in data


@pytest.mark.django_db
def test_finance_report_requires_each_source_read_permission() -> None:
    today = timezone.localdate().isoformat()
    denied = _client_with_permissions("finance.reports")
    denied_response = denied.get(
        "/api/v1/finance/reports/summary/",
        {"date_from": today, "date_to": today},
    )
    assert denied_response.status_code == 403

    allowed = _client_with_permissions(*REPORT_SOURCE_PERMISSIONS)
    allowed_response = allowed.get(
        "/api/v1/finance/reports/summary/",
        {"date_from": today, "date_to": today},
    )
    assert allowed_response.status_code == 200, allowed_response.data


@pytest.mark.django_db
def test_finance_report_rejects_unknown_filters_and_invalid_date_ranges() -> None:
    actor = _actor()
    client = APIClient()
    client.force_authenticate(user=actor)
    today = timezone.localdate()
    tomorrow = date.fromordinal(today.toordinal() + 1)

    unknown = client.get(
        "/api/v1/finance/reports/summary/",
        {
            "date_from": today.isoformat(),
            "date_to": today.isoformat(),
            "unexpected": "true",
        },
    )
    assert unknown.status_code == 400

    invalid_range = client.get(
        "/api/v1/finance/reports/summary/",
        {"date_from": tomorrow.isoformat(), "date_to": today.isoformat()},
    )
    assert invalid_range.status_code == 400
