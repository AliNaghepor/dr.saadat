"""Permission, Mode D isolation, reconciliation and export tests for clinic reports."""

from datetime import date, time
from decimal import Decimal
from typing import Any
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.finance.application.clinic_reports import build_clinic_report
from dr_saadat.apps.finance.application.reports import get_payment_breakdown_report
from dr_saadat.apps.finance.models import PatientAccount, PatientLedgerEntry
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.models import InsuranceReferral, Insurer
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession

User = get_user_model()


def _report_user(*permissions: str, role_name: str = "Clinic report reader") -> Any:
    count = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"clinic-report-reader-{count}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code=f"clinic_report_{count}", name=role_name)
    for code in permissions:
        permission, _ = PermissionCode.objects.get_or_create(
            code=code,
            defaults={"description": f"Test permission {code}"},
        )
        role.permissions.add(permission)
    profile.roles.add(role)
    return user


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"RPT-TEST-{count}",
        first_name="Report",
        last_name=f"Patient {count}",
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_treatment_and_finance_reports_exclude_mode_d_without_explicit_permission() -> None:
    actor = _report_user(
        "patients.read",
        "treatments.read",
        "finance.reports",
        role_name="Reception",
    )
    patient = _patient(actor)
    session = TreatmentSession.objects.create(
        session_number=f"CR{TreatmentSession.objects.count() + 1:010d}",
        patient_id=patient.pk,
        session_date=timezone.localdate(),
        created_by=actor,
        updated_by=actor,
    )
    TreatmentItem.objects.create(
        session=session,
        treatment_name_snapshot="Visible treatment",
        treatment_code_snapshot="RPT-VISIBLE",
        treatment_price_snapshot=Decimal("500.00"),
        insurance_only=False,
        doctor_id=uuid4(),
        discount_amount=Decimal("20.00"),
        discount_reason="Visible discount",
        insurance_share=Decimal("0.00"),
        patient_share=Decimal("480.00"),
        status=TreatmentItem.Status.COMPLETED,
        created_by=actor,
        updated_by=actor,
    )
    insurer = Insurer.objects.create(
        code=f"RPT-{Insurer.objects.count() + 1}",
        name="Report test insurer",
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=insurer,
        referral_number=f"RPT-REF-{InsuranceReferral.objects.count() + 1}",
        cap_amount_rial=1_000_000,
        franchise_percent=Decimal("10.00"),
        created_by=actor,
    )
    mode_d_only_session = TreatmentSession.objects.create(
        session_number=f"CR{TreatmentSession.objects.count() + 1:010d}",
        patient_id=patient.pk,
        session_date=timezone.localdate(),
        created_by=actor,
        updated_by=actor,
    )
    TreatmentItem.objects.create(
        session=mode_d_only_session,
        insurance_referral=referral,
        treatment_name_snapshot="Mode D-only session",
        treatment_code_snapshot="RPT-MODE-D-ONLY",
        treatment_price_snapshot=Decimal("300.00"),
        insurance_only=True,
        insurance_only_waiver_amount=Decimal("30.00"),
        doctor_id=uuid4(),
        discount_amount=Decimal("0.00"),
        insurance_share=Decimal("270.00"),
        patient_share=Decimal("0.00"),
        status=TreatmentItem.Status.COMPLETED,
        created_by=actor,
        updated_by=actor,
    )
    TreatmentItem.objects.create(
        session=session,
        insurance_referral=referral,
        treatment_name_snapshot="Hidden insurance-only treatment",
        treatment_code_snapshot="RPT-MODE-D",
        treatment_price_snapshot=Decimal("500.00"),
        insurance_only=True,
        insurance_only_waiver_amount=Decimal("50.00"),
        doctor_id=uuid4(),
        discount_amount=Decimal("0.00"),
        insurance_share=Decimal("450.00"),
        patient_share=Decimal("0.00"),
        status=TreatmentItem.Status.COMPLETED,
        created_by=actor,
        updated_by=actor,
    )

    payload = build_clinic_report(actor=actor, sections=("treatments", "finance"))
    treatment_report = payload["sections"]["treatments"]
    assert treatment_report["session_count"] == 1
    assert treatment_report["item_count"] == 1
    assert treatment_report["completed_item_count"] == 1
    assert treatment_report["items_by_status"] == {"completed": 1}
    assert treatment_report["completed_discount_snapshot_rial"] == 20
    assert treatment_report["snapshot_allocation_difference_rial"] == 0
    assert treatment_report["is_snapshot_reconciled"] is True
    assert treatment_report["mode_d_included"] is False

    finance_report = get_payment_breakdown_report(actor=actor)
    assert finance_report["insurance_only_waivers"] == {"count": 0, "amount_rial": 0}
    assert finance_report["insurance_receipts"] == {
        "count": 0,
        "amount_rial": 0,
        "allocated_amount_rial": 0,
        "unallocated_amount_rial": 0,
    }

    authorized_actor = _report_user(
        "patients.read",
        "treatments.read",
        "finance.reports",
        "treatments.insurance_only.read",
    )
    authorized_payload = build_clinic_report(
        actor=authorized_actor,
        sections=("treatments", "finance"),
    )
    authorized_treatments = authorized_payload["sections"]["treatments"]
    assert authorized_treatments["session_count"] == 2
    assert authorized_treatments["item_count"] == 3
    assert authorized_treatments["completed_insurance_only_waiver_snapshot_rial"] == 80
    assert authorized_treatments["mode_d_included"] is True
    authorized_finance = authorized_payload["sections"]["finance"]["payment_breakdown"]
    assert authorized_finance["insurance_only_waivers"] == {"count": 2, "amount_rial": 80}


