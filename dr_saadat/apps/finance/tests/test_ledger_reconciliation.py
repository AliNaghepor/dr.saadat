"""Reconciliation checks for the authoritative ledger and account projection."""

from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.db.models import Sum

from dr_saadat.apps.finance.application.reports import get_payment_breakdown_report
from dr_saadat.apps.finance.application.ledger import (
    allocate_patient_credit,
    issue_patient_zero_receipt,
    post_patient_entry,
    rebuild_patient_account_balance,
    refund_patient_credit,
)
from dr_saadat.apps.finance.models import PatientAccount, PatientLedgerEntry
from dr_saadat.apps.identity.models import IdentityProfile
from dr_saadat.apps.patients.models import Patient

User = get_user_model()


def _actor() -> Any:
    count = User.objects.count() + 1
    user = User.objects.create_superuser(
        username=f"finance-reconcile-{count}",
        email=f"finance-reconcile-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    return user


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"FIN-RECONCILE-{count}",
        first_name="Reconciliation",
        last_name=f"Patient {count}",
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_ledger_is_authoritative_and_projection_rebuild_excludes_allocations_and_zero_receipts() -> (
    None
):
    actor = _actor()
    patient = _patient(actor)
    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=2_000,
        actor=actor,
        source_key="fin18:obligation",
    )
    receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=1_000,
        actor=actor,
        source_key="fin18:receipt",
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        amount_rial=200,
        reason="Approved reconciliation discount",
        actor=actor,
        source_key="fin18:discount",
    )
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.CREDIT,
        amount_rial=1_000,
        actor=actor,
        source_key="fin18:credit",
    )
    refund_patient_credit(
        patient_id=patient.pk,
        amount_rial=100,
        reason="Reconciliation refund",
        actor=actor,
        source_key="fin18:refund",
    )
    account = PatientAccount.objects.get(patient=patient)
    entry_count_before = PatientLedgerEntry.objects.filter(account=account).count()
    balance_before = account.balance_rial
    assert balance_before == -100

    allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=500,
        actor=actor,
        source_key="fin18:allocation",
    )
    issue_patient_zero_receipt(
        account_id=account.pk,
        reason="Reconciliation zero receipt",
        actor=actor,
        source_key="fin18:zero-receipt",
    )

    account.refresh_from_db()
    ledger_total = (
        PatientLedgerEntry.objects.filter(account=account).aggregate(
            total=Sum("balance_delta_rial")
        )["total"]
        or 0
    )
    assert ledger_total == account.balance_rial == -100
    assert PatientLedgerEntry.objects.filter(account=account).count() == entry_count_before
    assert account.balance_rial == balance_before

    account.balance_rial = 9_999
    account.save(update_fields=("balance_rial",))
    rebuilt = rebuild_patient_account_balance(account_id=account.pk)

    account.refresh_from_db()
    assert rebuilt == ledger_total
    assert account.balance_rial == ledger_total == -100

    report = get_payment_breakdown_report(actor=actor)
    assert report["patient_receipts"]["unclassified_count"] == 1
    assert report["patient_receipts"]["unclassified_amount_rial"] == 1_000
    assert report["patient_receipts"]["total_amount_rial"] == 1_000
    assert report["discounts"]["ledger_amount_rial"] == 200
    assert report["discounts"]["total_amount_rial"] == 200
