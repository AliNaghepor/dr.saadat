"""Discount and zero-value receipt invariants."""

from datetime import date
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, transaction
from rest_framework.test import APIClient

from dr_saadat.apps.finance.application.installments import create_installment_plan
from dr_saadat.apps.finance.application.ledger import (
    LedgerInputInvalid,
    ZeroReceiptDuplicateSource,
    ZeroReceiptInputInvalid,
    issue_patient_zero_receipt,
    post_patient_entry,
)
from dr_saadat.apps.finance.models import PatientAccount, PatientLedgerEntry, PatientZeroReceipt
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient

User = get_user_model()


def _actor(*, superuser: bool = True) -> Any:
    count = User.objects.count() + 1
    if superuser:
        user = User.objects.create_superuser(
            username=f"finance-discount-{count}",
            email=f"finance-discount-{count}@example.test",
            password="Strong-test-password-123",
        )
    else:
        user = User.objects.create_user(
            username=f"finance-discount-{count}",
            email=f"finance-discount-{count}@example.test",
            password="Strong-test-password-123",
        )
    IdentityProfile.objects.create(user=user)
    return user


def _account(actor: Any, *, debt_rial: int = 5_000) -> PatientAccount:
    count = Patient.objects.count() + 1
    patient = Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"FIN-ZERO-{count}",
        first_name="Finance",
        last_name=f"Discount {count}",
        created_by=actor,
        updated_by=actor,
    )
    account = PatientAccount.objects.create(patient=patient)
    if debt_rial:
        post_patient_entry(
            patient_id=patient.pk,
            entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
            amount_rial=debt_rial,
            actor=actor,
            source_key=f"zero-receipt-test:obligation:{count}",
        )
        account.refresh_from_db()
    return account


@pytest.mark.django_db
def test_discount_requires_reason_and_permission() -> None:
    actor = _actor()
    account = _account(actor)
    with pytest.raises(LedgerInputInvalid, match="reason"):
        post_patient_entry(
            patient_id=account.patient_id,
            entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
            amount_rial=500,
            actor=actor,
        )

    unprivileged = _actor(superuser=False)
    with pytest.raises(PermissionDenied):
        post_patient_entry(
            patient_id=account.patient_id,
            entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
            amount_rial=500,
            reason="Courtesy discount",
            actor=unprivileged,
        )
    assert account.entries.filter(entry_type=PatientLedgerEntry.EntryType.DISCOUNT).count() == 0


@pytest.mark.django_db
def test_discount_is_capped_by_locked_positive_patient_balance() -> None:
    actor = _actor()
    account = _account(actor, debt_rial=1_000)
    discount = post_patient_entry(
        patient_id=account.patient_id,
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        amount_rial=1_000,
        reason="Manager-approved full settlement",
        actor=actor,
        source_key="discount:full-settlement",
    )
    account.refresh_from_db()
    assert discount.reason == "Manager-approved full settlement"
    assert account.balance_rial == 0

    with pytest.raises(LedgerInputInvalid, match="positive outstanding debt"):
        post_patient_entry(
            patient_id=account.patient_id,
            entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
            amount_rial=1,
            reason="Must not create credit",
            actor=actor,
        )
    assert account.entries.filter(entry_type=PatientLedgerEntry.EntryType.DISCOUNT).count() == 1


@pytest.mark.django_db
def test_discount_reason_and_debt_cap_are_enforced_by_database_trigger() -> None:
    actor = _actor()
    account = _account(actor, debt_rial=100)
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientLedgerEntry.objects.create(
                account=account,
                entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
                amount_rial=101,
                balance_delta_rial=-101,
                reason="Over the outstanding debt",
                created_by=actor,
            )
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientLedgerEntry.objects.create(
                account=account,
                entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
                amount_rial=10,
                balance_delta_rial=-10,
                reason="   ",
                created_by=actor,
            )


