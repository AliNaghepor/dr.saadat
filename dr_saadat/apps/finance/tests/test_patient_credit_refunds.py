"""Patient-credit refund invariants and regression coverage."""

from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, transaction

from dr_saadat.apps.finance.application.ledger import (
    LedgerDuplicateSource,
    LedgerInputInvalid,
    allocate_patient_credit,
    post_patient_entry,
    refund_patient_credit,
)
from dr_saadat.apps.finance.models import PatientAccount, PatientLedgerEntry
from dr_saadat.apps.identity.models import IdentityProfile
from dr_saadat.apps.patients.models import Patient

User = get_user_model()


def _actor(*, superuser: bool = True) -> Any:
    count = User.objects.count() + 1
    if superuser:
        user = User.objects.create_superuser(
            username=f"finance-refund-{count}",
            email=f"finance-refund-{count}@example.test",
            password="Strong-test-password-123",
        )
    else:
        user = User.objects.create_user(
            username=f"finance-refund-{count}",
            email=f"finance-refund-{count}@example.test",
            password="Strong-test-password-123",
        )
    IdentityProfile.objects.create(user=user)
    return user


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"FIN-REFUND-{count}",
        first_name="Refund",
        last_name=f"Patient {count}",
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_refund_is_rejected_when_patient_is_still_owed_money() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=10_000_000,
        actor=actor,
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=6_000_000,
        actor=actor,
    )

    with pytest.raises(LedgerInputInvalid, match="available positive credit"):
        refund_patient_credit(
            patient_id=patient.pk,
            amount_rial=1,
            reason="No credit exists",
            actor=actor,
        )
    assert PatientAccount.objects.get(patient=patient).balance_rial == 4_000_000


@pytest.mark.django_db
def test_partial_and_full_refunds_are_capped_by_patient_credit() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=10_000_000,
        actor=actor,
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=12_000_000,
        actor=actor,
    )

    partial = refund_patient_credit(
        patient_id=patient.pk,
        amount_rial=1_500_000,
        reason="Approved partial refund",
        actor=actor,
        source_key="refund:partial:1",
    )
    account = PatientAccount.objects.get(patient=patient)
    assert partial.entry_type == PatientLedgerEntry.EntryType.REFUND
    assert partial.balance_delta_rial == 1_500_000
    assert account.balance_rial == -500_000

    full = refund_patient_credit(
        patient_id=patient.pk,
        amount_rial=500_000,
        reason="Approved remaining credit refund",
        actor=actor,
        source_key="refund:remaining:1",
    )
    account.refresh_from_db()
    assert full.amount_rial == 500_000
    assert account.balance_rial == 0


@pytest.mark.django_db
def test_refund_cannot_exceed_credit_after_receipt_allocation() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=10_000_000,
        actor=actor,
    )
    receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=12_000_000,
        actor=actor,
    )
    allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=10_000_000,
        actor=actor,
    )

    with pytest.raises(LedgerInputInvalid, match="available positive credit"):
        refund_patient_credit(
            patient_id=patient.pk,
            amount_rial=2_000_001,
            reason="Exceeds the remaining credit",
            actor=actor,
        )
    refunded = refund_patient_credit(
        patient_id=patient.pk,
        amount_rial=2_000_000,
        reason="Refund only the unallocated overpayment",
        actor=actor,
    )
    assert refunded.amount_rial == 2_000_000
    assert PatientAccount.objects.get(patient=patient).balance_rial == 0


@pytest.mark.django_db
def test_refund_requires_permission_and_reason() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=1_000,
        actor=actor,
    )
    with pytest.raises(LedgerInputInvalid, match="reason"):
        refund_patient_credit(
            patient_id=patient.pk,
            amount_rial=100,
            reason="  ",
            actor=actor,
        )

    unprivileged = _actor(superuser=False)
    with pytest.raises(PermissionDenied):
        refund_patient_credit(
            patient_id=patient.pk,
            amount_rial=100,
            reason="Unauthorized refund",
            actor=unprivileged,
        )
    assert PatientAccount.objects.get(patient=patient).balance_rial == -1_000


@pytest.mark.django_db
def test_refund_source_key_is_idempotent() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=1_000,
        actor=actor,
    )
    refund_patient_credit(
        patient_id=patient.pk,
        amount_rial=400,
        reason="First refund",
        actor=actor,
        source_key="refund:idempotent:1",
    )
    with pytest.raises(LedgerDuplicateSource):
        refund_patient_credit(
            patient_id=patient.pk,
            amount_rial=400,
            reason="Duplicate refund",
            actor=actor,
            source_key="refund:idempotent:1",
        )
    assert PatientAccount.objects.get(patient=patient).balance_rial == -600


@pytest.mark.django_db
def test_database_trigger_rejects_refund_beyond_available_credit() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=1_000,
        actor=actor,
    )
    account = PatientAccount.objects.get(patient=patient)
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientLedgerEntry.objects.create(
                account=account,
                entry_type=PatientLedgerEntry.EntryType.REFUND,
                amount_rial=1_001,
                balance_delta_rial=1_001,
                reason="Invalid direct database refund",
                created_by=actor,
            )


@pytest.mark.django_db
def test_refund_ledger_entry_is_append_only() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=1_000,
        actor=actor,
    )
    refund = refund_patient_credit(
        patient_id=patient.pk,
        amount_rial=500,
        reason="Append-only refund test",
        actor=actor,
    )
    with pytest.raises(ValueError, match="append-only"):
        refund.delete()
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientLedgerEntry.objects.filter(pk=refund.pk).update(description="Tampered")



@pytest.mark.django_db
def test_generic_ledger_posting_cannot_bypass_refund_command() -> None:
    actor = _actor(superuser=False)
    patient = _patient(actor)
    with pytest.raises(LedgerInputInvalid, match="dedicated refund_patient_credit"):
        post_patient_entry(
            patient_id=patient.pk,
            entry_type=PatientLedgerEntry.EntryType.REFUND,
            amount_rial=100,
            actor=actor,
        )


@pytest.mark.django_db
def test_database_trigger_reconciles_prior_refund_before_accepting_another() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=1_000,
        actor=actor,
    )
    account = PatientAccount.objects.get(patient=patient)
    with transaction.atomic():
        PatientLedgerEntry.objects.create(
            account=account,
            entry_type=PatientLedgerEntry.EntryType.REFUND,
            amount_rial=600,
            balance_delta_rial=600,
            reason="First direct refund",
            created_by=actor,
        )
        with pytest.raises(DatabaseError):
            with transaction.atomic():
                PatientLedgerEntry.objects.create(
                    account=account,
                    entry_type=PatientLedgerEntry.EntryType.REFUND,
                    amount_rial=500,
                    balance_delta_rial=500,
                    reason="Excess second direct refund",
                    created_by=actor,
                )
