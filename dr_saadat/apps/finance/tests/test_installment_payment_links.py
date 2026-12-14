"""Read-side receipt and exact installment cross-references."""

from datetime import timedelta
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.finance.models import (
    PatientInstallmentPlan,
    PatientLedgerEntry,
)
from dr_saadat.apps.finance.tests.test_installments import DUE_DATES, _actor, _entry, _patient
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role


@pytest.mark.django_db
def test_receipt_links_are_exact_paginated_and_permission_scoped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor = _actor()
    patient = _patient(actor)
    other_patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9_000, "links:obligation"
    )
    client = APIClient()
    client.force_authenticate(actor)
    patient_path = f"/api/v1/patients/{patient.pk}/"
    result = client.post(
        patient_path + "installments/create/",
        {
            "obligation_entry_id": str(obligation.pk),
            "due_dates": [day.isoformat() for day in DUE_DATES],
        },
        format="json",
    )
    assert result.status_code == 201, result.data
    plan = PatientInstallmentPlan.objects.get(pk=result.data["plan_id"])
    revision = plan.revisions.get(revision_number=1)
    first = revision.installments.get(sequence=1)
    result = client.post(
        patient_path + f"installments/{plan.pk}/pay/",
        {
            "revision_id": str(revision.pk),
            "cash_amount_rial": 9_000,
            "card_amount_rial": 0,
            "source_key": "links:paid",
        },
        format="json",
    )
    assert result.status_code == 201, result.data

    receipt_id = result.data["ledger_entry_id"]
    path = patient_path + "installment-payment-links/"
    response = client.get(path, {"receipt_id": receipt_id, "page_size": 2})
    assert response.status_code == 200
    assert response.data["count"] == 3
    assert response.data["next"]
    assert len(response.data["results"]) == 2

    response = client.get(path, {"installment_id": str(first.pk), "receipt_id": receipt_id})
    assert response.status_code == 200
    (row,) = response.data["results"]
    assert row["installment_id"] == str(first.pk)
    assert row["plan_id"] == str(plan.pk)
    assert row["revision_id"] == str(revision.pk)
    assert row["sequence"] == 1
    assert row["amount_rial"] == 3000
    assert row["receipt_amount_rial"] == 9000
    assert row["cash_amount_rial"] == 9000
    assert row["tracking_serial"] == result.data["tracking_serial"]
    response = client.get(
        f"/api/v1/patients/{other_patient.pk}/installment-payment-links/",
        {"installment_id": str(first.pk)},
    )
    assert response.status_code == 200 and response.data["count"] == 0
    assert client.get(path, {"installment_id": "bad-id"}).status_code == 400
    assert client.get(path).status_code == 400

    schedule = client.get(patient_path + "installments/", {"plan_id": str(plan.pk)})
    assert schedule.status_code == 200 and schedule.data["count"] == 1
    assert schedule.data["results"][0]["installments"][0]["has_linked_receipts"] is True
    assert client.get(patient_path + "installments/", {"plan_id": str(uuid4())}).data["count"] == 0
    receipts = client.get("/api/v1/finance/patient-payments/", {"patient_id": str(patient.pk)})
    assert receipts.status_code == 200
    assert receipts.data["results"][0]["has_installment_allocations"] is True

    limited = get_user_model().objects.create_user(username="links-limited")
    profile = IdentityProfile.objects.create(user=limited)
    role = Role.objects.create(code="links-limited", name="Installment reader")
    profile.roles.add(role)
    role.permissions.set(
        PermissionCode.objects.filter(code__in=["patients.read", "finance.view_installment_plan"])
    )
    client.force_authenticate(limited)
    assert client.get(path, {"receipt_id": receipt_id}).status_code == 403
    role.permissions.add(PermissionCode.objects.get(code="finance.patient_payment.view"))
    client.force_authenticate(get_user_model().objects.get(pk=limited.pk))
    future = timezone.localdate() + timedelta(days=2)
    monkeypatch.setattr(timezone, "localdate", lambda: future)
    response = client.get(path, {"receipt_id": receipt_id})
    assert response.status_code == 200 and response.data["count"] == 0
    schedule = client.get(patient_path + "installments/", {"plan_id": str(plan.pk)})
    assert schedule.data["results"][0]["installments"][0]["has_linked_receipts"] is False


@pytest.mark.django_db
def test_filtered_schedule_can_show_original_revision_without_marking_it_current() -> None:
    from dr_saadat.apps.finance.application.installments import (
        create_installment_plan,
        revise_installment_plan,
    )

    actor = _actor()
    patient = _patient(actor)
    obligation = _entry(
        actor, patient, PatientLedgerEntry.EntryType.OBLIGATION, 9_000, "links:revision"
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        actor=actor,
    )
    original = plan.revisions.get(revision_number=1)
    newest = revise_installment_plan(
        plan_id=plan.pk,
        installment_count=3,
        due_dates=DUE_DATES,
        reason="Test historical schedule",
        actor=actor,
    )
    client = APIClient()
    client.force_authenticate(actor)
    path = f"/api/v1/patients/{patient.pk}/installments/"
    assert client.get(path, {"revision_id": str(original.pk)}).status_code == 400
    historical = client.get(path, {"plan_id": str(plan.pk), "revision_id": str(original.pk)})
    assert historical.status_code == 200 and historical.data["count"] == 1
    assert historical.data["results"][0]["id"] == str(original.pk)
    assert historical.data["results"][0]["is_current"] is False
    current = client.get(path, {"plan_id": str(plan.pk)})
    assert current.data["results"][0]["id"] == str(newest.pk)
    assert current.data["results"][0]["is_current"] is True
