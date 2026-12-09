"""HTTP-level regression coverage for idempotent clinic commands."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.db import close_old_connections
from rest_framework.test import APIClient

from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.appointments.tests.test_api import _doctor, _patient, _payload
from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.core.models import IdempotencyRecord
from dr_saadat.apps.finance.models import PatientLedgerEntry, PatientPaymentTender
from dr_saadat.apps.finance.tests.test_cashbox_api import (
    _client_with_permissions,
    _create_terminal,
)
from dr_saadat.apps.finance.tests.test_cashbox_api import (
    _patient as finance_patient,
)

User = get_user_model()


@pytest.mark.django_db
def test_appointment_create_replays_same_key_and_payload_without_second_audit() -> None:
    actor = User.objects.create_superuser(
        username="idempotency-appointment-admin",
        password="Strong-test-password-123",
    )
    doctor = _doctor(actor)
    patient = _patient(actor)
    payload = _payload(doctor, patient)
    client = APIClient()
    client.force_authenticate(user=actor)

    first = client.post(
        "/api/v1/appointments/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="appointment-create-001",
    )
    replay = client.post(
        "/api/v1/appointments/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="appointment-create-001",
    )

    assert first.status_code == 201, first.data
    assert replay.status_code == 201, replay.data
    assert replay.data == first.data
    assert replay["Idempotency-Replayed"] == "true"
    assert first["Idempotency-Replayed"] == "false"
    assert Appointment.objects.count() == 1
    assert AuditEvent.objects.filter(action="appointments.created").count() == 1
    assert IdempotencyRecord.objects.filter(command__startswith="appointments.create:").count() == 1


@pytest.mark.django_db
def test_appointment_idempotency_key_rejects_a_different_payload() -> None:
    actor = User.objects.create_superuser(
        username="idempotency-conflict-admin",
        password="Strong-test-password-123",
    )
    doctor = _doctor(actor)
    patient = _patient(actor)
    client = APIClient()
    client.force_authenticate(user=actor)

    first_payload = _payload(doctor, patient)
    changed_payload = _payload(doctor, patient, start_time="10:00:00")
    first = client.post(
        "/api/v1/appointments/",
        first_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="appointment-create-conflict",
    )
    conflict = client.post(
        "/api/v1/appointments/",
        changed_payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="appointment-create-conflict",
    )

    assert first.status_code == 201, first.data
    assert conflict.status_code == 409, conflict.data
    assert Appointment.objects.count() == 1
    assert AuditEvent.objects.filter(action="appointments.created").count() == 1


@pytest.mark.django_db
def test_failed_appointment_command_rolls_back_idempotency_reservation() -> None:
    actor = User.objects.create_superuser(
        username="idempotency-rollback-admin",
        password="Strong-test-password-123",
    )
    doctor = _doctor(actor)
    patient = _patient(actor)
    client = APIClient()
    client.force_authenticate(user=actor)
    key = "appointment-create-after-validation-error"

    invalid = client.post(
        "/api/v1/appointments/",
        {"doctor_id": str(doctor.pk), "appointment_date": "not-a-date"},
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )
    corrected = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient),
        format="json",
        HTTP_IDEMPOTENCY_KEY=key,
    )

    assert invalid.status_code == 400
    assert corrected.status_code == 201, corrected.data
    assert Appointment.objects.count() == 1
    assert IdempotencyRecord.objects.filter(key=key).count() == 1


@pytest.mark.django_db
def test_patient_payment_replays_original_financial_response() -> None:
    client, actor = _client_with_permissions(
        "finance.payment_channel.manage",
        "finance.patient_payment.record",
        "finance.patient_payment.view",
    )
    patient = finance_patient(actor)
    terminal_id = _create_terminal(client)
    payload: dict[str, Any] = {
        "patient_id": str(patient.pk),
        "cash_amount_rial": 1_000,
        "card_amount_rial": 4_000,
        "payment_channel_id": terminal_id,
        "tracking_number": "IDEMPOTENCY-TRACE-01",
        "source_key": "idempotency:patient-payment:01",
    }

    first = client.post(
        "/api/v1/finance/patient-payments/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="patient-payment-001",
    )
    replay = client.post(
        "/api/v1/finance/patient-payments/",
        payload,
        format="json",
        HTTP_IDEMPOTENCY_KEY="patient-payment-001",
    )

    assert first.status_code == 201, first.data
    assert replay.status_code == 201, replay.data
    assert replay.data == first.data
    assert replay["Idempotency-Replayed"] == "true"
    assert PatientLedgerEntry.objects.count() == 1
    assert PatientPaymentTender.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_concurrent_same_key_appointment_requests_create_exactly_once() -> None:
    actor = User.objects.create_superuser(
        username="idempotency-concurrent-admin",
        password="Strong-test-password-123",
    )
    doctor = _doctor(actor)
    patient = _patient(actor)
    payload = _payload(doctor, patient)
    barrier = Barrier(2)

    def submit() -> tuple[int, dict[str, Any], str]:
        close_old_connections()
        try:
            client = APIClient()
            client.force_authenticate(user=User.objects.get(pk=actor.pk))
            barrier.wait(timeout=10)
            response = client.post(
                "/api/v1/appointments/",
                payload,
                format="json",
                HTTP_IDEMPOTENCY_KEY="appointment-concurrent-001",
            )
            return (
                response.status_code,
                dict(response.data),
                response.headers.get("Idempotency-Replayed", ""),
            )
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: submit(), range(2)))

    assert [item[0] for item in results] == [201, 201]
    assert results[0][1] == results[1][1]
    assert sorted(item[2] for item in results) == ["false", "true"]
    assert Appointment.objects.count() == 1
    assert AuditEvent.objects.filter(action="appointments.created").count() == 1


@pytest.mark.django_db
def test_same_key_is_isolated_between_authenticated_users() -> None:
    first_actor = User.objects.create_superuser(
        username="idempotency-user-one",
        password="Strong-test-password-123",
    )
    second_actor = User.objects.create_superuser(
        username="idempotency-user-two",
        password="Strong-test-password-123",
    )
    doctor = _doctor(first_actor)
    patient = _patient(first_actor)
    first_client = APIClient()
    first_client.force_authenticate(user=first_actor)
    second_client = APIClient()
    second_client.force_authenticate(user=second_actor)

    first = first_client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient),
        format="json",
        HTTP_IDEMPOTENCY_KEY="shared-user-key",
    )
    second = second_client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, start_time="10:00:00"),
        format="json",
        HTTP_IDEMPOTENCY_KEY="shared-user-key",
    )

    assert first.status_code == 201, first.data
    assert second.status_code == 201, second.data
    assert first.data["id"] != second.data["id"]
    assert Appointment.objects.count() == 2


@pytest.mark.django_db
def test_same_key_is_isolated_between_command_types() -> None:
    actor = User.objects.create_superuser(
        username="idempotency-command-scope-admin",
        password="Strong-test-password-123",
    )
    doctor = _doctor(actor)
    patient = _patient(actor)
    client = APIClient()
    client.force_authenticate(user=actor)

    created = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient),
        format="json",
        HTTP_IDEMPOTENCY_KEY="shared-command-key",
    )
    cancelled = client.post(
        f"/api/v1/appointments/{created.data['id']}/cancel/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="shared-command-key",
    )

    assert created.status_code == 201, created.data
    assert cancelled.status_code == 200, cancelled.data
    assert cancelled.data["status"] == Appointment.Status.CANCELLED
    assert Appointment.objects.count() == 1


@pytest.mark.django_db
def test_same_key_is_isolated_between_appointment_route_arguments() -> None:
    actor = User.objects.create_superuser(
        username="idempotency-route-scope-admin",
        password="Strong-test-password-123",
    )
    doctor = _doctor(actor)
    patient = _patient(actor)
    client = APIClient()
    client.force_authenticate(user=actor)

    first = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient),
        format="json",
        HTTP_IDEMPOTENCY_KEY="route-create-one",
    )
    second = client.post(
        "/api/v1/appointments/",
        _payload(doctor, patient, start_time="10:00:00"),
        format="json",
        HTTP_IDEMPOTENCY_KEY="route-create-two",
    )
    first_cancel = client.post(
        f"/api/v1/appointments/{first.data['id']}/cancel/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="shared-cancel-route-key",
    )
    second_cancel = client.post(
        f"/api/v1/appointments/{second.data['id']}/cancel/",
        {},
        format="json",
        HTTP_IDEMPOTENCY_KEY="shared-cancel-route-key",
    )

    assert first.status_code == 201, first.data
    assert second.status_code == 201, second.data
    assert first_cancel.status_code == 200, first_cancel.data
    assert second_cancel.status_code == 200, second_cancel.data
    assert first_cancel.data["id"] != second_cancel.data["id"]
    assert Appointment.objects.filter(status=Appointment.Status.CANCELLED).count() == 2
