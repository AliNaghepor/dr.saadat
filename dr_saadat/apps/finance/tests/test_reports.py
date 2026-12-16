"""FIN-16 payment breakdown report aggregation, authorization and API tests."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.clinic.models import ClinicProfile, Installation
from dr_saadat.apps.finance.application.cashbox import (
    create_payment_channel,
    record_patient_payment,
)
from dr_saadat.apps.finance.application.ledger import post_patient_entry
from dr_saadat.apps.finance.application.reports import (
    FinanceReportInputInvalid,
    get_payment_breakdown_report,
)
from dr_saadat.apps.finance.models import PatientLedgerEntry
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.application.claims import record_insurance_receipt
from dr_saadat.apps.insurance.models import (
    InsuranceClaimBatch,
    InsuranceClaimLine,
    InsuranceReferral,
    Insurer,
)
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession

User = get_user_model()


def _actor() -> Any:
    count = User.objects.count() + 1
    user = User.objects.create_superuser(
        username=f"finance-report-owner-{count}",
        email=f"finance-report-owner-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    return user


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


def _report_user(*, allowed: bool) -> Any:
    count = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"finance-report-reader-{count}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    if allowed:
        role = Role.objects.create(
            code=f"finance_report_role_{count}",
            name="Finance report reader",
        )
        role.permissions.add(PermissionCode.objects.get(code="finance.reports"))
        profile.roles.add(role)
    return user


def _insurance_receipt(actor: Any, *, received_date: date, amount_rial: int) -> Any:
    count = Insurer.objects.count() + 1
    insurer = Insurer.objects.create(
        code=f"FINRPT-{count}",
        name=f"Finance report insurer {count}",
        created_by=actor,
        updated_by=actor,
    )
    patient_id = uuid4()
    referral = InsuranceReferral.objects.create(
        patient_id=patient_id,
        insurer=insurer,
        referral_number=f"FINRPT-REF-{count}",
        cap_amount_rial=1_000_000,
        franchise_percent=Decimal("10.00"),
        created_by=actor,
    )
    batch = InsuranceClaimBatch.objects.create(
        batch_number=f"FINRPT-IC-{count}",
        insurer=insurer,
        submitted_at=timezone.now(),
        submitted_by=actor,
        created_by=actor,
    )
    line = InsuranceClaimLine.objects.create(
        batch=batch,
        referral=referral,
        treatment_item_id=uuid4(),
        patient_id=patient_id,
        treatment_date=received_date,
        service_snapshot={"service_code": "FINRPT-TEST"},
        claimed_amount_rial=amount_rial,
        approved_amount_rial=amount_rial,
        rejected_amount_rial=0,
        received_amount_rial=0,
        status=InsuranceClaimLine.Status.APPROVED,
    )
    return record_insurance_receipt(
        values={
            "insurer_id": insurer.pk,
            "receipt_number": f"FINRPT-RECEIPT-{count}",
            "received_date": received_date,
            "amount_rial": amount_rial + 50,
            "allocations": [{"claim_line_id": line.pk, "amount_rial": amount_rial}],
        },
        actor=actor,
    )


@pytest.mark.django_db
def test_payment_breakdown_report_separates_tenders_discounts_and_insurer_receipts() -> None:
    actor = _actor()
    patient = _patient(actor)
    today = timezone.localdate()
    terminal = create_payment_channel(
        name="Report POS",
        channel_type="card_terminal",
        terminal_identifier="FINRPT-POS-001",
        actor=actor,
    )
    bank = create_payment_channel(
        name="Report bank account",
        channel_type="bank_account",
        bank_name="Example Bank",
        actor=actor,
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=1_000,
        actor=actor,
        source_key="fin16:report:obligation",
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        amount_rial=100,
        reason="Approved report test discount",
        actor=actor,
        source_key="fin16:report:discount",
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=25,
        actor=actor,
        source_key="fin16:report:unclassified-receipt",
    )
    record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=200,
        card_amount_rial=300,
        transfer_amount_rial=400,
        salary_amount_rial=50,
        installment_payment=True,
        payment_channel_id=terminal.pk,
        tracking_number="FINRPT-CARD-001",
        bank_account_channel_id=bank.pk,
        payment_reference="FINRPT-BANK-001",
        actor=actor,
        source_key="fin16:report:patient-payment",
    )
    _insurance_receipt(actor, received_date=today, amount_rial=700)
    _insurance_receipt(actor, received_date=today - timedelta(days=1), amount_rial=900)

    session = TreatmentSession.objects.create(
        session_number=f"FR{TreatmentSession.objects.count() + 1:010d}",
        patient_id=patient.pk,
        session_date=today,
        created_by=actor,
        updated_by=actor,
    )
    TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Discounted treatment",
        treatment_code_snapshot="FINRPT-DISCOUNT",
        treatment_price_snapshot=Decimal("500.00"),
        insurance_only=False,
        doctor_id=uuid4(),
        discount_amount=Decimal("50.00"),
        discount_reason="Approved treatment discount",
        insurance_share=Decimal("0.00"),
        patient_share=Decimal("450.00"),
        status=TreatmentItem.Status.COMPLETED,
        created_by=actor,
        updated_by=actor,
    )
    waiver_insurer = Insurer.objects.create(
        code="FINRPT-WAIVER",
        name="Finance report waiver insurer",
        created_by=actor,
        updated_by=actor,
    )
    waiver_referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=waiver_insurer,
        referral_number="FINRPT-WAIVER-REF",
        cap_amount_rial=1_000_000,
        franchise_percent=Decimal("10.00"),
        created_by=actor,
    )
    TreatmentItem.objects.create(
        session=session,
        insurance_referral=waiver_referral,
        treatment_name_snapshot="Insurance-only treatment",
        treatment_code_snapshot="FINRPT-WAIVER",
        treatment_price_snapshot=Decimal("500.00"),
        insurance_only=True,
        insurance_only_waiver_amount=Decimal("100.00"),
        doctor_id=uuid4(),
        discount_amount=Decimal("0.00"),
        insurance_share=Decimal("400.00"),
        patient_share=Decimal("0.00"),
        status=TreatmentItem.Status.COMPLETED,
        created_by=actor,
        updated_by=actor,
    )
    TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Planned discounted treatment",
        treatment_code_snapshot="FINRPT-PLANNED",
        treatment_price_snapshot=Decimal("500.00"),
        insurance_only=False,
        doctor_id=uuid4(),
        discount_amount=Decimal("200.00"),
        discount_reason="Not yet performed",
        insurance_share=Decimal("0.00"),
        patient_share=Decimal("300.00"),
        status=TreatmentItem.Status.PLANNED,
        created_by=actor,
        updated_by=actor,
    )

    report = get_payment_breakdown_report(
        actor=actor,
        date_from=today,
        date_to=today,
    )

    assert report == {
        "date_from": today,
        "date_to": today,
        "patient_receipts": {
            "count": 2,
            "cash_amount_rial": 200,
            "card_amount_rial": 300,
            "bank_transfer_amount_rial": 400,
            "salary_amount_rial": 50,
            "unclassified_count": 1,
            "unclassified_amount_rial": 25,
            "total_amount_rial": 975,
        },
        "discounts": {
            "treatment_item_count": 1,
            "treatment_amount_rial": 50,
            "ledger_entry_count": 1,
            "ledger_amount_rial": 100,
            "total_amount_rial": 150,
        },
        "insurance_only_waivers": {"count": 1, "amount_rial": 100},
        "insurance_receipts": {
            "count": 1,
            "amount_rial": 750,
            "allocated_amount_rial": 700,
            "unallocated_amount_rial": 50,
        },
    }


@pytest.mark.django_db
def test_payment_breakdown_report_requires_permission_and_valid_date_range() -> None:
    denied_user = _report_user(allowed=False)
    with pytest.raises(PermissionDenied):
        get_payment_breakdown_report(actor=denied_user)
    denied_client = APIClient()
    denied_client.force_authenticate(user=denied_user)
    assert denied_client.get("/api/v1/finance/reports/payment-breakdown/").status_code == 403

    actor = _actor()
    with pytest.raises(FinanceReportInputInvalid, match="cannot be after"):
        get_payment_breakdown_report(
            actor=actor,
            date_from=date(2026, 12, 4),
            date_to=date(2026, 12, 3),
        )


@pytest.mark.django_db
def test_payment_breakdown_report_api_documents_filters_and_rejects_invalid_queries() -> None:
    user = _report_user(allowed=True)
    client = APIClient()
    client.force_authenticate(user=user)
    today = timezone.localdate()

    response = client.get(
        "/api/v1/finance/reports/payment-breakdown/",
        {"date_from": today.isoformat(), "date_to": today.isoformat()},
    )
    assert response.status_code == 200, response.data
    assert response.data["date_from"] == today.isoformat()
    assert response.data["patient_receipts"]["total_amount_rial"] == 0
    assert response.data["patient_receipts"]["unclassified_amount_rial"] == 0
    assert response.data["discounts"]["total_amount_rial"] == 0
    assert response.data["insurance_only_waivers"]["amount_rial"] == 0
    assert response.data["insurance_receipts"]["amount_rial"] == 0

    invalid_date = client.get(
        "/api/v1/finance/reports/payment-breakdown/",
        {"date_from": "not-a-date"},
    )
    reversed_range = client.get(
        "/api/v1/finance/reports/payment-breakdown/",
        {
            "date_from": (today + timedelta(days=1)).isoformat(),
            "date_to": today.isoformat(),
        },
    )
    unknown_filter = client.get(
        "/api/v1/finance/reports/payment-breakdown/",
        {"patient_id": str(uuid4())},
    )
    assert invalid_date.status_code == 400
    assert reversed_range.status_code == 400
    assert unknown_filter.status_code == 400


@pytest.mark.django_db
def test_payment_breakdown_report_filters_timestamps_by_clinic_local_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor = _actor()
    patient = _patient(actor)
    installation = Installation.objects.create()
    ClinicProfile.objects.create(
        installation=installation,
        name="Berlin report clinic",
        timezone="Europe/Berlin",
    )
    monkeypatch.setattr(
        "dr_saadat.apps.finance.application.cashbox.assert_workday_open",
        lambda *_args, **_kwargs: None,
    )

    with patch(
        "django.utils.timezone.now",
        return_value=datetime(2026, 12, 5, 22, 30, tzinfo=UTC),
    ):
        record_patient_payment(
            patient_id=patient.pk,
            cash_amount_rial=1_000,
            card_amount_rial=0,
            actor=actor,
            source_key="finance-report:clinic-date:included",
        )
    with patch(
        "django.utils.timezone.now",
        return_value=datetime(2026, 12, 5, 23, 30, tzinfo=UTC),
    ):
        record_patient_payment(
            patient_id=patient.pk,
            cash_amount_rial=2_000,
            card_amount_rial=0,
            actor=actor,
            source_key="finance-report:clinic-date:excluded",
        )

    report = get_payment_breakdown_report(
        actor=actor,
        date_from=date(2026, 12, 5),
        date_to=date(2026, 12, 5),
    )

    assert report["patient_receipts"] == {
        "count": 1,
        "cash_amount_rial": 1_000,
        "card_amount_rial": 0,
        "bank_transfer_amount_rial": 0,
        "salary_amount_rial": 0,
        "unclassified_count": 0,
        "unclassified_amount_rial": 0,
        "total_amount_rial": 1_000,
    }