@pytest.mark.django_db
def test_zero_receipt_records_zero_amounts_and_does_not_create_credit() -> None:
    actor = _actor()
    account = _account(actor, debt_rial=2_000)
    balance_before = account.balance_rial
    entries_before = PatientLedgerEntry.objects.filter(account=account).count()
    receipt = issue_patient_zero_receipt(
        account_id=account.pk,
        reason="Treatment provided free of charge",
        actor=actor,
        source_key="zero-receipt:free-treatment:1",
    )
    account.refresh_from_db()
    assert receipt.cash_amount_rial == 0
    assert receipt.card_amount_rial == 0
    assert receipt.net_amount_rial == 0
    assert receipt.reason == "Treatment provided free of charge"
    assert account.balance_rial == balance_before
    assert PatientLedgerEntry.objects.filter(account=account).count() == entries_before
    assert not PatientLedgerEntry.objects.filter(
        account=account,
        entry_type=PatientLedgerEntry.EntryType.CREDIT,
    ).exists()


@pytest.mark.django_db
def test_zero_receipt_requires_reason_and_permission() -> None:
    actor = _actor()
    account = _account(actor)
    with pytest.raises(ZeroReceiptInputInvalid):
        issue_patient_zero_receipt(account_id=account.pk, reason="  ", actor=actor)
    unprivileged = _actor(superuser=False)
    with pytest.raises(PermissionDenied):
        issue_patient_zero_receipt(
            account_id=account.pk,
            reason="Free treatment",
            actor=unprivileged,
        )
    assert PatientZeroReceipt.objects.count() == 0


@pytest.mark.django_db
def test_zero_receipt_source_key_is_idempotent() -> None:
    actor = _actor()
    account = _account(actor)
    issue_patient_zero_receipt(
        account_id=account.pk,
        reason="Management-approved free service",
        actor=actor,
        source_key="zero-receipt:duplicate",
    )
    with pytest.raises(ZeroReceiptDuplicateSource):
        issue_patient_zero_receipt(
            account_id=account.pk,
            reason="Management-approved free service",
            actor=actor,
            source_key="zero-receipt:duplicate",
        )
    assert PatientZeroReceipt.objects.filter(account=account).count() == 1


@pytest.mark.django_db
def test_zero_receipt_is_immutable_in_application_and_database() -> None:
    actor = _actor()
    account = _account(actor)
    receipt = issue_patient_zero_receipt(
        account_id=account.pk,
        reason="Contract-covered service",
        actor=actor,
    )
    with pytest.raises(ValueError, match="append-only"):
        receipt.delete()
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientZeroReceipt.objects.filter(pk=receipt.pk).update(reason="Tampered")
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientZeroReceipt.objects.filter(pk=receipt.pk).delete()


@pytest.mark.django_db
def test_database_rejects_nonzero_or_reasonless_zero_receipts() -> None:
    actor = _actor()
    account = _account(actor)
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientZeroReceipt.objects.create(
                account=account,
                cash_amount_rial=1,
                reason="This must not be a zero receipt",
                created_by=actor,
            )
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientZeroReceipt.objects.create(
                account=account,
                reason="   ",
                created_by=actor,
            )


@pytest.mark.django_db
def test_zero_receipt_api_preserves_balance_and_rejects_duplicate_and_overposting() -> None:
    actor = _actor()
    account = _account(actor, debt_rial=2000)
    other = _account(actor, debt_rial=0)
    client = APIClient()
    client.force_authenticate(user=actor)
    path = f"/api/v1/patients/{account.patient_id}/zero-receipts/"
    body = {"reason": "Free service", "source_key": "zero:api:one"}
    response = client.post(path, body, format="json")
    assert response.status_code == 201, response.data
    assert response.data["net_amount_rial"] == 0
    assert client.post(path, body, format="json").status_code == 409
    assert client.post(path, {**body, "amount_rial": 1}, format="json").status_code == 400
    assert client.get(path).data["count"] == 1
    assert client.get(f"/api/v1/patients/{other.patient_id}/zero-receipts/").data["count"] == 0
    account.refresh_from_db()
    assert account.balance_rial == 2000
    assert account.entries.count() == 1