@pytest.mark.django_db
def test_clinic_report_api_scopes_sections_and_csv_to_the_same_permissions() -> None:
    actor = _report_user("patients.read")
    client = APIClient()
    client.force_authenticate(user=actor)

    json_response = client.get("/api/v1/finance/reports/clinic/")
    assert json_response.status_code == 200, json_response.data
    assert json_response["Cache-Control"] == "private, no-store"
    assert set(json_response.data["sections"]) == {"patients"}

    csv_response = client.get("/api/v1/finance/reports/clinic/", {"export_format": "csv"})
    assert csv_response.status_code == 200
    assert csv_response["Content-Type"].startswith("text/csv")
    assert csv_response["Cache-Control"] == "private, no-store"
    assert csv_response["X-Content-Type-Options"] == "nosniff"
    assert b"patients,created_count" in csv_response.content

    denied = client.get(
        "/api/v1/finance/reports/clinic/",
        {"sections": "patients,finance"},
    )
    assert denied.status_code == 403
    denied_csv = client.get(
        "/api/v1/finance/reports/clinic/",
        {"sections": "patients,finance", "export_format": "csv"},
    )
    assert denied_csv.status_code == 403

    invalid_format = client.get("/api/v1/finance/reports/clinic/", {"export_format": "xlsx"})
    assert invalid_format.status_code == 400


@pytest.mark.django_db
def test_clinic_report_rejects_reversed_date_range_and_unknown_sections() -> None:
    actor = _report_user("patients.read")
    with pytest.raises(ValueError, match="cannot be after"):
        build_clinic_report(
            actor=actor,
            date_from=date(2026, 12, 5),
            date_to=date(2026, 12, 4),
            sections=("patients",),
        )
    with pytest.raises(ValueError, match="Unsupported report sections"):
        build_clinic_report(actor=actor, sections=("secrets",))

    treatment_only_actor = _report_user("treatments.read")
    with pytest.raises(PermissionDenied, match="patients.read"):
        build_clinic_report(actor=treatment_only_actor, sections=("treatments",))


@pytest.mark.django_db
def test_patient_and_appointment_reports_use_their_own_read_permissions_and_date_scope() -> None:
    actor = _report_user("patients.read", "appointments.read")
    patient = _patient(actor)
    today = timezone.localdate()
    appointment_count = Appointment.objects.count() + 1
    Appointment.objects.create(
        appointment_number=f"RPT{appointment_count:07d}",
        patient_id=patient.pk,
        doctor_id=uuid4(),
        appointment_date=today,
        start_time=time(10, 0),
        created_by=actor,
        updated_by=actor,
    )

    payload = build_clinic_report(
        actor=actor,
        date_from=today,
        date_to=today,
        sections=("patients", "appointments"),
    )
    assert payload["sections"]["patients"] == {"created_count": 1}
    assert payload["sections"]["appointments"] == {
        "total_count": 1,
        "by_status": {"scheduled": 1},
    }


