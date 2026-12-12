"""FIN-15 HTTP API contract, authorization and audit tests."""

from typing import Any

import pytest
from django.contrib.auth import get_user_model
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.finance.models import (
    CashboxMovement,
    ClinicExpense,
    PatientAccount,
    PatientLedgerEntry,
    PatientPaymentTender,
    PaymentChannel,
)
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient

User = get_user_model()


def _client_with_permissions(*codes: str) -> tuple[APIClient, Any]:
    user = User.objects.create_user(
        username=f"finance-api-user-{User.objects.count()}",
        password="Strong-test-password-123",
    )
    profile = IdentityProfile.objects.create(user=user)
    if "finance.expense.reverse" in codes:
        role = Role.objects.get(code="manager")
    else:
        role = Role.objects.create(
            code=f"finance_api_role_{User.objects.count()}",
            name="Finance API test role",
        )
    role.permissions.add(*PermissionCode.objects.filter(code__in=codes))
    profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    return client, user


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"FIN15-API-{count}",
        first_name="Finance",
        last_name=f"API Patient {count}",
        created_by=actor,
        updated_by=actor,
    )


def _create_terminal(client: APIClient, *, name: str = "API POS") -> str:
    response = client.post(
        "/api/v1/finance/payment-channels/",
        {
            "name": name,
            "channel_type": "card_terminal",
            "terminal_identifier": f"API-POS-{PaymentChannel.objects.count() + 1}",
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    return str(response.data["id"])


@pytest.mark.django_db
def test_payment_channel_api_is_permissioned_audited_and_deactivation_is_non_destructive() -> None:
    denied, _ = _client_with_permissions()
    assert denied.get("/api/v1/finance/payment-channels/").status_code == 403
    assert (
        denied.post(
            "/api/v1/finance/payment-channels/",
            {"name": "Denied POS", "channel_type": "card_terminal"},
            format="json",
        ).status_code
        == 403
    )

    client, _ = _client_with_permissions(
        "finance.payment_channel.manage",
        "finance.payment_channel.view",
    )
    created = client.post(
        "/api/v1/finance/payment-channels/",
        {
            "name": "Main POS",
            "channel_type": "card_terminal",
            "terminal_identifier": "POS-API-001",
        },
        format="json",
        HTTP_X_REQUEST_ID="550e8400-e29b-41d4-a716-446655440000",
    )
    assert created.status_code == 201, created.data
    channel_id = created.data["id"]

    invalid_bank = client.post(
        "/api/v1/finance/payment-channels/",
        {"name": "Missing bank", "channel_type": "bank_account"},
        format="json",
    )
    assert invalid_bank.status_code == 400

    listed = client.get("/api/v1/finance/payment-channels/")
    assert listed.status_code == 200
    assert listed.data["count"] == 1

    deactivated = client.post(
        f"/api/v1/finance/payment-channels/{channel_id}/deactivate/",
        {},
        format="json",
    )
    assert deactivated.status_code == 200
    assert deactivated.data["is_active"] is False
    assert client.get("/api/v1/finance/payment-channels/").data["count"] == 0
    assert (
        client.get("/api/v1/finance/payment-channels/", {"active_only": "false"}).data["count"] == 1
    )
    created_event = AuditEvent.objects.get(
        module="finance",
        action="payment_channel.created",
        object_id=channel_id,
    )
    assert created_event.request_id == "550e8400-e29b-41d4-a716-446655440000"
    created_after_data = created_event.after_data
    assert created_after_data is not None
    assert set(created_after_data) == {"channel_type", "is_active"}
    assert AuditEvent.objects.filter(
        module="finance",
        action="payment_channel.deactivated",
        object_id=channel_id,
    ).exists()


@pytest.mark.django_db
def test_patient_payment_api_records_tender_and_cashbox_movement(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, actor = _client_with_permissions(
        "finance.payment_channel.manage",
        "finance.patient_payment.record",
        "finance.patient_payment.view",
    )
    patient = _patient(actor)
    terminal_id = _create_terminal(client)

    response = client.post(
        "/api/v1/finance/patient-payments/",
        {
            "patient_id": str(patient.pk),
            "cash_amount_rial": 2_500,
            "card_amount_rial": 7_500,
            "payment_channel_id": terminal_id,
            "tracking_number": "API-TRACE-001",
            "source_key": "fin15:api:patient-payment:1",
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    serial = response.data["tracking_serial"]
    assert isinstance(serial, int) and serial > 0
    assert (
        PatientPaymentTender.objects.get(
            ledger_entry_id=response.data["ledger_entry_id"]
        ).tracking_serial
        == serial
    )
    assert response.data["amount_rial"] == 10_000
    assert response.data["cash_amount_rial"] == 2_500
    assert response.data["card_amount_rial"] == 7_500
    assert response.data["cashbox_movement_id"] is not None
    assert PatientLedgerEntry.objects.count() == 1
    assert PatientPaymentTender.objects.count() == 1
    assert CashboxMovement.objects.count() == 1
    assert PatientAccount.objects.get(patient=patient).balance_rial == -10_000

    register = client.get(
        "/api/v1/finance/patient-payments/",
        {"tender_type": "mixed", "payment_channel_id": terminal_id},
    )
    assert register.status_code == 200, register.data
    assert register.data["count"] == 1
    assert register.data["results"][0]["transfer_amount_rial"] == 0
    assert register.data["results"][0]["payment_channel_id"] == terminal_id

    duplicate = client.post(
        "/api/v1/finance/patient-payments/",
        {
            "patient_id": str(patient.pk),
            "cash_amount_rial": 2_500,
            "card_amount_rial": 7_500,
            "payment_channel_id": terminal_id,
            "tracking_number": "API-TRACE-001",
            "source_key": "fin15:api:patient-payment:1",
        },
        format="json",
    )
    assert duplicate.status_code == 409

    from datetime import timedelta

    from django.utils import timezone

    tomorrow = timezone.localdate() + timedelta(days=1)
    monkeypatch.setattr(timezone, "localdate", lambda: tomorrow)
    assert client.get("/api/v1/finance/patient-payments/").data["count"] == 0
    manager, _ = _client_with_permissions(
        "finance.patient_payment.view", "finance.patient_payment.history"
    )
    assert manager.get("/api/v1/finance/patient-payments/").data["count"] == 1


@pytest.mark.django_db
def test_patient_payment_api_rejects_missing_card_metadata_and_unknown_fields() -> None:
    client, actor = _client_with_permissions("finance.patient_payment.record")
    patient = _patient(actor)
    assert client.get("/api/v1/finance/patient-payments/").status_code == 403

    missing_tracking = client.post(
        "/api/v1/finance/patient-payments/",
        {
            "patient_id": str(patient.pk),
            "cash_amount_rial": 0,
            "card_amount_rial": 100,
            "source_key": "fin15:api:patient-payment:missing",
        },
        format="json",
    )
    assert missing_tracking.status_code == 400

    overposted = client.post(
        "/api/v1/finance/patient-payments/",
        {
            "patient_id": str(patient.pk),
            "cash_amount_rial": 100,
            "card_amount_rial": 0,
            "source_key": "fin15:api:patient-payment:unknown",
            "is_superuser": True,
        },
        format="json",
    )
    assert overposted.status_code == 400
    assert PatientLedgerEntry.objects.count() == 0


@pytest.mark.django_db
def test_expense_api_lists_filters_and_tracks_cashbox_balance() -> None:
    client, _ = _client_with_permissions(
        "finance.expense.create",
        "finance.expense.view",
        "finance.cashbox.view",
        "finance.expense.reverse",
    )
    created = client.post(
        "/api/v1/finance/expenses/",
        {
            "expense_date": "2026-12-02",
            "category": "Utilities",
            "description": "Monthly electricity bill",
            "amount_rial": 30_000,
            "payment_method": "cash",
            "source_key": "fin15:api:expense:utilities",
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    assert created.data["cashbox_movement_id"] is not None

    reversal = client.post(
        f"/api/v1/finance/expenses/{created.data['id']}/reversals/",
        {
            "reversal_date": "2026-12-03",
            "amount_rial": 2_000,
            "reason": "Supplier returned part of the payment",
            "source_key": "fin15:api:expense:utilities:reversal",
        },
        format="json",
    )
    assert reversal.status_code == 201, reversal.data

    listed = client.get(
        "/api/v1/finance/expenses/",
        {
            "date_from": "2026-12-01",
            "date_to": "2026-12-03",
            "category": "Utilities",
            "payment_method": "cash",
        },
    )
    assert listed.status_code == 200, listed.data
    assert listed.data["count"] == 1
    expense_row = listed.data["results"][0]
    assert expense_row["reversed_amount_rial"] == 2_000
    assert expense_row["net_amount_rial"] == 28_000
    assert len(expense_row["reversals"]) == 1
    assert expense_row["reversals"][0]["reason"] == "Supplier returned part of the payment"
    assert expense_row["reversals"][0]["created_by"]

    summary = client.get("/api/v1/finance/cashbox/")
    assert summary.status_code == 200
    assert summary.data == {
        "cash_in_rial": 2_000,
        "cash_out_rial": 30_000,
        "balance_rial": -28_000,
    }

    movements = client.get(
        "/api/v1/finance/cashbox/movements/",
        {"direction": "out", "movement_type": "clinic_expense"},
    )
    assert movements.status_code == 200, movements.data
    assert movements.data["count"] == 1
    assert movements.data["results"][0]["amount_rial"] == 30_000
    assert movements.data["results"][0]["expense_id"] == created.data["id"]


@pytest.mark.django_db
def test_expense_api_reversal_requires_manager_permission_and_is_audited() -> None:
    creator, _ = _client_with_permissions("finance.expense.create")
    expense_response = creator.post(
        "/api/v1/finance/expenses/",
        {
            "expense_date": "2026-12-02",
            "category": "Supplies",
            "description": "Clinic supplies",
            "amount_rial": 10_000,
            "payment_method": "cash",
            "source_key": "fin15:api:expense:reversal",
        },
        format="json",
    )
    assert expense_response.status_code == 201
    expense_id = expense_response.data["id"]

    ordinary_user, _ = _client_with_permissions()
    denied = ordinary_user.post(
        f"/api/v1/finance/expenses/{expense_id}/reversals/",
        {
            "reversal_date": "2026-12-03",
            "amount_rial": 2_000,
            "reason": "Partial refund",
            "source_key": "fin15:api:expense:reversal:denied",
        },
        format="json",
    )
    assert denied.status_code == 403

    manager, _ = _client_with_permissions("finance.expense.reverse")
    reversed_response = manager.post(
        f"/api/v1/finance/expenses/{expense_id}/reversals/",
        {
            "reversal_date": "2026-12-03",
            "amount_rial": 2_000,
            "reason": "Partial supplier refund",
            "source_key": "fin15:api:expense:reversal:approved",
        },
        format="json",
    )
    assert reversed_response.status_code == 201, reversed_response.data
    assert reversed_response.data["amount_rial"] == 2_000
    assert reversed_response.data["cashbox_movement_id"] is not None
    assert ClinicExpense.objects.count() == 1
    reversal_event = AuditEvent.objects.get(
        module="finance",
        action="clinic_expense.reversed",
        object_id=reversed_response.data["id"],
    )
    reversal_after_data = reversal_event.after_data
    assert reversal_after_data is not None
    assert "reason" not in reversal_after_data


@pytest.mark.django_db
def test_cashbox_adjustment_api_requires_permission_and_reasoned_opening_inflow() -> None:
    denied, _ = _client_with_permissions()
    assert (
        denied.post(
            "/api/v1/finance/cashbox/adjustments/",
            {
                "direction": "in",
                "amount_rial": 100_000,
                "reason": "Opening cash",
                "source_key": "fin15:api:cashbox:denied",
                "opening_balance": True,
            },
            format="json",
        ).status_code
        == 403
    )

    client, _ = _client_with_permissions("finance.cashbox.adjust", "finance.cashbox.view")
    invalid = client.post(
        "/api/v1/finance/cashbox/adjustments/",
        {
            "direction": "out",
            "amount_rial": 100_000,
            "reason": "Invalid opening direction",
            "source_key": "fin15:api:cashbox:invalid",
            "opening_balance": True,
        },
        format="json",
    )
    assert invalid.status_code == 400

    created = client.post(
        "/api/v1/finance/cashbox/adjustments/",
        {
            "direction": "in",
            "amount_rial": 100_000,
            "reason": "Opening cash float",
            "source_key": "fin15:api:cashbox:opening",
            "opening_balance": True,
        },
        format="json",
    )
    assert created.status_code == 201, created.data
    assert created.data["movement_type"] == "opening_balance"
    adjustment_event = AuditEvent.objects.get(
        module="finance",
        action="cashbox.adjusted",
        object_id=created.data["id"],
    )
    adjustment_after_data = adjustment_event.after_data
    assert adjustment_after_data is not None
    assert "reason" not in adjustment_after_data
    assert client.get("/api/v1/finance/cashbox/").data["balance_rial"] == 100_000


@pytest.mark.django_db
def test_finance_api_rejects_unknown_query_parameters_and_unbounded_expense_pages() -> None:
    client, _ = _client_with_permissions("finance.expense.view")
    unknown = client.get("/api/v1/finance/expenses/", {"unexpected": "value"})
    oversized = client.get("/api/v1/finance/expenses/", {"limit": 101})
    invalid_date = client.get("/api/v1/finance/expenses/", {"date_from": "not-a-date"})

    assert unknown.status_code == 400
    assert oversized.status_code == 400
    assert invalid_date.status_code == 400


@pytest.mark.django_db
def test_patient_transfer_api_records_bank_account_destination_without_cashbox_inflow() -> None:
    client, actor = _client_with_permissions(
        "finance.payment_channel.manage",
        "finance.patient_payment.record",
        "finance.patient_payment.view",
        "finance.cashbox.view",
    )
    patient = _patient(actor)
    bank_response = client.post(
        "/api/v1/finance/payment-channels/",
        {
            "name": "Patient bank destination",
            "channel_type": "bank_account",
            "bank_name": "Example Bank",
        },
        format="json",
    )
    assert bank_response.status_code == 201, bank_response.data

    response = client.post(
        "/api/v1/finance/patient-payments/",
        {
            "patient_id": str(patient.pk),
            "cash_amount_rial": 0,
            "card_amount_rial": 0,
            "transfer_amount_rial": 85_000,
            "bank_account_channel_id": bank_response.data["id"],
            "payment_reference": "BANK-API-85000",
            "source_key": "fin04:api:patient-transfer:1",
        },
        format="json",
    )
    assert response.status_code == 201, response.data
    assert response.data["amount_rial"] == 85_000
    assert response.data["transfer_amount_rial"] == 85_000
    assert response.data["bank_account_channel_id"] == bank_response.data["id"]
    assert response.data["payment_reference"] == "BANK-API-85000"
    assert response.data["cashbox_movement_id"] is None
    assert CashboxMovement.objects.count() == 0
    assert PatientPaymentTender.objects.count() == 1
    assert client.get("/api/v1/finance/cashbox/").data["balance_rial"] == 0
    register = client.get(
        "/api/v1/finance/patient-payments/",
        {
            "tender_type": "transfer",
            "bank_account_channel_id": bank_response.data["id"],
        },
    )
    assert register.status_code == 200, register.data
    assert register.data["count"] == 1
    assert register.data["results"][0]["payment_reference"] == "BANK-API-85000"


@pytest.mark.django_db
def test_patient_bank_transfer_api_rejects_duplicate_destination_reference() -> None:
    client, actor = _client_with_permissions(
        "finance.payment_channel.manage",
        "finance.patient_payment.record",
    )
    first_patient = _patient(actor)
    second_patient = _patient(actor)
    bank = client.post(
        "/api/v1/finance/payment-channels/",
        {
            "name": "Duplicate reference bank",
            "channel_type": "bank_account",
            "bank_name": "Example Bank",
        },
        format="json",
    )
    assert bank.status_code == 201, bank.data

    payload = {
        "cash_amount_rial": 0,
        "card_amount_rial": 0,
        "transfer_amount_rial": 8_500,
        "bank_account_channel_id": bank.data["id"],
        "payment_reference": "BANK-API-DUPLICATE-001",
    }
    first = client.post(
        "/api/v1/finance/patient-payments/",
        {
            **payload,
            "patient_id": str(first_patient.pk),
            "source_key": "fin15:api:patient-transfer:duplicate:first",
        },
        format="json",
    )
    assert first.status_code == 201, first.data

    duplicate = client.post(
        "/api/v1/finance/patient-payments/",
        {
            **payload,
            "patient_id": str(second_patient.pk),
            "source_key": "fin15:api:patient-transfer:duplicate:second",
        },
        format="json",
    )
    assert duplicate.status_code == 409
    assert PatientLedgerEntry.objects.count() == 1


@pytest.mark.django_db
def test_bank_transfer_expense_requires_payment_reference() -> None:
    client, _ = _client_with_permissions(
        "finance.payment_channel.manage",
        "finance.expense.create",
    )
    bank = client.post(
        "/api/v1/finance/payment-channels/",
        {
            "name": "Expense transfer bank",
            "channel_type": "bank_account",
            "bank_name": "Example Bank",
        },
        format="json",
    )
    assert bank.status_code == 201, bank.data

    missing_reference = client.post(
        "/api/v1/finance/expenses/",
        {
            "expense_date": "2026-12-03",
            "category": "Supplier",
            "description": "Bank transfer without reference",
            "amount_rial": 12_000,
            "payment_method": "transfer",
            "payment_channel_id": bank.data["id"],
            "source_key": "fin15:api:expense:transfer:missing-reference",
        },
        format="json",
    )
    assert missing_reference.status_code == 400
    assert ClinicExpense.objects.count() == 0

    recorded = client.post(
        "/api/v1/finance/expenses/",
        {
            "expense_date": "2026-12-03",
            "category": "Supplier",
            "description": "Bank transfer with reference",
            "amount_rial": 12_000,
            "payment_method": "transfer",
            "payment_channel_id": bank.data["id"],
            "payment_reference": "BANK-EXPENSE-12000",
            "source_key": "fin15:api:expense:transfer:with-reference",
        },
        format="json",
    )
    assert recorded.status_code == 201, recorded.data
    assert recorded.data["payment_reference"] == "BANK-EXPENSE-12000"
    assert recorded.data["cashbox_movement_id"] is None


@pytest.mark.django_db
def test_reception_global_payment_register_is_bounded_before_filters() -> None:
    manager = User.objects.create_superuser(username="payment-cap-owner")
    writer = APIClient()
    writer.force_authenticate(user=manager)
    patient = _patient(manager)
    path = "/api/v1/finance/patient-payments/"
    receipts = []
    for index in range(12):
        result = writer.post(
            path,
            {
                "patient_id": str(patient.pk),
                "cash_amount_rial": 1000,
                "card_amount_rial": 0,
                "source_key": f"reception-cap:{index}",
            },
            format="json",
        )
        assert result.status_code == 201, result.data
        receipts.append(result.data["ledger_entry_id"])
    reader, actor = _client_with_permissions(
        "patients.read", "finance.patient_payment.view", "finance.patient_payment.history"
    )
    role, _ = Role.objects.get_or_create(code="receptionist", defaults={"name": "Reception"})
    actor.identity_profile.roles.add(role)
    first = reader.get(path, {"limit": 100})
    assert first.status_code == 200, first.data
    assert first.data["count"] == 10
    assert {row["ledger_entry_id"] for row in first.data["results"]} == set(receipts[-10:])
    assert reader.get(path, {"offset": 10}).data["results"] == []
    assert (
        reader.get(
            path,
            {
                key: str(value)
                for key, value in ({"patient_id": str(patient.pk), "limit": 100}).items()
            },
        ).data["count"]
        == 12
    )


@pytest.mark.django_db
def test_patient_salary_payment_api_without_bank_reference_and_installment_allocation() -> None:
    from datetime import timedelta

    from django.utils import timezone

    from dr_saadat.apps.finance.application.ledger import post_patient_entry

    client, actor = _client_with_permissions(
        "patients.read",
        "finance.patient_payment.record",
        "finance.patient_payment.view",
        "finance.create_installment_plan",
        "finance.view_installment_plan",
        "finance.allocate_installment_payment",
    )
    patient = _patient(actor)
    endpoint = "/api/v1/finance/patient-payments/"
    patient_url = f"/api/v1/patients/{patient.pk}"
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=500,
        actor=actor,
        source_key="salary-example-ordinary-charge",
    )
    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=1_500,
        actor=actor,
        source_key="salary-example-charge",
    )
    tender = {"cash_amount_rial": 0, "card_amount_rial": 0, "salary_amount_rial": 500}
    receipt = client.post(
        endpoint,
        {**tender, "patient_id": str(patient.pk), "source_key": "salary-one"},
        format="json",
    )
    assert receipt.status_code == 201, receipt.data
    assert receipt.data["amount_rial"] == receipt.data["salary_amount_rial"] == 500
    assert receipt.data["tracking_serial"] > 0
    assert receipt.data["tracking_number"] == receipt.data["payment_reference"] == ""
    assert receipt.data["cashbox_movement_id"] is None
    assert PatientAccount.objects.get(patient=patient).balance_rial == 1_500
    assert (
        client.post(
            endpoint,
            {
                **tender,
                "patient_id": str(patient.pk),
                "source_key": "salary-invalid",
                "tracking_number": "NOT-A-BANK-PAYMENT",
            },
            format="json",
        ).status_code
        == 400
    )
    listing = client.get(endpoint, {"patient_id": str(patient.pk), "tender_type": "salary"})
    assert listing.status_code == 200, listing.data
    assert listing.data["results"][0]["salary_amount_rial"] == 500

    plan = client.post(
        f"{patient_url}/installments/create/",
        {
            "obligation_entry_id": str(obligation.pk),
            "due_dates": [
                (timezone.localdate() + timedelta(days=offset)).isoformat() for offset in (30, 60)
            ],
        },
        format="json",
    )
    assert plan.status_code == 201, plan.data
    schedules = client.get(f"{patient_url}/installments/")
    assert schedules.status_code == 200, schedules.data
    revision = schedules.data["results"][0]
    row = revision["installments"][0]
    paid = client.post(
        f"{patient_url}/installments/{plan.data['plan_id']}/pay/",
        {
            **tender,
            "revision_id": revision["id"],
            "installment_id": row["id"],
            "source_key": "salary-installment",
        },
        format="json",
    )
    assert paid.status_code == 201, paid.data
    assert (
        PatientPaymentTender.objects.get(
            ledger_entry_id=paid.data["ledger_entry_id"]
        ).salary_amount_rial
        == 500
    )
    assert PatientAccount.objects.get(patient=patient).balance_rial == 1_000
    assert not CashboxMovement.objects.exists()