@pytest.mark.django_db
def test_discount_api_does_not_consume_reserved_installments() -> None:
    actor = _actor()
    account = _account(actor, debt_rial=6000)
    obligation = account.entries.get(entry_type=PatientLedgerEntry.EntryType.OBLIGATION)
    create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=2,
        due_dates=[date(2027, 1, 1), date(2027, 2, 1)],
        actor=actor,
    )
    post_patient_entry(
        patient_id=account.patient_id,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=2000,
        actor=actor,
        source_key="discount:api:other-debt",
    )
    client = APIClient()
    client.force_authenticate(user=actor)
    path = f"/api/v1/patients/{account.patient_id}/discounts/"
    body = {"amount_rial": 2000, "reason": "Approved", "source_key": "discount:api:one"}
    assert client.post(path, {**body, "amount_rial": 2001}, format="json").status_code == 400
    response = client.post(path, body, format="json")
    assert response.status_code == 201, response.data
    account.refresh_from_db()
    assert account.balance_rial == 6000
    assert (
        client.post(
            path, {**body, "source_key": "discount:api:two", "amount_rial": 1}, format="json"
        ).status_code
        == 400
    )
    assert account.entries.filter(entry_type=PatientLedgerEntry.EntryType.DISCOUNT).count() == 1


@pytest.mark.django_db
def test_zero_receipt_and_discount_permissions_are_independent() -> None:
    actor = _actor()
    account = _account(actor)
    user = _actor(superuser=False)
    role = Role.objects.create(code="zero_api_reader", name="Zero receipt reader")
    role.permissions.add(
        *PermissionCode.objects.filter(
            code__in=("patients.read", "finance.view_zero_receipt"),
        )
    )
    user.identity_profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    base = f"/api/v1/patients/{account.patient_id}/"
    assert client.get(base + "zero-receipts/").status_code == 200
    assert client.post(base + "zero-receipts/", {}, format="json").status_code == 403
    assert client.post(base + "discounts/", {}, format="json").status_code == 403


@pytest.mark.django_db
def test_regular_receipt_cannot_consume_scheduled_debt() -> None:
    from dr_saadat.apps.finance.application.patient_summary import patient_summary

    actor = _actor()
    account = _account(actor, debt_rial=6000)
    obligation = account.entries.get(entry_type=PatientLedgerEntry.EntryType.OBLIGATION)
    create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=2,
        due_dates=[date(2027, 1, 1), date(2027, 2, 1)],
        actor=actor,
    )
    post_patient_entry(
        patient_id=account.patient_id,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=2000,
        actor=actor,
        source_key="receipt:reserved:extra",
    )
    assert patient_summary(account.patient_id) == {
        "balance_rial": 8000,
        "installment_remaining_rial": 6000,
        "non_installment_debt_rial": 2000,
        "credit_rial": 0,
        "installment_reconciliation_gap_rial": 0,
    }
    client = APIClient()
    client.force_authenticate(user=actor)
    path = "/api/v1/finance/patient-payments/"
    body = {
        "patient_id": str(account.patient_id),
        "cash_amount_rial": 2000,
        "card_amount_rial": 0,
        "source_key": "receipt:reserved:payment",
    }
    assert client.post(path, {**body, "cash_amount_rial": 2001}, format="json").status_code == 400
    assert client.post(path, body, format="json").status_code == 201
    assert patient_summary(account.patient_id)["non_installment_debt_rial"] == 0
    assert patient_summary(account.patient_id)["installment_remaining_rial"] == 6000


