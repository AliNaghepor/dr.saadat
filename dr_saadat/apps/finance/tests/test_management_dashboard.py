"""Management dashboard endpoint: authorization and aggregation from PostgreSQL."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession
from dr_saadat.apps.workforce.models import Doctor

from .test_clinic_reports import _patient, _report_user

pytestmark = pytest.mark.django_db


def _query() -> dict[str, str]:
    today = timezone.localdate()
    return {"date_from": (today - timedelta(days=6)).isoformat(), "date_to": today.isoformat()}


def test_manager_endpoint_returns_empty_real_aggregates() -> None:
    admin = get_user_model().objects.create_superuser("dash-manager", password="Test-only-123!")
    client = APIClient()
    client.force_authenticate(admin)
    result = client.get(reverse("management-dashboard"), _query())
    assert result.status_code == 200, (
        result.data[:200] if isinstance(result.data, str) else result.data
    )
    payload = result.json()
    assert result["Cache-Control"] == "private, no-store"
    assert payload["treatments"] == {"rows": [], "count": 0}
    assert payload["patient"] == 0
    assert payload["insurance"] == 0
    assert len(payload["cards"]) == 12
    assert payload["snapshots"]["low_stock"] == 0
    assert (
        client.get(
            reverse("management-dashboard"), {"date_from": "2020-01-01", "date_to": "2026-01-01"}
        ).status_code
        == 400
    )


def test_reporting_scope_excludes_hidden_and_planned_and_deduplicates_patients() -> None:
    actor = _report_user("finance.reports", "patients.read", "treatments.read", "doctors.read")
    patient = _patient(actor)
    doctor = Doctor.objects.create(
        first_name="Test", last_name="Doctor", created_by=actor, updated_by=actor
    )
    today = timezone.localdate()
    session = TreatmentSession.objects.create(
        session_number="DASH0001",
        patient_id=patient.pk,
        session_date=today,
        created_by=actor,
        updated_by=actor,
    )
    old = TreatmentSession.objects.create(
        session_number="DASH0002",
        patient_id=patient.pk,
        session_date=today - timedelta(days=20),
        created_by=actor,
        updated_by=actor,
    )
    for name, state, hidden, owner, session_row in (
        ("Repair", "completed", False, doctor.pk, session),
        ("Repair", "completed", False, doctor.pk, session),
        ("Root", "completed", False, uuid4(), session),
        ("Old", "completed", False, doctor.pk, old),
        ("Planned", "planned", False, doctor.pk, session),
        ("Private", "completed", True, doctor.pk, session),
    ):
        TreatmentItem.objects.create(
            session=session_row,
            treatment_name_snapshot=name,
            treatment_price_snapshot=1000,
            patient_share=1000,
            status=state,
            hidden_from_reception=hidden,
            doctor_id=owner,
            created_by=actor,
            updated_by=actor,
        )
    client = APIClient()
    client.force_authenticate(actor)
    result = client.get(reverse("management-dashboard"), _query())
    assert result.status_code == 200, result.data
    payload = result.json()
    assert payload["treatments"] == {
        "count": 3,
        "rows": [{"name": "Repair", "count": 2}, {"name": "Root", "count": 1}],
    }
    assert payload["doctors"][0] == {"name": "Test Doctor", "count": 2, "patients": 1}
    assert payload["cards"]["patients"]["treated"] == 1
    assert payload["insurance"] is None
    assert "staff" not in payload["cards"]
    assert "inventory" not in payload["cards"]
    assert str(patient.pk) not in result.content.decode()


def test_no_report_grant_cannot_read_dashboard() -> None:
    actor = _report_user("patients.read")
    client = APIClient()
    client.force_authenticate(actor)
    result = client.get(reverse("management-dashboard"), _query())
    assert result.status_code == 403


def test_revenue_series_matches_paid_rial_without_double_counting() -> None:
    from dr_saadat.apps.finance.application.cashbox import record_patient_payment
    from dr_saadat.apps.finance.application.ledger import post_patient_entry
    from dr_saadat.apps.finance.models import PatientLedgerEntry

    actor = _report_user("finance.reports", "finance.patient_payment.record", "patients.read")
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=2000,
        actor=actor,
        source_key="dash:obligation",
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=125,
        actor=actor,
        source_key="dash:legacy-receipt",
    )
    record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=875,
        card_amount_rial=0,
        actor=actor,
        source_key="dash:new-tender",
    )
    client = APIClient()
    client.force_authenticate(actor)
    result = client.get(reverse("management-dashboard"), _query())
    assert result.status_code == 200, result.data
    payload = result.json()
    assert payload["patient"] == 1000
    assert payload["series"] == {
        "patient": {timezone.localdate().isoformat(): 1000},
        "insurance": {},
    }
