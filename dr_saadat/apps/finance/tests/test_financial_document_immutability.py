"""Database-level immutability coverage for every posted finance document."""

from datetime import date
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from dr_saadat.apps.finance.application.installments import (
    allocate_installment_payment,
    create_installment_plan,
)
from dr_saadat.apps.finance.application.ledger import (
    allocate_patient_credit,
    issue_patient_zero_receipt,
    post_patient_entry,
)
from dr_saadat.apps.finance.models import (
    PatientInstallment,
    PatientInstallmentPayment,
    PatientInstallmentPlan,
    PatientInstallmentPlanRevision,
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
        username=f"finance-immutability-{count}",
        email=f"finance-immutability-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    return user


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"FIN-IMMUTABLE-{count}",
        first_name="Immutable",
        last_name=f"Financial document {count}",
        created_by=actor,
        updated_by=actor,
    )


@pytest.mark.django_db
def test_every_posted_financial_document_rejects_direct_update_and_delete() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=3_000,
        actor=actor,
        source_key="fin14:obligation",
    )
    receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=1_000,
        actor=actor,
        source_key="fin14:receipt",
    )
    allocation = allocate_patient_credit(
        credit_entry_id=receipt.pk,
        obligation_entry_id=obligation.pk,
        amount_rial=1_000,
        actor=actor,
        source_key="fin14:allocation",
    )
    account = obligation.account
    zero_receipt = issue_patient_zero_receipt(
        account_id=account.pk,
        reason="FIN-14 immutable zero receipt",
        actor=actor,
        source_key="fin14:zero-receipt",
    )
    plan = create_installment_plan(
        obligation_entry_id=obligation.pk,
        installment_count=3,
        due_dates=[date(2027, 1, 1), date(2027, 2, 1), date(2027, 3, 1)],
        actor=actor,
    )
    revision = plan.revisions.get(revision_number=1)
    installment = revision.installments.get(sequence=1)
    installment_payment = allocate_installment_payment(
        installment_id=installment.pk,
        ledger_allocation_id=allocation.pk,
        amount_rial=500,
        actor=actor,
        source_key="fin14:installment-payment",
    )

    immutable_records = (
        (PatientLedgerEntry, obligation.pk),
        (PatientLedgerAllocation, allocation.pk),
        (PatientZeroReceipt, zero_receipt.pk),
        (PatientInstallmentPlan, plan.pk),
        (PatientInstallmentPlanRevision, revision.pk),
        (PatientInstallment, installment.pk),
        (PatientInstallmentPayment, installment_payment.pk),
    )

    for model, record_id in immutable_records:
        with pytest.raises(DatabaseError):
            with transaction.atomic():
                model.objects.filter(pk=record_id).update(created_at=timezone.now())

        with pytest.raises(DatabaseError):
            with transaction.atomic():
                table_name = connection.ops.quote_name(model._meta.db_table)
                primary_key_column = model._meta.pk.column
                assert primary_key_column is not None
                primary_key = connection.ops.quote_name(primary_key_column)
                with connection.cursor() as cursor:
                    cursor.execute(
                        f"DELETE FROM {table_name} WHERE {primary_key} = %s",
                        [record_id],
                    )

        assert model.objects.filter(pk=record_id).exists(), model.__name__
