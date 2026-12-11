"""Regression coverage for treatment sessions, dental notation, and tooth chart history."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date, time, timedelta
from decimal import Decimal
from threading import Barrier
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.db import close_old_connections, connection
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.insurance.models import (
    InsuranceContract,
    InsuranceReferral,
    InsuranceService,
    InsuranceTariffItem,
    InsuranceTariffVersion,
    Insurer,
    Tariff,
    TariffCategory,
    TariffInsuranceServiceMapping,
    TariffVersion,
)
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.application.commands import create_treatment_session
from dr_saadat.apps.treatments.models import (
    DentalNotationPreference,
    PatientToothStatus,
    PatientToothStatusHistory,
    Tooth,
    TreatmentItem,
    TreatmentItemHistory,
    TreatmentItemTooth,
    TreatmentSession,
    TreatmentSessionHistory,
)
from dr_saadat.apps.workforce.models import Doctor

User = get_user_model()


def _admin() -> tuple[Any, APIClient]:
    count = User.objects.count() + 1
    user = User.objects.create_superuser(
        username=f"trm-admin-{count}",
        email=f"trm-admin-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    client = APIClient()
    client.force_authenticate(user=user)
    return user, client


def _limited_client(*permissions: str) -> APIClient:
    count = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"trm-user-{count}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    role = Role.objects.create(code=f"trm_role_{count}", name="Treatment test role")
    role.permissions.set(PermissionCode.objects.filter(code__in=permissions))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"TRM-{count}",
        first_name="Nima",
        last_name=f"Patient {count}",
        created_by=actor,
        updated_by=actor,
    )


def _doctor(actor: Any, *, active: bool = True) -> Doctor:
    count = Doctor.objects.count() + 1
    return Doctor.objects.create(
        first_name="Sara",
        last_name=f"Doctor {count}",
        is_active=active,
        created_by=actor,
        updated_by=actor,
    )


def _assistant() -> Any:
    count = User.objects.count() + 1
    user = User.objects.create_user(
        username=f"trm-assistant-{count}",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    return user


def _create_session(
    client: APIClient, patient: Patient, *, session_date: date | None = None
) -> dict[str, Any]:
    response = client.post(
        "/api/v1/treatments/sessions/",
        {
            "patient_id": str(patient.pk),
            "session_date": (session_date or timezone.localdate()).isoformat(),
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    return response.data


def _create_item(
    client: APIClient,
    session_id: str,
    doctor: Doctor,
    *,
    name: str = "Composite restoration",
    price: str = "1500000.00",
    teeth: list[dict[str, Any]] | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "treatment_name_snapshot": name,
        "treatment_code_snapshot": "REST-01",
        "treatment_price_snapshot": price,
        "doctor_id": str(doctor.pk),
        "tooth_links": teeth or [],
    }
    if extra:
        payload.update(extra)
    response = client.post(
        f"/api/v1/treatments/sessions/{session_id}/items/",
        payload,
        format="json",
    )
    assert response.status_code == 201, response.data
    return response.data


def _appointment(actor: Any, patient: Patient, doctor: Doctor) -> Appointment:
    count = Appointment.objects.count() + 1
    return Appointment.objects.create(
        appointment_number=f"{count:010d}",
        patient_id=patient.pk,
        doctor_id=doctor.pk,
        appointment_date=timezone.localdate(),
        start_time=time(10, 0),
        duration_minutes=30,
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_fdi_catalog_and_palmer_preference_are_complete_and_user_specific() -> None:
    admin, client = _admin()
    response = client.get("/api/v1/treatments/teeth/")

    assert response.status_code == 200
    assert len(response.data) == 52
    assert Tooth.objects.count() == 52
    teeth = {item["fdi_code"]: item for item in response.data}
    assert teeth["11"]["palmer_code"] == "1┘"
    assert teeth["21"]["palmer_code"] == "└1"
    assert teeth["31"]["palmer_code"] == "┌1"
    assert teeth["41"]["palmer_code"] == "1┐"
    assert teeth["51"]["palmer_code"] == "A┘"
    assert teeth["61"]["palmer_code"] == "└A"
    assert teeth["71"]["palmer_code"] == "┌A"
    assert teeth["81"]["palmer_code"] == "A┐"
    quadrant_symbols = {
        "1": ("┘", True),
        "2": ("└", False),
        "3": ("┌", False),
        "4": ("┐", True),
        "5": ("┘", True),
        "6": ("└", False),
        "7": ("┌", False),
        "8": ("┐", True),
    }
    for fdi_code, tooth in teeth.items():
        symbol, position_first = quadrant_symbols[fdi_code[0]]
        position = (
            chr(ord("A") + int(fdi_code[1]) - 1)
            if fdi_code[0] in {"5", "6", "7", "8"}
            else fdi_code[1]
        )
        expected = f"{position}{symbol}" if position_first else f"{symbol}{position}"
        assert tooth["palmer_code"] == expected
    assert teeth["11"]["display_code"] == "11"

    changed = client.put(
        "/api/v1/treatments/preferences/dental-notation/",
        {"notation": "palmer"},
        format="json",
    )
    assert changed.status_code == 200
    assert changed.data["notation"] == DentalNotationPreference.Notation.PALMER
    palmer_catalog = client.get("/api/v1/treatments/teeth/")
    assert {item["fdi_code"]: item for item in palmer_catalog.data}["11"]["display_code"] == "1┘"

    other = User.objects.create_user(username="trm-other-user", password="Strong-test-password-123")
    IdentityProfile.objects.create(user=other)
    other_client = APIClient()
    other_client.force_authenticate(user=other)
    assert (
        other_client.get("/api/v1/treatments/preferences/dental-notation/").data["notation"]
        == DentalNotationPreference.Notation.FDI
    )
    assert admin.pk != other.pk


@pytest.mark.parametrize(
    ("fdi_code", "surface"),
    [
        ("16", "I"),
        ("11", "B"),
        ("16", "F"),
        ("41", "P"),
        ("11", "L"),
    ],
)
@pytest.mark.django_db
def test_tooth_surface_must_match_anatomical_location(fdi_code: str, surface: str) -> None:
    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(client, patient)
    response = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "treatment_name_snapshot": "Surface validation",
            "treatment_price_snapshot": "1000.00",
            "doctor_id": str(doctor.pk),
            "tooth_links": [{"fdi_code": fdi_code, "surfaces": [surface]}],
        },
        format="json",
    )
    assert response.status_code == 400
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0


@pytest.mark.django_db
def test_session_can_hold_multiple_treatment_items_and_multiple_tooth_surfaces() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(client, patient)
    first = _create_item(
        client,
        session["id"],
        doctor,
        teeth=[
            {"fdi_code": "16", "surfaces": ["O", "M"]},
            {"fdi_code": "11", "surfaces": ["I"]},
        ],
    )
    second = _create_item(
        client,
        session["id"],
        doctor,
        name="Root canal treatment",
        price="4500000.00",
        teeth=[{"fdi_code": "26", "surfaces": ["O"]}],
    )

    assert first["is_manual"] is True
    assert first["treatment_name_snapshot"] == "Composite restoration"
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 2
    assert TreatmentItemTooth.objects.filter(treatment_item_id=first["id"]).count() == 3
    assert (
        TreatmentItemHistory.objects.filter(
            treatment_item_id__in=[first["id"], second["id"]],
            change_type=TreatmentItemHistory.ChangeType.CREATED,
        ).count()
        == 2
    )

    detail = client.get(f"/api/v1/treatments/sessions/{session['id']}/")
    assert detail.status_code == 200
    assert len(detail.data["items"]) == 2
    assert PatientToothStatus.objects.filter(patient_id=patient.pk).count() == 0
    audit_actions = set(
        AuditEvent.objects.filter(module="treatments").values_list("action", flat=True)
    )
    assert audit_actions == {
        "treatments.session.created",
        "treatments.item.created",
    }


@pytest.mark.django_db
def test_invalid_fdi_codes_surfaces_and_duplicate_teeth_are_rejected() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(client, patient)
    url = f"/api/v1/treatments/sessions/{session['id']}/items/"

    invalid_surfaces = client.post(
        url,
        {
            "treatment_name_snapshot": "Invalid anterior surface",
            "treatment_price_snapshot": "1000.00",
            "doctor_id": str(doctor.pk),
            "tooth_links": [{"fdi_code": "11", "surfaces": ["O"]}],
        },
        format="json",
    )
    invalid_code = client.post(
        url,
        {
            "treatment_name_snapshot": "Unknown tooth",
            "treatment_price_snapshot": "1000.00",
            "doctor_id": str(doctor.pk),
            "tooth_links": [{"fdi_code": "19", "surfaces": ["O"]}],
        },
        format="json",
    )
    duplicate_tooth = client.post(
        url,
        {
            "treatment_name_snapshot": "Duplicate tooth",
            "treatment_price_snapshot": "1000.00",
            "doctor_id": str(doctor.pk),
            "tooth_links": [
                {"fdi_code": "16", "surfaces": ["O"]},
                {"fdi_code": "16", "surfaces": ["M"]},
            ],
        },
        format="json",
    )

    assert invalid_surfaces.status_code == 400
    assert invalid_code.status_code == 400
    assert duplicate_tooth.status_code == 400
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0


@pytest.mark.django_db
def test_session_requires_active_patient_and_matching_appointment() -> None:
    admin, client = _admin()
    first_patient = _patient(admin)
    second_patient = _patient(admin)
    doctor = _doctor(admin)
    appointment = _appointment(admin, first_patient, doctor)

    mismatch = client.post(
        "/api/v1/treatments/sessions/",
        {
            "patient_id": str(second_patient.pk),
            "appointment_id": str(appointment.pk),
        },
        format="json",
    )
    matching = client.post(
        "/api/v1/treatments/sessions/",
        {
            "patient_id": str(first_patient.pk),
            "appointment_id": str(appointment.pk),
        },
        format="json",
    )

    assert mismatch.status_code == 400
    assert matching.status_code == 201
    missing_patient = client.post(
        "/api/v1/treatments/sessions/",
        {"patient_id": "00000000-0000-4000-8000-000000000099"},
        format="json",
    )
    assert missing_patient.status_code == 400


@pytest.mark.django_db
def test_treatment_item_requires_active_doctor_and_active_assistant() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    session = _create_session(client, patient)
    inactive_doctor = _doctor(admin, active=False)
    active_doctor = _doctor(admin)
    assistant = _assistant()

    def payload(doctor: Doctor, assistant_id: int | None) -> dict[str, Any]:
        return {
            "treatment_name_snapshot": "Dental examination",
            "treatment_price_snapshot": "500000.00",
            "doctor_id": str(doctor.pk),
            "assistant_user_id": assistant_id,
        }

    inactive = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        payload(inactive_doctor, None),
        format="json",
    )
    latest_user_pk = User.objects.order_by("-pk").values_list("pk", flat=True).first()
    assert latest_user_pk is not None
    missing_user_id = latest_user_pk + 1
    assert not User.objects.filter(pk=missing_user_id).exists()
    missing_assistant = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        payload(active_doctor, missing_user_id),
        format="json",
    )
    valid = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        payload(active_doctor, assistant.pk),
        format="json",
    )

    assert inactive.status_code == 400
    assert missing_assistant.status_code == 400
    assert valid.status_code == 201
    assert valid.data["assistant_user_id"] == assistant.pk


@pytest.mark.django_db
def test_discount_share_rules_and_tariff_snapshots_are_enforced() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(client, patient)
    url = f"/api/v1/treatments/sessions/{session['id']}/items/"
    base = {
        "treatment_name_snapshot": "Crown",
        "treatment_price_snapshot": "1000.00",
        "doctor_id": str(doctor.pk),
    }
    too_large = client.post(
        url,
        {**base, "discount_amount": "1001.00", "discount_reason": "Approval"},
        format="json",
    )
    missing_reason = client.post(url, {**base, "discount_amount": "100.00"}, format="json")
    over_allocated = client.post(
        url,
        {
            **base,
            "discount_amount": "100.00",
            "discount_reason": "Clinic discount",
            "insurance_share": "600.00",
            "patient_share": "400.00",
        },
        format="json",
    )
    under_allocated = client.post(
        url,
        {
            "doctor_id": str(doctor.pk),
            "treatment_name_snapshot": "Partial",
            "treatment_price_snapshot": "1000.00",
            "insurance_share": "400.00",
            "patient_share": "400.00",
        },
        format="json",
    )
    uninsured = client.post(url, base, format="json")
    missing_alternative_snapshot = client.post(
        url,
        {
            **base,
            "insurance_alternative_id": "c1b2f3e4-0000-4000-8000-000000000002",
        },
        format="json",
    )
    missing_letter_snapshot = client.post(
        url,
        {
            **base,
            "insurance_letter_id": "c1b2f3e4-0000-4000-8000-000000000003",
        },
        format="json",
    )
    orphaned_letter_snapshot = client.post(
        url,
        {
            **base,
            "insurance_letter_snapshot": {"letter_number": "LTR-100"},
        },
        format="json",
    )
    insurer = Insurer.objects.create(
        code="INS-INS04-REF",
        name="INS-04 Referral Test Insurer",
        created_by=admin,
        updated_by=admin,
    )
    contract = InsuranceContract.objects.create(
        insurer=insurer,
        contract_number="REF-CTR-01",
        name="Referral test contract",
        valid_from=timezone.localdate() - timedelta(days=1),
        valid_to=timezone.localdate() + timedelta(days=365),
        status=InsuranceContract.Status.ACTIVE,
        created_by=admin,
        updated_by=admin,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        contract=contract,
        referral_number="LTR-100",
        policy_number="POL-100",
        cap_amount_rial=500,
        franchise_percent="20.00",
        created_by=admin,
    )
    valid = client.post(
        url,
        {
            **base,
            "treatment_code_snapshot": "CRN-01",
            "insurance_referral_id": str(referral.pk),
            "discount_amount": "100.00",
            "discount_reason": "Clinic discount",
            "confirm_referral_cap_overflow": True,
        },
        format="json",
    )

    assert too_large.status_code == 400
    assert missing_reason.status_code == 400
    assert over_allocated.status_code == 400
    assert under_allocated.status_code == 400
    assert uninsured.status_code == 201
    assert uninsured.data["insurance_share"] == "0.00"
    assert uninsured.data["patient_share"] == "1000.00"
    assert missing_alternative_snapshot.status_code == 400
    assert missing_letter_snapshot.status_code == 400
    assert orphaned_letter_snapshot.status_code == 400
    assert valid.status_code == 201
    assert valid.data["insurance_alternative_snapshot"] == {}
    assert valid.data["insurance_referral_id"] == str(referral.pk)
    assert valid.data["insurance_share"] == "500.00"
    assert valid.data["patient_share"] == "400.00"
    assert valid.data["insurance_letter_snapshot"]["franchise_amount_rial"] == 200
    assert valid.data["insurance_letter_snapshot"]["remaining_cap_before_rial"] == 500
    assert valid.data["insurance_letter_snapshot"]["cap_overage_rial"] == 300
    submitted = client.post(
        f"/api/v1/insurance/referrals/{referral.pk}/submit/",
        {"note": "Submitted to insurer"},
        format="json",
    )
    blocked_edit = client.patch(
        f"/api/v1/treatments/items/{valid.data['id']}/",
        {"note": "Must be blocked"},
        format="json",
    )
    reverted = client.post(
        f"/api/v1/insurance/referrals/{referral.pk}/revert/",
        {"note": "Insurer returned the letter"},
        format="json",
    )
    assert submitted.status_code == 200
    assert submitted.data["is_sent"] is True
    assert blocked_edit.status_code == 409
    assert reverted.status_code == 200
    assert reverted.data["is_sent"] is False

    immutable = client.patch(
        f"/api/v1/treatments/items/{valid.data['id']}/",
        {
            "treatment_name_snapshot": "Changed snapshot",
            "treatment_price_snapshot": "1.00",
            "insurance_letter_snapshot": {"letter_number": "CHANGED"},
        },
        format="json",
    )
    assert immutable.status_code == 400

    edited = client.patch(
        f"/api/v1/treatments/items/{valid.data['id']}/",
        {
            "note": "Reviewed",
            "discount_amount": "150.00",
            "discount_reason": "Revised discount",
            "confirm_referral_cap_overflow": True,
        },
        format="json",
    )
    assert edited.status_code == 200
    assert edited.data["treatment_name_snapshot"] == "Crown"
    assert edited.data["insurance_share"] == "500.00"
    assert edited.data["patient_share"] == "350.00"
    referral_at_cap = client.get(f"/api/v1/insurance/referrals/{referral.pk}/")
    assert referral_at_cap.status_code == 200
    assert referral_at_cap.data["used_cap_rial"] == 500
    assert referral_at_cap.data["remaining_cap_rial"] == 0
    cancelled = client.patch(
        f"/api/v1/treatments/items/{valid.data['id']}/",
        {"status": TreatmentItem.Status.CANCELLED},
        format="json",
    )
    assert cancelled.status_code == 200
    referral_after_cancel = client.get(f"/api/v1/insurance/referrals/{referral.pk}/")
    assert referral_after_cancel.data["remaining_cap_rial"] == 500
    history = client.get(f"/api/v1/treatments/sessions/{session['id']}/history/")
    assert history.status_code == 200
    item_history_group = next(
        group
        for group in history.data["item_history"]
        if group["treatment_item_id"] == valid.data["id"]
    )
    item_history = item_history_group["history"]
    update_event = next(entry for entry in item_history if entry["change_type"] == "updated")
    create_event = next(entry for entry in item_history if entry["change_type"] == "created")
    assert update_event["before_data"]["discount_amount"] == "100.00"
    assert update_event["after_data"]["discount_amount"] == "150.00"
    assert create_event["after_data"]["insurance_letter_snapshot"]["referral_id"] == str(
        referral.pk
    )


@pytest.mark.django_db
def test_item_and_session_status_transitions_require_approval_and_keep_history() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(client, patient)
    item = _create_item(client, session["id"], doctor)
    direct_completion = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "treatment_name_snapshot": "Bypass approval",
            "treatment_price_snapshot": "1000.00",
            "doctor_id": str(doctor.pk),
            "status": TreatmentItem.Status.COMPLETED,
        },
        format="json",
    )
    limited = _limited_client("patients.read", "treatments.read", "treatments.update")

    denied = limited.patch(
        f"/api/v1/treatments/items/{item['id']}/",
        {"status": TreatmentItem.Status.COMPLETED},
        format="json",
    )
    invalid_transition = client.patch(
        f"/api/v1/treatments/items/{item['id']}/",
        {"status": TreatmentItem.Status.COMPLETED},
        format="json",
    )
    session_approval_denied = limited.patch(
        f"/api/v1/treatments/sessions/{session['id']}/",
        {"status": TreatmentSession.Status.COMPLETED},
        format="json",
    )
    in_progress = limited.patch(
        f"/api/v1/treatments/items/{item['id']}/",
        {"status": TreatmentItem.Status.IN_PROGRESS},
        format="json",
    )
    completed = client.patch(
        f"/api/v1/treatments/items/{item['id']}/",
        {"status": TreatmentItem.Status.COMPLETED},
        format="json",
    )
    close_session = client.patch(
        f"/api/v1/treatments/sessions/{session['id']}/",
        {"status": TreatmentSession.Status.COMPLETED},
        format="json",
    )
    edit_closed = client.patch(
        f"/api/v1/treatments/items/{item['id']}/",
        {"note": "Late edit"},
        format="json",
    )

    assert direct_completion.status_code == 400
    assert denied.status_code == 403
    assert session_approval_denied.status_code == 403
    assert invalid_transition.status_code == 409
    assert in_progress.status_code == 200
    assert completed.status_code == 200
    assert close_session.status_code == 200
    assert edit_closed.status_code == 409
    history = client.get(f"/api/v1/treatments/sessions/{session['id']}/history/")
    assert history.status_code == 200
    statuses = [
        entry["after_data"]["status"] for entry in history.data["item_history"][0]["history"]
    ]
    assert statuses == [
        TreatmentItem.Status.PLANNED,
        TreatmentItem.Status.IN_PROGRESS,
        TreatmentItem.Status.COMPLETED,
    ]
    assert all(
        entry["changed_by_id"] is not None and entry["changed_at"]
        for entry in history.data["item_history"][0]["history"]
    )
    assert TreatmentSessionHistory.objects.filter(session_id=session["id"]).count() == 2
    assert all(
        entry["changed_by_id"] == admin.pk and entry["changed_at"]
        for entry in history.data["session_history"]
    )


@pytest.mark.django_db
@pytest.mark.parametrize(
    "tooth_status",
    [
        PatientToothStatus.Status.UNTREATED,
        PatientToothStatus.Status.NEEDS_EVALUATION,
    ],
)
def test_patient_tooth_chart_accepts_required_clinical_statuses(
    tooth_status: str,
) -> None:
    admin, client = _admin()
    patient = _patient(admin)
    response = client.patch(
        f"/api/v1/treatments/patients/{patient.pk}/teeth/16/status/",
        {"status": tooth_status},
        format="json",
    )
    assert response.status_code == 200
    assert response.data["status"] == tooth_status


@pytest.mark.django_db
def test_tooth_chart_status_is_independent_and_has_append_only_history() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(client, patient)
    _create_item(
        client,
        session["id"],
        doctor,
        teeth=[{"fdi_code": "16", "surfaces": ["O"]}],
    )

    chart = client.get(f"/api/v1/treatments/patients/{patient.pk}/tooth-chart/")
    assert chart.status_code == 200
    first = {item["fdi_code"]: item for item in chart.data}["16"]
    assert first["status"] == "unrecorded"
    assert PatientToothStatus.objects.filter(patient_id=patient.pk).count() == 0

    caries = client.patch(
        f"/api/v1/treatments/patients/{patient.pk}/teeth/16/status/",
        {"status": PatientToothStatus.Status.CARIES, "note": "Distal lesion"},
        format="json",
    )
    restored = client.patch(
        f"/api/v1/treatments/patients/{patient.pk}/teeth/16/status/",
        {"status": PatientToothStatus.Status.RESTORED, "note": "Restoration completed"},
        format="json",
    )
    assert caries.status_code == 200
    assert restored.status_code == 200

    updated_chart = client.get(f"/api/v1/treatments/patients/{patient.pk}/tooth-chart/")
    assert {item["fdi_code"]: item for item in updated_chart.data}["16"][
        "status"
    ] == PatientToothStatus.Status.RESTORED
    history = client.get(f"/api/v1/treatments/patients/{patient.pk}/teeth/16/history/")
    assert history.status_code == 200
    assert len(history.data) == 2
    assert history.data[0]["old_status"] == ""
    assert history.data[0]["new_status"] == PatientToothStatus.Status.CARIES
    assert history.data[1]["old_status"] == PatientToothStatus.Status.CARIES
    assert history.data[1]["new_status"] == PatientToothStatus.Status.RESTORED
    assert all(entry["changed_by_id"] == admin.pk and entry["changed_at"] for entry in history.data)
    assert PatientToothStatusHistory.objects.filter(patient_id=patient.pk).count() == 2


@pytest.mark.django_db
def test_treatment_history_access_depends_on_permissions() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    session = _create_session(client, patient)

    read_only = _limited_client("patients.read", "treatments.read")
    visible_session = read_only.get(f"/api/v1/treatments/sessions/{session['id']}/")
    history_denied = read_only.get(f"/api/v1/treatments/sessions/{session['id']}/history/")
    write_denied = read_only.patch(
        f"/api/v1/treatments/sessions/{session['id']}/",
        {"note": "Read-only actor"},
        format="json",
    )

    history_reader = _limited_client(
        "patients.read",
        "treatments.read",
        "treatments.history.read",
    )
    visible_history = history_reader.get(f"/api/v1/treatments/sessions/{session['id']}/history/")

    assert visible_session.status_code == 200
    assert history_denied.status_code == 403
    assert write_denied.status_code == 403
    assert visible_history.status_code == 200


@pytest.mark.django_db
def test_treatment_session_numbers_are_sequential_and_records_cannot_be_deleted() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    first = _create_session(client, patient)
    second = _create_session(client, patient)
    doctor = _doctor(admin)
    item = _create_item(client, first["id"], doctor)

    assert first["session_number"] == "TR-000001"
    assert second["session_number"] == "TR-000002"
    assert client.delete(f"/api/v1/treatments/sessions/{first['id']}/").status_code == 405
    assert client.delete(f"/api/v1/treatments/items/{item['id']}/").status_code == 405


@pytest.mark.django_db
def test_tooth_chart_read_and_manage_permissions_are_separate() -> None:
    admin, _ = _admin()
    patient = _patient(admin)
    read_without_chart_permission = _limited_client("patients.read", "treatments.read")
    denied_read = read_without_chart_permission.get(
        f"/api/v1/treatments/patients/{patient.pk}/tooth-chart/"
    )
    chart_reader = _limited_client("patients.read", "treatments.tooth_chart.read")
    allowed_read = chart_reader.get(f"/api/v1/treatments/patients/{patient.pk}/tooth-chart/")
    denied_write = chart_reader.patch(
        f"/api/v1/treatments/patients/{patient.pk}/teeth/16/status/",
        {"status": PatientToothStatus.Status.CARIES},
        format="json",
    )
    chart_manager = _limited_client("patients.read", "treatments.tooth_chart.manage")
    allowed_write = chart_manager.patch(
        f"/api/v1/treatments/patients/{patient.pk}/teeth/16/status/",
        {"status": PatientToothStatus.Status.CARIES},
        format="json",
    )

    assert denied_read.status_code == 403
    assert allowed_read.status_code == 200
    assert denied_write.status_code == 403
    assert allowed_write.status_code == 200


@pytest.mark.django_db(transaction=True)
def test_treatment_session_number_sequence_is_safe_under_concurrent_creation() -> None:
    if connection.vendor != "postgresql":
        pytest.skip("Row-lock concurrency is verified on PostgreSQL.")
    admin, _ = _admin()
    patients = (_patient(admin), _patient(admin))
    barrier = Barrier(2)

    def create_session(index: int) -> str:
        close_old_connections()
        try:
            actor = User.objects.get(pk=admin.pk)
            barrier.wait(timeout=10)
            session = create_treatment_session(
                patient_id=patients[index - 1].pk,
                appointment_id=None,
                session_date=timezone.localdate(),
                note=f"Concurrent session {index}",
                actor=actor,
            )
            return session.session_number
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        numbers = list(executor.map(create_session, (1, 2)))

    assert sorted(numbers) == ["TR-000001", "TR-000002"]
    assert TreatmentSession.objects.count() == 2


@pytest.mark.django_db
def test_tariff_backed_treatment_rejects_legacy_mapping_and_uses_server_tariff() -> None:
    actor, client = _admin()
    patient = _patient(actor)
    doctor = _doctor(actor)
    session = _create_session(client, patient, session_date=date(2026, 12, 1))

    insurer = Insurer.objects.create(
        code="INS-INS04",
        name="INS-04 Test Insurer",
        created_by=actor,
        updated_by=actor,
    )
    category = TariffCategory.objects.create(
        code="INS04-CAT",
        name="INS-04 Category",
        created_by=actor,
        updated_by=actor,
    )
    tariff = Tariff.objects.create(
        code="INS04-TAR",
        name="Authoritative treatment title",
        category=category,
        created_by=actor,
        updated_by=actor,
    )
    version = TariffVersion.objects.create(
        tariff=tariff,
        version_number=1,
        price_rial=2_000_000,
        valid_from=date(2026, 1, 1),
        created_by=actor,
    )
    service = InsuranceService.objects.create(
        insurer=insurer,
        code="INS04-SVC",
        title="Legacy insurer service mapping",
        created_by=actor,
        updated_by=actor,
    )
    mapping = TariffInsuranceServiceMapping.objects.create(
        tariff=tariff,
        insurance_service=service,
        created_by=actor,
        updated_by=actor,
    )

    legacy_mapping_response = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "tariff_reference_id": str(tariff.pk),
            "insurance_alternative_mapping_id": str(mapping.pk),
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )
    assert legacy_mapping_response.status_code == 400
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0

    response = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "tariff_reference_id": str(tariff.pk),
            "treatment_code_snapshot": "CLIENT-CODE",
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    assert response.data["tariff_id"] == str(tariff.pk)
    assert response.data["tariff_reference_id"] == str(tariff.pk)
    assert response.data["treatment_name_snapshot"] == tariff.name
    assert response.data["treatment_code_snapshot"] == tariff.code
    assert response.data["treatment_price_snapshot"] == "2000000.00"
    assert response.data["patient_share"] == "2000000.00"
    assert response.data["tariff_snapshot"]["version"]["id"] == str(version.pk)
    assert response.data["insurance_alternative_mapping_id"] is None
    assert response.data["insurance_alternative_snapshot"] == {}


@pytest.mark.django_db(transaction=True)
def test_insurance_referral_capacity_is_safe_under_concurrent_treatment_creation() -> None:
    if connection.vendor != "postgresql":
        pytest.skip("Referral row-lock concurrency is verified on PostgreSQL.")

    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    sessions = (
        _create_session(client, patient),
        _create_session(client, patient),
    )
    insurer = Insurer.objects.create(
        code=f"INS-21-{patient.pk.hex[:8]}",
        name=f"INS-21 Concurrency insurer {patient.pk.hex[:8]}",
        created_by=admin,
        updated_by=admin,
    )
    contract = InsuranceContract.objects.create(
        insurer=insurer,
        contract_number=f"INS-21-{patient.pk.hex[:8]}",
        name="INS-21 concurrency contract",
        valid_from=timezone.localdate() - timedelta(days=1),
        valid_to=timezone.localdate() + timedelta(days=365),
        status=InsuranceContract.Status.ACTIVE,
        created_by=admin,
        updated_by=admin,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        contract=contract,
        referral_number=f"INS-21-{patient.pk.hex[:8]}",
        cap_amount_rial=800,
        franchise_percent=Decimal("20.00"),
        created_by=admin,
    )
    barrier = Barrier(2)

    def create_item(session_id: str) -> tuple[int, dict[str, Any]]:
        close_old_connections()
        try:
            actor = User.objects.get(pk=admin.pk)
            thread_client = APIClient()
            thread_client.force_authenticate(user=actor)
            barrier.wait(timeout=10)
            response = thread_client.post(
                f"/api/v1/treatments/sessions/{session_id}/items/",
                {
                    "treatment_name_snapshot": "Concurrent insured treatment",
                    "treatment_price_snapshot": "1000.00",
                    "doctor_id": str(doctor.pk),
                    "insurance_referral_id": str(referral.pk),
                    "confirm_referral_cap_overflow": True,
                },
                format="json",
            )
            return response.status_code, response.data
        finally:
            close_old_connections()

    session_ids = (sessions[0]["id"], sessions[1]["id"])
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(create_item, session_ids))

    assert [status_code for status_code, _ in results] == [201, 201]
    insurance_shares = sorted(Decimal(data["insurance_share"]) for _, data in results)
    patient_shares = sorted(Decimal(data["patient_share"]) for _, data in results)
    assert insurance_shares == [Decimal("0.00"), Decimal("800.00")]
    assert patient_shares == [Decimal("200.00"), Decimal("1000.00")]

    refreshed = client.get(f"/api/v1/insurance/referrals/{referral.pk}/")
    assert refreshed.status_code == 200
    assert refreshed.data["used_cap_rial"] == 800
    assert refreshed.data["remaining_cap_rial"] == 0
    assert TreatmentItem.objects.filter(insurance_referral=referral).count() == 2


@pytest.mark.django_db
def test_mode_b_same_service_uses_server_tariff_franchise_and_confirmed_referral_cap() -> None:
    actor, client = _admin()
    patient = _patient(actor)
    doctor = _doctor(actor)
    session_date = date(2026, 12, 1)
    session = _create_session(client, patient, session_date=session_date)
    insurer = Insurer.objects.create(
        code="INS10-SAME",
        name="INS-10 Same-service insurer",
        created_by=actor,
        updated_by=actor,
    )
    contract = InsuranceContract.objects.create(
        insurer=insurer,
        contract_number="INS10-CONTRACT",
        name="INS-10 active contract",
        valid_from=date(2026, 1, 1),
        valid_to=date(2027, 12, 31),
        status=InsuranceContract.Status.ACTIVE,
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        contract=contract,
        referral_number="INS10-REF",
        cap_amount_rial=700,
        franchise_percent=Decimal("20.00"),
        created_by=actor,
    )
    category = TariffCategory.objects.create(
        code="INS10-CAT",
        name="INS-10 category",
        created_by=actor,
        updated_by=actor,
    )
    tariff = Tariff.objects.create(
        code="INS10-TAR",
        name="Same performed and insured service",
        category=category,
        created_by=actor,
        updated_by=actor,
    )
    version = TariffVersion.objects.create(
        tariff=tariff,
        version_number=1,
        price_rial=1000,
        valid_from=date(2026, 1, 1),
        created_by=actor,
    )
    payload = {
        "tariff_reference_id": str(tariff.pk),
        "insurance_referral_id": str(referral.pk),
        "discount_amount": "50.00",
        "discount_reason": "Approved patient discount",
        "doctor_id": str(doctor.pk),
    }

    unconfirmed = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        payload,
        format="json",
    )

    assert unconfirmed.status_code == 400
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0

    confirmed = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {**payload, "confirm_referral_cap_overflow": True},
        format="json",
    )
    assert confirmed.status_code == 201, confirmed.data
    assert confirmed.data["treatment_name_snapshot"] == tariff.name
    assert confirmed.data["treatment_code_snapshot"] == tariff.code
    assert confirmed.data["treatment_price_snapshot"] == "1000.00"
    assert confirmed.data["tariff_snapshot"]["version"]["id"] == str(version.pk)
    assert confirmed.data["insurance_referral_id"] == str(referral.pk)
    assert confirmed.data["insurance_alternative_mapping_id"] is None
    assert confirmed.data["insurance_alternative_snapshot"] == {}
    assert confirmed.data["insurance_share"] == "700.00"
    assert confirmed.data["patient_share"] == "250.00"
    assert confirmed.data["insurance_letter_snapshot"]["franchise_amount_rial"] == 200
    assert confirmed.data["insurance_letter_snapshot"]["insurance_share_before_cap_rial"] == 800
    assert confirmed.data["insurance_letter_snapshot"]["cap_overage_rial"] == 100
    assert confirmed.data["insurance_letter_snapshot"]["patient_share_rial"] == 250


@pytest.mark.django_db
def test_mode_b_rejects_replacement_mapping_and_client_share_overrides() -> None:
    actor, client = _admin()
    patient = _patient(actor)
    doctor = _doctor(actor)
    session = _create_session(client, patient, session_date=date(2026, 12, 1))
    insurer = Insurer.objects.create(
        code="INS10-MAP",
        name="INS-10 Mapping insurer",
        created_by=actor,
        updated_by=actor,
    )
    contract = InsuranceContract.objects.create(
        insurer=insurer,
        contract_number="INS10-MAP-CONTRACT",
        name="INS-10 mapping contract",
        valid_from=date(2026, 1, 1),
        valid_to=date(2027, 12, 31),
        status=InsuranceContract.Status.ACTIVE,
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        contract=contract,
        referral_number="INS10-MAP-REF",
        cap_amount_rial=5000,
        franchise_percent=Decimal("10.00"),
        created_by=actor,
    )
    category = TariffCategory.objects.create(
        code="INS10-MAP-CAT",
        name="INS-10 mapping category",
        created_by=actor,
        updated_by=actor,
    )
    tariff = Tariff.objects.create(
        code="INS10-MAP-TAR",
        name="Performed service",
        category=category,
        created_by=actor,
        updated_by=actor,
    )
    TariffVersion.objects.create(
        tariff=tariff,
        version_number=1,
        price_rial=1000,
        valid_from=date(2026, 1, 1),
        created_by=actor,
    )
    service = InsuranceService.objects.create(
        insurer=insurer,
        code="INS10-REPLACEMENT",
        title="Different insurer-facing service",
        created_by=actor,
        updated_by=actor,
    )
    mapping = TariffInsuranceServiceMapping.objects.create(
        tariff=tariff,
        insurance_service=service,
        created_by=actor,
        updated_by=actor,
    )

    mapped = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "tariff_reference_id": str(tariff.pk),
            "insurance_referral_id": str(referral.pk),
            "insurance_alternative_mapping_id": str(mapping.pk),
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )
    plain = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "tariff_reference_id": str(tariff.pk),
            "insurance_referral_id": str(referral.pk),
            "insurance_share": "900.00",
            "patient_share": "100.00",
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )

    assert mapped.status_code == 400
    assert plain.status_code == 400
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0


@pytest.mark.django_db
def test_mode_b_requires_contract_valid_on_treatment_date() -> None:
    actor, client = _admin()
    patient = _patient(actor)
    doctor = _doctor(actor)
    session_date = date(2026, 12, 1)
    session = _create_session(client, patient, session_date=session_date)
    insurer = Insurer.objects.create(
        code="INS10-EXP",
        name="INS-10 Expired insurer",
        created_by=actor,
        updated_by=actor,
    )
    contract = InsuranceContract.objects.create(
        insurer=insurer,
        contract_number="INS10-EXP-CONTRACT",
        name="Expired INS-10 contract",
        valid_from=date(2026, 1, 1),
        valid_to=date(2026, 11, 30),
        status=InsuranceContract.Status.ACTIVE,
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        contract=contract,
        referral_number="INS10-EXP-REF",
        cap_amount_rial=5000,
        franchise_percent=Decimal("10.00"),
        created_by=actor,
    )

    response = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "treatment_name_snapshot": "Expired contract treatment",
            "treatment_price_snapshot": "1000.00",
            "insurance_referral_id": str(referral.pk),
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )

    assert response.status_code == 400
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0


@pytest.mark.django_db
def test_mode_b_update_requires_confirmation_when_discount_recalculation_overflows_cap() -> None:
    actor, client = _admin()
    patient = _patient(actor)
    doctor = _doctor(actor)
    session = _create_session(client, patient, session_date=date(2026, 12, 1))
    insurer = Insurer.objects.create(
        code="INS10-UPD",
        name="INS-10 Update insurer",
        created_by=actor,
        updated_by=actor,
    )
    contract = InsuranceContract.objects.create(
        insurer=insurer,
        contract_number="INS10-UPD-CONTRACT",
        name="INS-10 update contract",
        valid_from=date(2026, 1, 1),
        valid_to=date(2027, 12, 31),
        status=InsuranceContract.Status.ACTIVE,
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        contract=contract,
        referral_number="INS10-UPD-REF",
        cap_amount_rial=1500,
        franchise_percent=Decimal("20.00"),
        created_by=actor,
    )
    first = _create_item(
        client,
        session["id"],
        doctor,
        price="1000.00",
        extra={"insurance_referral_id": str(referral.pk)},
    )
    second = _create_item(
        client,
        session["id"],
        doctor,
        price="1000.00",
        extra={
            "insurance_referral_id": str(referral.pk),
            "confirm_referral_cap_overflow": True,
        },
    )

    rejected = client.patch(
        f"/api/v1/treatments/items/{second['id']}/",
        {"discount_amount": "50.00", "discount_reason": "Approved discount"},
        format="json",
    )
    confirmed = client.patch(
        f"/api/v1/treatments/items/{second['id']}/",
        {
            "discount_amount": "50.00",
            "discount_reason": "Approved discount",
            "confirm_referral_cap_overflow": True,
        },
        format="json",
    )

    assert first["insurance_share"] == "800.00"
    assert second["insurance_share"] == "700.00"
    assert rejected.status_code == 400
    assert confirmed.status_code == 200, confirmed.data
    assert confirmed.data["insurance_share"] == "700.00"
    assert confirmed.data["patient_share"] == "250.00"


@pytest.mark.django_db
def test_mode_a_manual_treatment_assigns_net_amount_entirely_to_patient() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(client, patient)
    response = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "treatment_name_snapshot": "Mode A restoration",
            "treatment_price_snapshot": "1000.00",
            "discount_amount": "100.00",
            "discount_reason": "Approved clinic discount",
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )

    assert response.status_code == 201, response.data
    assert response.data["insurance_referral_id"] is None
    assert response.data["insurance_share"] == "0.00"
    assert response.data["patient_share"] == "900.00"


@pytest.mark.django_db
def test_mode_a_rejects_client_supplied_insurer_share_on_manual_treatment() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(client, patient)
    response = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "treatment_name_snapshot": "Mode A cannot bill insurer",
            "treatment_price_snapshot": "1000.00",
            "insurance_share": "400.00",
            "patient_share": "600.00",
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )

    assert response.status_code == 400
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0


@pytest.mark.django_db
def test_mode_a_rejects_client_supplied_insurer_share_on_tariff_treatment() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(client, patient, session_date=date(2026, 12, 1))
    category = TariffCategory.objects.create(
        code="INS09-CAT",
        name="INS-09 category",
        created_by=admin,
        updated_by=admin,
    )
    tariff = Tariff.objects.create(
        code="INS09-TAR",
        name="INS-09 tariff",
        category=category,
        created_by=admin,
        updated_by=admin,
    )
    TariffVersion.objects.create(
        tariff=tariff,
        version_number=1,
        price_rial=2000,
        valid_from=date(2026, 1, 1),
        created_by=admin,
    )
    response = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "tariff_reference_id": str(tariff.pk),
            "insurance_share": "500.00",
            "patient_share": "1500.00",
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )

    assert response.status_code == 400
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0


@pytest.mark.django_db
def test_mode_a_update_cannot_reassign_patient_share_to_insurer() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(client, patient)
    item = _create_item(client, session["id"], doctor)

    rejected = client.patch(
        f"/api/v1/treatments/items/{item['id']}/",
        {"insurance_share": "100.00", "patient_share": "1499900.00"},
        format="json",
    )
    discounted = client.patch(
        f"/api/v1/treatments/items/{item['id']}/",
        {"discount_amount": "100.00", "discount_reason": "Approved discount"},
        format="json",
    )

    assert rejected.status_code == 400
    assert discounted.status_code == 200, discounted.data
    assert discounted.data["insurance_share"] == "0.00"
    assert discounted.data["patient_share"] == "1499900.00"


@pytest.mark.django_db
def test_mode_c_uses_insurer_tariff_item_and_preserves_its_snapshot() -> None:
    actor, client = _admin()
    patient = _patient(actor)
    doctor = _doctor(actor)
    session = _create_session(client, patient, session_date=date(2026, 12, 1))
    insurer = Insurer.objects.create(
        code="INS11-NEW-C",
        name="INS-11 New catalogue insurer",
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=insurer,
        expires_at=date(2027, 12, 31),
        referral_number="INS11-NEW-C-REF",
        cap_amount_rial=5000,
        franchise_percent=Decimal("20.00"),
        created_by=actor,
    )
    category = TariffCategory.objects.create(
        code="INS11-NEW-CAT",
        name="INS-11 New catalogue category",
        created_by=actor,
        updated_by=actor,
    )
    actual_tariff = Tariff.objects.create(
        code="INS11-NEW-ACTUAL",
        name="Actual treatment",
        category=category,
        created_by=actor,
        updated_by=actor,
    )
    TariffVersion.objects.create(
        tariff=actual_tariff,
        version_number=1,
        price_rial=1500,
        valid_from=date(2026, 1, 1),
        created_by=actor,
    )

    first_version = client.post(
        f"/api/v1/insurance/insurers/{insurer.pk}/tariff-versions/",
        {
            "items": [
                {"code": "INS-REPL-01", "description": "Replacement service", "price_rial": 1000}
            ]
        },
        format="json",
    )
    assert first_version.status_code == 201, first_version.data
    first_item_id = first_version.data["items"][0]["id"]

    response = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "tariff_reference_id": str(actual_tariff.pk),
            "insurance_referral_id": str(referral.pk),
            "insurance_alternative_tariff_item_id": first_item_id,
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    assert response.data["treatment_name_snapshot"] == actual_tariff.name
    assert response.data["treatment_code_snapshot"] == actual_tariff.code
    assert response.data["treatment_price_snapshot"] == "1500.00"
    assert response.data["insurance_alternative_tariff_item_id"] == first_item_id
    assert response.data["insurance_alternative_tariff_snapshot"]["price_rial"] == 1000
    assert response.data["insurance_share"] == "800.00"
    assert response.data["patient_share"] == "700.00"
    assert response.data["insurance_letter_snapshot"]["tariff_difference_patient_rial"] == 500

    second_version = client.post(
        f"/api/v1/insurance/insurers/{insurer.pk}/tariff-versions/",
        {
            "items": [
                {"code": "INS-REPL-01", "description": "Replacement service", "price_rial": 1200}
            ]
        },
        format="json",
    )
    assert second_version.status_code == 201, second_version.data
    assert second_version.data["version_number"] == 2
    assert second_version.data["is_active"] is True
    assert InsuranceTariffVersion.objects.get(pk=first_version.data["id"]).is_active is False

    persisted = TreatmentItem.objects.get(pk=response.data["id"])
    assert str(persisted.insurance_alternative_tariff_item_id) == first_item_id
    assert persisted.insurance_alternative_tariff_snapshot["price_rial"] == 1000
    assert InsuranceTariffItem.objects.get(pk=first_item_id).price_rial == 1000

    updated = client.patch(
        f"/api/v1/treatments/items/{response.data['id']}/",
        {"discount_amount": "100.00", "discount_reason": "Approved patient discount"},
        format="json",
    )
    assert updated.status_code == 200, updated.data
    assert updated.data["treatment_price_snapshot"] == "1500.00"
    assert updated.data["insurance_alternative_tariff_item_id"] == first_item_id
    assert updated.data["insurance_share"] == "800.00"
    assert updated.data["patient_share"] == "600.00"


@pytest.mark.django_db
def test_mode_d_insurance_only_zeroes_patient_share_and_tracks_waiver_separately() -> None:
    actor, client = _admin()
    patient = _patient(actor)
    doctor = _doctor(actor)
    session = _create_session(client, patient, session_date=date(2026, 12, 1))
    insurer = Insurer.objects.create(
        code="INS12-MODE-D",
        name="INS-12 Insurance-only insurer",
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=insurer,
        referral_number="INS12-REF",
        cap_amount_rial=700,
        franchise_percent=Decimal("20.00"),
        created_by=actor,
    )
    category = TariffCategory.objects.create(
        code="INS12-CAT",
        name="INS-12 category",
        created_by=actor,
        updated_by=actor,
    )
    tariff = Tariff.objects.create(
        code="INS12-TAR",
        name="Insurance-only service",
        category=category,
        created_by=actor,
        updated_by=actor,
    )
    TariffVersion.objects.create(
        tariff=tariff,
        version_number=1,
        price_rial=1000,
        valid_from=date(2026, 1, 1),
        created_by=actor,
    )
    url = f"/api/v1/treatments/sessions/{session['id']}/items/"
    payload = {
        "tariff_reference_id": str(tariff.pk),
        "insurance_referral_id": str(referral.pk),
        "insurance_only": True,
        "doctor_id": str(doctor.pk),
    }

    discount_rejected = client.post(
        url,
        {
            **payload,
            "discount_amount": "50.00",
            "discount_reason": "Not allowed in Mode D",
            "confirm_referral_cap_overflow": True,
        },
        format="json",
    )
    assert discount_rejected.status_code == 400

    unconfirmed = client.post(url, payload, format="json")
    assert unconfirmed.status_code == 400
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0

    created = client.post(
        url,
        {**payload, "confirm_referral_cap_overflow": True},
        format="json",
    )
    assert created.status_code == 201, created.data
    assert created.data["insurance_only"] is True
    assert created.data["insurance_share"] == "700.00"
    assert created.data["patient_share"] == "0.00"
    assert created.data["insurance_only_waiver_amount"] == "300.00"
    assert created.data["insurance_letter_snapshot"]["insurance_only_waiver_amount_rial"] == 300

    client_override = client.post(
        url,
        {
            **payload,
            "insurance_share": "950.00",
            "patient_share": "0.00",
            "confirm_referral_cap_overflow": True,
        },
        format="json",
    )
    assert client_override.status_code == 400

    item_url = f"/api/v1/treatments/items/{created.data['id']}/"
    discount_update_rejected = client.patch(
        item_url,
        {"discount_amount": "100.00", "discount_reason": "Not allowed in Mode D"},
        format="json",
    )
    assert discount_update_rejected.status_code == 400

    # A subsequent referral terms edit affects future services only.
    referral.franchise_percent = Decimal("90.00")
    referral.save(update_fields=["franchise_percent", "updated_at"])
    note_update = client.patch(item_url, {"note": "Still insurance-only"}, format="json")
    assert note_update.status_code == 200, note_update.data
    assert note_update.data["patient_share"] == "0.00"
    assert note_update.data["insurance_only_waiver_amount"] == "300.00"
    assert note_update.data["insurance_share"] == "700.00"
    assert note_update.data["insurance_letter_snapshot"] == created.data["insurance_letter_snapshot"]

    unconfirmed_mode_change = client.patch(item_url, {"insurance_only": False}, format="json")
    assert unconfirmed_mode_change.status_code == 409

    mode_b = client.patch(
        item_url,
        {
            "insurance_only": False,
            "discount_amount": "300.00",
            "discount_reason": "Attempt to convert the Mode D waiver",
            "confirm_referral_cap_overflow": True,
        },
        format="json",
    )
    assert mode_b.status_code == 409, mode_b.data

    persisted = TreatmentItem.objects.get(pk=created.data["id"])
    assert persisted.insurance_only is True
    assert persisted.insurance_share == Decimal("700.00")
    assert persisted.patient_share == Decimal("0.00")
    assert persisted.insurance_only_waiver_amount == Decimal("300.00")
    assert persisted.discount_amount == Decimal("0.00")

    history = client.get(
        f"/api/v1/treatments/sessions/{session['id']}/history/",
        format="json",
    )
    assert history.status_code == 200
    item_history = next(
        group["history"]
        for group in history.data["item_history"]
        if group["treatment_item_id"] == created.data["id"]
    )
    assert item_history[-1]["after_data"]["insurance_only"] is True
    assert item_history[-1]["after_data"]["insurance_only_waiver_amount"] == "300.00"


@pytest.mark.django_db
def test_mode_d_requires_a_referral_and_cannot_be_requested_for_mode_a() -> None:
    actor, client = _admin()
    patient = _patient(actor)
    doctor = _doctor(actor)
    session = _create_session(client, patient)
    response = client.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "treatment_name_snapshot": "Invalid insurance-only treatment",
            "treatment_price_snapshot": "1000.00",
            "insurance_only": True,
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )
    assert response.status_code == 400
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0


@pytest.mark.django_db
def test_mode_d_requires_explicit_permission_to_create() -> None:
    actor, admin_client = _admin()
    patient = _patient(actor)
    doctor = _doctor(actor)
    insurer = Insurer.objects.create(
        code="INS12-PERM",
        name="INS-12 Permission insurer",
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=insurer,
        referral_number="INS12-PERM-REF",
        cap_amount_rial=1000,
        franchise_percent=Decimal("0.00"),
        created_by=actor,
    )
    session = _create_session(admin_client, patient)
    limited = _limited_client("patients.read", "treatments.create")
    response = limited.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "treatment_name_snapshot": "Permission-protected insurance-only service",
            "treatment_price_snapshot": "1000.00",
            "insurance_referral_id": str(referral.pk),
            "insurance_only": True,
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )
    assert response.status_code == 403
    assert TreatmentItem.objects.filter(session_id=session["id"]).count() == 0


def _mode_d_references(actor: Any, patient: Patient) -> tuple[InsuranceReferral, Tariff]:
    count = Insurer.objects.count() + 1
    insurer = Insurer.objects.create(
        code=f"INS13-{count}",
        name=f"INS-13 insurer {count}",
        created_by=actor,
        updated_by=actor,
    )
    referral = InsuranceReferral.objects.create(
        patient_id=patient.pk,
        insurer=insurer,
        referral_number=f"INS13-REF-{count}",
        cap_amount_rial=10_000,
        franchise_percent=Decimal("20.00"),
        created_by=actor,
    )
    category = TariffCategory.objects.create(
        code=f"INS13-CAT-{count}",
        name=f"INS-13 category {count}",
        created_by=actor,
        updated_by=actor,
    )
    tariff = Tariff.objects.create(
        code=f"INS13-TAR-{count}",
        name=f"INS-13 treatment {count}",
        category=category,
        created_by=actor,
        updated_by=actor,
    )
    TariffVersion.objects.create(
        tariff=tariff,
        version_number=1,
        price_rial=1000,
        valid_from=date(2026, 1, 1),
        created_by=actor,
    )
    return referral, tariff


def _post_mode_d_item(
    client: APIClient,
    session_id: str,
    doctor: Doctor,
    referral: InsuranceReferral,
    tariff: Tariff,
) -> dict[str, Any]:
    response = client.post(
        f"/api/v1/treatments/sessions/{session_id}/items/",
        {
            "tariff_reference_id": str(tariff.pk),
            "insurance_referral_id": str(referral.pk),
            "insurance_only": True,
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    return response.data


@pytest.mark.django_db
def test_mode_d_items_are_hidden_from_treatment_reads_without_read_permission() -> None:
    admin, admin_client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(admin_client, patient, session_date=date(2026, 12, 1))
    referral, tariff = _mode_d_references(admin, patient)
    protected_item = _post_mode_d_item(admin_client, session["id"], doctor, referral, tariff)
    regular_item = _create_item(admin_client, session["id"], doctor)

    reader = _limited_client(
        "patients.read",
        "treatments.read",
        "treatments.update",
    )
    session_list = reader.get(f"/api/v1/treatments/sessions/?patient_id={patient.pk}")
    session_detail = reader.get(f"/api/v1/treatments/sessions/{session['id']}/")
    item_list = reader.get(f"/api/v1/treatments/sessions/{session['id']}/items/")
    hidden_item_update = reader.patch(
        f"/api/v1/treatments/items/{protected_item['id']}/",
        {"note": "Attempt to access protected treatment"},
        format="json",
    )
    session_update = reader.patch(
        f"/api/v1/treatments/sessions/{session['id']}/",
        {"note": "Reception-safe session update"},
        format="json",
    )

    assert session_list.status_code == 200
    assert session_detail.status_code == 200
    assert item_list.status_code == 200
    assert session_update.status_code == 200
    assert [item["id"] for item in session_update.data["items"]] == [regular_item["id"]]
    assert [item["id"] for item in session_list.data["results"][0]["items"]] == [regular_item["id"]]
    assert [item["id"] for item in session_detail.data["items"]] == [regular_item["id"]]
    assert [item["id"] for item in item_list.data] == [regular_item["id"]]
    assert hidden_item_update.status_code == 404
    assert TreatmentItem.objects.filter(pk=protected_item["id"], insurance_only=True).exists()


@pytest.mark.django_db
def test_insurance_only_item_history_requires_explicit_read_permission() -> None:
    admin, admin_client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(admin_client, patient, session_date=date(2026, 12, 1))
    referral, tariff = _mode_d_references(admin, patient)
    protected_item = _post_mode_d_item(admin_client, session["id"], doctor, referral, tariff)
    regular_item = _create_item(admin_client, session["id"], doctor)
    # Simulate a legacy row whose current mode was changed before INS-15;
    # the immutable creation history still contains insurance-only financial data.
    TreatmentItem.objects.filter(pk=protected_item["id"]).update(
        insurance_only=False,
        insurance_share=Decimal("700.00"),
        insurance_only_waiver_amount=Decimal("0.00"),
        patient_share=Decimal("300.00"),
    )

    restricted_reader = _limited_client("patients.read", "treatments.history.read")
    restricted_history = restricted_reader.get(
        f"/api/v1/treatments/sessions/{session['id']}/history/"
    )
    authorized_reader = _limited_client(
        "patients.read",
        "treatments.read",
        "treatments.history.read",
        "treatments.insurance_only.read",
    )
    authorized_history = authorized_reader.get(
        f"/api/v1/treatments/sessions/{session['id']}/history/"
    )

    assert restricted_history.status_code == 200
    assert authorized_history.status_code == 200
    assert [group["treatment_item_id"] for group in restricted_history.data["item_history"]] == [
        regular_item["id"]
    ]
    assert {group["treatment_item_id"] for group in authorized_history.data["item_history"]} == {
        regular_item["id"],
        protected_item["id"],
    }


@pytest.mark.django_db
def test_creating_insurance_only_treatment_also_requires_read_permission() -> None:
    admin, admin_client = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(admin_client, patient, session_date=date(2026, 12, 1))
    referral, tariff = _mode_d_references(admin, patient)
    creator_without_read = _limited_client(
        "patients.read",
        "treatments.create",
        "treatments.insurance_only.create",
    )

    response = creator_without_read.post(
        f"/api/v1/treatments/sessions/{session['id']}/items/",
        {
            "tariff_reference_id": str(tariff.pk),
            "insurance_referral_id": str(referral.pk),
            "insurance_only": True,
            "doctor_id": str(doctor.pk),
        },
        format="json",
    )

    assert response.status_code == 403
    assert not TreatmentItem.objects.filter(session_id=session["id"], insurance_only=True).exists()


@pytest.mark.django_db
def test_reception_global_treatment_items_are_bounded_and_flags_redacted():
    admin, writer = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(writer, patient)
    items = [_create_item(writer, session["id"], doctor) for _ in range(12)]
    reader = _limited_client("patients.read", "treatments.read", "treatments.update",
                             "treatments.insurance_only.read", "treatments.history.read")
    actor = User.objects.order_by("-pk").first()
    role, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    actor.identity_profile.roles.add(role)
    path = "/api/v1/treatments/sessions/"
    global_rows = reader.get(path, {"page_size": 100})
    assert global_rows.status_code == 200, global_rows.data
    visible = [item for row in global_rows.data["results"] for item in row["items"]]
    assert {row["id"] for row in visible} == {item["id"] for item in items[-10:]}
    assert all("insurance_only" not in row and "insurance_only_waiver_amount" not in row for row in visible)
    scoped = reader.get(path, {"patient_id": str(patient.pk)})
    assert len(scoped.data["results"][0]["items"]) == 12
    assert reader.patch(path + session["id"] + "/", {"note": "Denied"}, format="json").status_code == 403
    assert reader.get(path + session["id"] + "/history/").status_code == 403


@pytest.mark.django_db
def test_referral_franchise_change_applies_only_to_new_service():
    actor, client = _admin()
    patient = _patient(actor)
    doctor = _doctor(actor)
    session = _create_session(client, patient, session_date=date(2026, 12, 1))
    referral, tariff = _mode_d_references(actor, patient)
    old = _post_mode_d_item(client, session["id"], doctor, referral, tariff)
    assert old["insurance_share"] == "800.00"
    referral.franchise_percent = Decimal("50.00")
    referral.save(update_fields=["franchise_percent", "updated_at"])
    new = _post_mode_d_item(client, session["id"], doctor, referral, tariff)
    assert new["insurance_share"] == "500.00"
    unchanged = client.patch(f"/api/v1/treatments/items/{old['id']}/",
                             {"note": "Historical note"}, format="json")
    assert unchanged.status_code == 200, unchanged.data
    assert unchanged.data["insurance_share"] == "800.00"
    assert unchanged.data["insurance_letter_snapshot"] == old["insurance_letter_snapshot"]


@pytest.mark.django_db
def test_reception_hidden_treatment_is_independent_of_insurance_and_filtered_before_limit():
    admin, writer = _admin()
    patient = _patient(admin)
    doctor = _doctor(admin)
    session = _create_session(writer, patient)
    ordinary = [_create_item(writer, session["id"], doctor) for _ in range(12)]
    hidden = _create_item(
        writer, session["id"], doctor, extra={"hidden_from_reception": True},
    )
    assert hidden["hidden_from_reception"] is True
    assert hidden["insurance_only"] is False
    assert hidden["patient_share"] == hidden["treatment_price_snapshot"]

    reader = _limited_client("patients.read", "treatments.read", "treatments.create",
                             "treatments.hidden.manage", "treatments.update")
    actor = User.objects.order_by("-pk").first()
    role, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    actor.identity_profile.roles.add(role)
    base = "/api/v1/treatments/sessions/"
    global_response = reader.get(base, {"page_size": 50})
    assert global_response.status_code == 200
    rows = [item for row in global_response.data["results"] for item in row["items"]]
    assert {row["id"] for row in rows} == {item["id"] for item in ordinary[-10:]}
    for response in (
        reader.get(base, {"patient_id": str(patient.pk)}),
        reader.get(base + session["id"] + "/"),
        reader.get(base + session["id"] + "/items/"),
    ):
        assert response.status_code == 200, response.data
    scoped = reader.get(base, {"patient_id": str(patient.pk)}).data["results"][0]["items"]
    detail = reader.get(base + session["id"] + "/").data["items"]
    items = reader.get(base + session["id"] + "/items/").data
    for visible in (scoped, detail, items):
        assert len(visible) == 12
        assert hidden["id"] not in {row["id"] for row in visible}
        assert all("hidden_from_reception" not in row for row in visible)
    denied = reader.post(base + session["id"] + "/items/", {
        "doctor_id": str(doctor.pk),
        "treatment_name_snapshot": "Forbidden visibility",
        "treatment_price_snapshot": "1000.00",
        "hidden_from_reception": True,
    }, format="json")
    assert denied.status_code == 403
    assert reader.patch(f"/api/v1/treatments/items/{hidden['id']}/",
                        {"hidden_from_reception": False}, format="json").status_code == 403
    changed = writer.patch(f"/api/v1/treatments/items/{hidden['id']}/",
                           {"hidden_from_reception": False}, format="json")
    assert changed.status_code == 200, changed.data
    assert changed.data["patient_share"] == hidden["patient_share"]
    assert changed.data["insurance_share"] == hidden["insurance_share"]
    assert len(reader.get(base + session["id"] + "/items/").data) == 13


@pytest.mark.django_db
def test_laboratory_order_workflow_and_overdue_filter() -> None:
    admin, client = _admin()
    patient = _patient(admin)
    today = timezone.localdate()
    base = "/api/v1/treatments/laboratory-orders/"
    body = {
        "patient_id": str(patient.pk),
        "laboratory_name": "Test laboratory",
        "work_description": "Crown",
        "sent_on": (today - timedelta(days=5)).isoformat(),
        "expected_on": (today - timedelta(days=1)).isoformat(),
    }
    invalid = {**body, "expected_on": (today - timedelta(days=6)).isoformat()}
    assert client.post(base, invalid, format="json").status_code == 400
    created = client.post(base, body, format="json")
    assert created.status_code == 201, created.data
    order = created.data
    assert order["is_overdue"] is True and order["overdue_days"] == 1
    assert client.get(base, {"overdue": "true"}).data["count"] == 1
    other = _patient(admin)
    assert client.get(base, {"patient_id": str(other.pk)}).data["count"] == 0
    detail = base + order["id"] + "/"
    received = client.patch(detail, {
        "updated_at": order["updated_at"], "status": "received",
        "received_on": today.isoformat(),
    }, format="json")
    assert received.status_code == 200, received.data
    assert received.data["is_overdue"] is False
    assert client.get(base, {"overdue": "true"}).data["count"] == 0
    assert client.patch(detail, {
        "updated_at": order["updated_at"], "note": "Stale edit",
    }, format="json").status_code == 409
    assert client.patch(detail, {
        "updated_at": received.data["updated_at"], "status": "cancelled", "reason": "Not allowed",
    }, format="json").status_code == 409
    assert client.delete(detail).status_code == 405


@pytest.mark.django_db
def test_laboratory_permissions_and_cancellation_audit() -> None:
    admin, writer = _admin()
    patient = _patient(admin)
    base = "/api/v1/treatments/laboratory-orders/"
    today = timezone.localdate()
    body = {
        "patient_id": str(patient.pk),
        "laboratory_name": "Test lab",
        "work_description": "Denture",
        "sent_on": today.isoformat(),
        "expected_on": (today + timedelta(days=3)).isoformat(),
    }
    reader = _limited_client("patients.read", "treatments.lab.read")
    assert reader.post(base, body, format="json").status_code == 403
    no_lab = _limited_client("patients.read")
    assert no_lab.get(base).status_code == 403
    order = writer.post(base, body, format="json")
    assert order.status_code == 201, order.data
    detail = base + order.data["id"] + "/"
    update = {"updated_at": order.data["updated_at"], "status": "cancelled", "reason": "Order withdrawn"}
    assert reader.patch(detail, update, format="json").status_code == 403
    assert writer.patch(detail, {k: v for k, v in update.items() if k != "reason"},
                        format="json").status_code == 400
    cancelled = writer.patch(detail, update, format="json")
    assert cancelled.status_code == 200, cancelled.data
    assert cancelled.data["status"] == "cancelled"
    assert AuditEvent.objects.filter(
        action="laboratory.order.updated", object_id=order.data["id"],
        description="Order withdrawn",
    ).exists()


@pytest.mark.django_db
def test_reception_cannot_read_hidden_only_session_or_its_binary_document():
    from dr_saadat.apps.documents.models import PatientDocument

    owner, writer = _admin()
    patient = _patient(owner)
    doctor = _doctor(owner)
    hidden_session = _create_session(writer, patient)
    _create_item(writer, hidden_session["id"], doctor, extra={"hidden_from_reception": True})
    empty_session = _create_session(writer, patient)
    document = PatientDocument.objects.create(
        patient=patient, source_type="treatment_session", source_id=hidden_session["id"],
        category="treatment_record", original_filename="restricted.pdf",
        storage_key="restricted-test-document", content_type="application/pdf",
        size_bytes=1, sha256="0" * 64, scan_status="clean", uploaded_by=owner,
    )
    reader = _limited_client("patients.read", "treatments.read", "documents.read", "documents.download")
    actor = User.objects.order_by("-pk").first()
    role, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    actor.identity_profile.roles.add(role)

    base = "/api/v1/treatments/sessions/"
    result = reader.get(base, {"patient_id": str(patient.pk)})
    assert result.status_code == 200
    assert {row["id"] for row in result.data["results"]} == {empty_session["id"]}
    assert reader.get(base + hidden_session["id"] + "/").status_code == 404
    assert reader.get(base + hidden_session["id"] + "/items/").status_code == 404
    assert reader.get(base + empty_session["id"] + "/").status_code == 200
    documents = f"/api/v1/patients/{patient.pk}/documents/"
    listed = reader.get(documents)
    assert listed.status_code == 200
    assert listed.data["count"] == 0
    assert reader.get(f"{documents}{document.pk}/download/").status_code == 404
    assert writer.get(documents).data["count"] == 1
