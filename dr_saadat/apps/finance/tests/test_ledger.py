"""Patient ledger invariants and allocation regression tests."""

from typing import Any
from uuid import uuid4

import pytest
from django.contrib.auth import get_user_model
from django.db import DatabaseError, transaction

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.finance.application.ledger import (
    LedgerDuplicateSource,
    LedgerInputInvalid,
    LedgerReferenceUnavailable,
    allocate_patient_credit,
    issue_patient_zero_receipt,
    post_patient_entry,
    rebuild_patient_account_balance,
    refund_patient_credit,
)
from dr_saadat.apps.finance.models import (
    PatientAccount,
    PatientLedgerAllocation,
    PatientLedgerEntry,
    PatientZeroReceipt,
)
from dr_saadat.apps.identity.models import IdentityProfile
from dr_saadat.apps.patients.models import Patient

User = get_user_model()


def _actor() -> Any:
    count = User.objects.count() + 1
    user = User.objects.create_superuser(
        username=f"finance-test-{count}",
        email=f"finance-test-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    return user


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"FIN-PAT-{count}",
        first_name="Ledger",
        last_name=f"Patient {count}",
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_ledger_rejects_patient_id_outside_patients_contract() -> None:
    actor = _actor()

    with pytest.raises(LedgerReferenceUnavailable, match="selected patient does not exist"):
        post_patient_entry(
            patient_id=uuid4(),
            entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
            amount_rial=1_000,
            actor=actor,
        )

    assert PatientAccount.objects.count() == 0
    assert PatientLedgerEntry.objects.count() == 0


@pytest.mark.django_db
def test_refund_rejects_patient_id_outside_patients_contract() -> None:
    actor = _actor()

    with pytest.raises(LedgerReferenceUnavailable, match="selected patient does not exist"):
        refund_patient_credit(
            patient_id=uuid4(),
            amount_rial=1_000,
            reason="Refund regression for missing patient",
            actor=actor,
        )

    assert PatientAccount.objects.count() == 0
    assert PatientLedgerEntry.objects.count() == 0


@pytest.mark.django_db
def test_patient_balance_uses_positive_debt_and_negative_credit_convention() -> None:
    actor = _actor()
    patient = _patient(actor)

    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=10_000,
        actor=actor,
        source_key="treatment:obligation:1",
    )
    receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=4_000,
        actor=actor,
        source_key="payment:receipt:1",
    )
    discount = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        amount_rial=1_000,
        reason="Approved test discount",
        actor=actor,
        source_key="discount:1",
    )
    credit = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.CREDIT,
        amount_rial=6_000,
        actor=actor,
        source_key="credit:1",
    )

    account = PatientAccount.objects.get(patient=patient)
    assert obligation.balance_delta_rial == 10_000
    assert receipt.balance_delta_rial == -4_000
    assert discount.balance_delta_rial == -1_000
    assert credit.balance_delta_rial == -6_000
    assert account.balance_rial == -1_000
    events = AuditEvent.objects.filter(
        module="finance",
        action="finance.patient_ledger.posted",
    ).order_by("occurred_at", "pk")
    assert events.count() == 4
    last_event = events.last()
    assert last_event is not None
    assert last_event.after_data == {
        "entry_type": PatientLedgerEntry.EntryType.CREDIT,
        "amount_rial": 6_000,
        "balance_delta_rial": -6_000,
        "balance_rial": -1_000,
    }


@pytest.mark.django_db
def test_credit_allocation_is_distinct_from_balance_movement() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=8_000,
        actor=actor,
        source_key="treatment:allocation:1",
    )
    receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=5_000,
        actor=actor,
        source_key="payment:allocation:1",
    )
    account = PatientAccount.objects.get(patient=patient)
    balance_before = account.balance_rial

    allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=3_000,
        actor=actor,
    )

    account.refresh_from_db()
    assert allocation.amount_rial == 3_000
    assert account.balance_rial == balance_before == 3_000
    assert PatientLedgerAllocation.objects.filter(credit_entry=receipt).count() == 1
    event = AuditEvent.objects.get(
        module="finance",
        action="finance.patient_credit.allocated",
        object_id=str(allocation.pk),
    )
    assert event.after_data == {
        "credit_entry_id": str(receipt.pk),
        "obligation_entry_id": str(obligation.pk),
        "amount_rial": 3_000,
    }


@pytest.mark.django_db
def test_refund_and_zero_receipt_are_audited_without_patient_details() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.CREDIT,
        amount_rial=1_000,
        actor=actor,
    )

    refund = refund_patient_credit(
        patient_id=patient.pk,
        amount_rial=400,
        reason="Do not copy this free-text reason into audit.",
        actor=actor,
    )
    refund_event = AuditEvent.objects.get(
        module="finance",
        action="finance.patient_ledger.refunded",
        object_id=str(refund.pk),
    )
    assert refund_event.after_data == {
        "entry_type": PatientLedgerEntry.EntryType.REFUND,
        "amount_rial": 400,
        "balance_delta_rial": 400,
        "balance_rial": -600,
    }
    assert "reason" not in refund_event.after_data

    account = PatientAccount.objects.get(patient=patient)
    zero_receipt = issue_patient_zero_receipt(
        account_id=account.pk,
        reason="Do not copy this free-text reason into audit.",
        actor=actor,
    )
    assert isinstance(zero_receipt, PatientZeroReceipt)
    zero_event = AuditEvent.objects.get(
        module="finance",
        action="finance.patient_zero_receipt.issued",
        object_id=str(zero_receipt.pk),
    )
    assert zero_event.after_data == {
        "cash_amount_rial": 0,
        "card_amount_rial": 0,
        "net_amount_rial": 0,
    }