@pytest.mark.django_db
def test_finance_report_reconciles_append_only_ledger_to_account_projection() -> None:
    actor = _report_user("patients.read", "finance.reports")
    patient = _patient(actor)
    account = PatientAccount.objects.create(patient=patient, balance_rial=1_000)
    PatientLedgerEntry.objects.create(
        account=account,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=1_000,
        balance_delta_rial=1_000,
        created_by=actor,
    )

    reconciled = build_clinic_report(actor=actor, sections=("finance",))
    ledger_report = reconciled["sections"]["finance"]["ledger_reconciliation"]
    assert ledger_report["scope"] == "all_time_current_projection"
    assert ledger_report["ledger_balance_delta_rial"] == 1_000
    assert ledger_report["account_projection_balance_rial"] == 1_000
    assert ledger_report["difference_rial"] == 0
    assert ledger_report["is_reconciled"] is True

    PatientAccount.objects.filter(patient=patient).update(balance_rial=999)
    inconsistent = build_clinic_report(actor=actor, sections=("finance",))
    ledger_report = inconsistent["sections"]["finance"]["ledger_reconciliation"]
    assert ledger_report["difference_rial"] == -1
    assert ledger_report["is_reconciled"] is False


@pytest.mark.django_db
def test_reception_cannot_query_clinic_report_even_with_source_permissions() -> None:
    actor = _report_user("patients.read", "appointments.read", "treatments.read")
    role, _ = Role.objects.get_or_create(
        code="receptionist", defaults={"name": "Receptionist"}
    )
    actor.identity_profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=actor)
    for output_format in ("json", "csv"):
        response = client.get(
            "/api/v1/finance/reports/clinic/",
            {"sections": "treatments", "export_format": output_format},
        )
        assert response.status_code == 403


@pytest.mark.django_db
def test_doctor_performance_report_filters_doctor_date_status_and_visibility() -> None:
    from dr_saadat.apps.workforce.models import Doctor

    actor = _report_user(
        "patients.read", "treatments.read", "finance.reports", "doctors.read"
    )
    patient = _patient(actor)
    doctor = Doctor.objects.create(
        first_name="Report", last_name="Doctor", created_by=actor, updated_by=actor
    )
    other = Doctor.objects.create(
        first_name="Other", last_name="Doctor", created_by=actor, updated_by=actor
    )
    today = date(2026, 12, 1)
    session = TreatmentSession.objects.create(
        session_number="DR-RPT-001",
        patient_id=patient.pk,
        session_date=today,
        created_by=actor,
        updated_by=actor,
    )
    old_session = TreatmentSession.objects.create(
        session_number="DR-RPT-002",
        patient_id=patient.pk,
        session_date=date(2026, 11, 30),
        created_by=actor,
        updated_by=actor,
    )

    def add_item(
        *, target: TreatmentSession = session, doctor_id: Any = doctor.pk,
        hidden: bool = False, state: str = "completed",
    ) -> None:
        TreatmentItem.objects.create(
            session=target,
            doctor_id=doctor_id,
            treatment_name_snapshot="Report procedure",
            treatment_price_snapshot=Decimal("10000"),
            discount_amount=Decimal("2000"),
            discount_reason="Approved discount",
            patient_share=Decimal("8000"),
            insurance_share=Decimal("0"),
            hidden_from_reception=hidden,
            status=state,
            created_by=actor,
            updated_by=actor,
        )

    add_item()
    add_item(hidden=True)
    add_item(doctor_id=other.pk)
    add_item(target=old_session)
    add_item(state="planned")
    client = APIClient()
    client.force_authenticate(user=actor)
    url = "/api/v1/finance/reports/doctor-performance/"
    params = {"doctor_id": str(doctor.pk), "date_from": str(today), "date_to": str(today)}
    response = client.get(url, params)
    assert response.status_code == 200, response.data
    assert response.data["item_count"] == 2
    assert response.data["completed_item_count"] == 1
    assert response.data["completed_patient_count"] == 1
    assert response.data["gross_rial"] == 10000
    assert response.data["discount_rial"] == 2000
    assert response.data["free_patient_share_rial"] == 8000
    assert response.data["insured_patient_share_rial"] == 0
    assert response["Cache-Control"] == "private, no-store"
    denied = _report_user("patients.read", "treatments.read", "doctors.read")
    client.force_authenticate(user=denied)
    assert client.get(url, params).status_code == 403