@pytest.mark.django_db
def test_combined_receipt_and_discount_roll_back_and_preserve_installments() -> None:
    from dr_saadat.apps.finance.application.patient_summary import patient_summary
    from dr_saadat.apps.finance.models import CashboxMovement, PatientPaymentTender

    actor = _actor()
    account = _account(actor, debt_rial=6000)
    obligation = account.entries.get(entry_type=PatientLedgerEntry.EntryType.OBLIGATION)
    create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=2,
        due_dates=[date(2027, 1, 1), date(2027, 2, 1)],
        actor=actor,
    )
    post_patient_entry(
        patient_id=account.patient_id,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=2000,
        actor=actor,
        source_key="receipt:combined:ordinary-debt",
    )
    client = APIClient()
    client.force_authenticate(user=actor)
    path = "/api/v1/finance/patient-payments/"
    body = {
        "patient_id": str(account.patient_id),
        "cash_amount_rial": 1200,
        "card_amount_rial": 0,
        "source_key": "receipt:combined:cash",
        "discount_amount_rial": 800,
        "discount_reason": "Approved settlement",
    }
    assert (
        client.post(path, {**body, "discount_amount_rial": 801}, format="json").status_code == 400
    )
    assert client.post(path, {**body, "discount_reason": ""}, format="json").status_code == 400
    assert account.entries.count() == 2
    assert PatientPaymentTender.objects.count() == 0
    assert CashboxMovement.objects.count() == 0

    result = client.post(path, body, format="json")
    assert result.status_code == 201, result.data
    assert result.data["amount_rial"] == 1200
    assert result.data["discount_amount_rial"] == 800
    assert result.data["tracking_serial"] is not None
    assert "zero_receipt_id" not in result.data
    discount = account.entries.get(pk=result.data["discount_ledger_entry_id"])
    assert discount.metadata["payment_ledger_entry_id"] == result.data["ledger_entry_id"]
    assert discount.reason == body["discount_reason"]
    assert patient_summary(account.patient_id)["non_installment_debt_rial"] == 0
    assert patient_summary(account.patient_id)["installment_remaining_rial"] == 6000
    assert client.post(path, body, format="json").status_code == 409
    assert PatientPaymentTender.objects.count() == CashboxMovement.objects.count() == 1
    assert account.entries.count() == 4


@pytest.mark.django_db
def test_full_ordinary_discount_creates_one_linked_zero_receipt_with_permissions() -> None:
    from dr_saadat.apps.finance.models import CashboxMovement, PatientPaymentTender

    actor = _actor()
    account = _account(actor, debt_rial=2000)
    user = _actor(superuser=False)
    role = Role.objects.create(code="test_receipt_combined", name="Combined receipt regular")
    role.permissions.add(
        *PermissionCode.objects.filter(
            code__in=("patients.read", "finance.patient_payment.record"),
        )
    )
    user.identity_profile.roles.add(role)
    client = APIClient()
    client.force_authenticate(user=user)
    path = "/api/v1/finance/patient-payments/"
    body = {
        "patient_id": str(account.patient_id),
        "cash_amount_rial": 0,
        "card_amount_rial": 0,
        "source_key": "receipt:combined:zero",
        "discount_amount_rial": 2000,
        "discount_reason": "Approved full discount",
    }
    assert client.post(path, body, format="json").status_code == 403
    assert client.post(path, {**body, "cash_amount_rial": 1}, format="json").status_code == 403
    role.permissions.add(PermissionCode.objects.get(code="finance.apply_patient_discount"))
    user = User.objects.get(pk=user.pk)
    client.force_authenticate(user=user)
    assert client.post(path, body, format="json").status_code == 403
    assert account.entries.count() == 1
    assert not PatientZeroReceipt.objects.exists()

    client.force_authenticate(user=actor)
    assert (
        client.post(path, {**body, "discount_amount_rial": 1999}, format="json").status_code == 400
    )
    assert not PatientZeroReceipt.objects.exists()
    result = client.post(path, body, format="json")
    assert result.status_code == 201, result.data
    assert result.data["tracking_serial"] is None
    assert result.data["ledger_entry_id"] is None
    assert result.data["amount_rial"] == 0
    assert result.data["discount_amount_rial"] == 2000
    zero = PatientZeroReceipt.objects.get(pk=result.data["zero_receipt_id"])
    discount = account.entries.get(pk=result.data["discount_ledger_entry_id"])
    assert discount.metadata["zero_receipt_id"] == str(zero.pk)
    assert zero.reason == body["discount_reason"]
    assert not CashboxMovement.objects.exists()
    assert not PatientPaymentTender.objects.exists()
    account.refresh_from_db()
    assert account.balance_rial == 0
    assert client.post(path, body, format="json").status_code == 409
    assert (
        client.post(
            path,
            {
                **body,
                "cash_amount_rial": 1,
                "discount_amount_rial": 0,
                "discount_reason": "",
            },
            format="json",
        ).status_code
        == 409
    )
    assert PatientZeroReceipt.objects.count() == 1
    assert account.entries.count() == 2