@pytest.mark.django_db
def test_allocation_cannot_exceed_credit_or_obligation() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=2_000,
        actor=actor,
    )
    receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=3_000,
        actor=actor,
    )

    with pytest.raises(LedgerInputInvalid):
        allocate_patient_credit(
            credit_entry_id=receipt.pk,
            obligation_entry_id=obligation.pk,
            amount_rial=2_001,
            actor=actor,
        )
    assert PatientLedgerAllocation.objects.count() == 0


@pytest.mark.django_db
def test_ledger_source_key_is_idempotency_guard() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=1_000,
        actor=actor,
        source_key="treatment:unique-source",
    )

    with pytest.raises(LedgerDuplicateSource):
        post_patient_entry(
            patient_id=patient.pk,
            entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
            amount_rial=1_000,
            actor=actor,
            source_key="treatment:unique-source",
        )


@pytest.mark.django_db
def test_invalid_amounts_and_entry_types_are_rejected() -> None:
    actor = _actor()
    patient = _patient(actor)
    amounts: tuple[Any, ...] = (0, -1, True, 1.5)
    for amount in amounts:
        with pytest.raises(LedgerInputInvalid):
            post_patient_entry(
                patient_id=patient.pk,
                entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
                amount_rial=amount,
                actor=actor,
            )
    with pytest.raises(LedgerInputInvalid):
        post_patient_entry(
            patient_id=patient.pk,
            entry_type="unsupported",
            amount_rial=1,
            actor=actor,
        )
    assert PatientLedgerEntry.objects.count() == 0


@pytest.mark.django_db
def test_ledger_entries_and_allocations_are_append_only_at_database_level() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=1_000,
        actor=actor,
    )
    receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=500,
        actor=actor,
    )
    allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=250,
        actor=actor,
    )

    with pytest.raises(ValueError, match="append-only"):
        obligation.description = "tampered"
        obligation.save()
    with pytest.raises(ValueError, match="append-only"):
        allocation.delete()

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientLedgerEntry.objects.filter(pk=obligation.pk).update(description="tampered")
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientLedgerAllocation.objects.filter(pk=allocation.pk).delete()


@pytest.mark.django_db
def test_balance_projection_can_be_rebuilt_from_immutable_entries() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=9_000,
        actor=actor,
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        amount_rial=1_500,
        reason="Approved test discount",
        actor=actor,
    )
    account = PatientAccount.objects.get(patient=patient)
    account.balance_rial = 999_999
    account.save(update_fields=("balance_rial",))
    assert rebuild_patient_account_balance(account_id=account.pk) == 7_500


@pytest.mark.django_db
def test_multiple_partial_allocations_from_one_receipt_are_append_only() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=4_000,
        actor=actor,
    )
    receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=3_000,
        actor=actor,
    )
    allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=1_000,
        actor=actor,
        source_key="allocation:partial:1",
    )
    allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=1_500,
        actor=actor,
        source_key="allocation:partial:2",
    )
    assert (
        PatientLedgerAllocation.objects.filter(
            credit_entry=receipt,
            obligation_entry=obligation,
        ).count()
        == 2
    )


@pytest.mark.django_db
def test_discount_cannot_exceed_positive_patient_debt() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=1_000,
        actor=actor,
    )
    with pytest.raises(LedgerInputInvalid):
        post_patient_entry(
            patient_id=patient.pk,
            entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
            amount_rial=1_001,
            reason="Over-debt discount regression",
            actor=actor,
        )
    assert PatientAccount.objects.get(patient=patient).balance_rial == 1_000


@pytest.mark.django_db
def test_one_receipt_can_be_allocated_across_multiple_obligations() -> None:
    actor = _actor()
    patient = _patient(actor)
    first_obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=3_000,
        actor=actor,
        source_key="treatment:split-payment:1",
    )
    second_obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=4_000,
        actor=actor,
        source_key="treatment:split-payment:2",
    )
    receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=6_000,
        actor=actor,
        source_key="payment:split-across-obligations",
    )
    balance_before = PatientAccount.objects.get(patient=patient).balance_rial

    first_allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=first_obligation.pk,
        amount_rial=3_000,
        actor=actor,
        source_key="allocation:split-payment:1",
    )
    second_allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=second_obligation.pk,
        amount_rial=3_000,
        actor=actor,
        source_key="allocation:split-payment:2",
    )

    account = PatientAccount.objects.get(patient=patient)
    assert first_allocation.amount_rial + second_allocation.amount_rial == 6_000
    assert PatientLedgerAllocation.objects.filter(credit_entry=receipt).count() == 2
    assert account.balance_rial == balance_before == 1_000


@pytest.mark.django_db
def test_multiple_receipts_can_be_allocated_to_one_obligation() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=7_000,
        actor=actor,
        source_key="treatment:multiple-payments:1",
    )
    first_receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=2_500,
        actor=actor,
        source_key="payment:multiple-payments:1",
    )
    second_receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=4_500,
        actor=actor,
        source_key="payment:multiple-payments:2",
    )
    balance_before = PatientAccount.objects.get(patient=patient).balance_rial

    first_allocation = allocate_patient_credit(
        credit_entry_id=first_receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=2_500,
        actor=actor,
        source_key="allocation:multiple-payments:1",
    )
    second_allocation = allocate_patient_credit(
        credit_entry_id=second_receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=4_500,
        actor=actor,
        source_key="allocation:multiple-payments:2",
    )

    account = PatientAccount.objects.get(patient=patient)
    assert first_allocation.amount_rial + second_allocation.amount_rial == 7_000
    assert PatientLedgerAllocation.objects.filter(obligation_entry=obligation).count() == 2
    assert account.balance_rial == balance_before == 0
