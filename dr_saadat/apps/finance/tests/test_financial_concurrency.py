"""PostgreSQL concurrency regressions for discounts, payments and expense reversals."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from threading import Barrier
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.db import close_old_connections

from dr_saadat.apps.audit.models.event import AuditEvent
from dr_saadat.apps.finance.application.cashbox import (
    CashboxInputInvalid,
    record_clinic_expense,
    record_patient_payment,
    reverse_clinic_expense,
)
from dr_saadat.apps.finance.application.ledger import (
    LedgerInputInvalid,
    allocate_patient_credit,
    post_patient_entry,
)
from dr_saadat.apps.finance.models import (
    CashboxMovement,
    ClinicExpense,
    ClinicExpenseReversal,
    PatientAccount,
    PatientLedgerAllocation,
    PatientLedgerEntry,
    PatientPaymentTender,
)
from dr_saadat.apps.identity.models import IdentityProfile
from dr_saadat.apps.patients.models import Patient

User = get_user_model()


def _actor() -> Any:
    count = User.objects.count() + 1
    user = User.objects.create_superuser(
        username=f"finance-concurrency-{count}",
        email=f"finance-concurrency-{count}@example.test",
        password="Strong-test-password-123",
    )
    IdentityProfile.objects.create(user=user)
    return user


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"FIN-CONCURRENCY-{count}",
        first_name="Concurrent",
        last_name=f"Financial patient {count}",
        created_by=actor,
        updated_by=actor,
    )


def _parallel_call(barrier: Barrier, actor_id: int, operation: Any) -> str:
    close_old_connections()
    try:
        actor = User.objects.get(pk=actor_id)
        barrier.wait(timeout=15)
        operation(actor)
        return "posted"
    except LedgerInputInvalid:
        return "rejected"
    except CashboxInputInvalid:
        return "rejected"
    finally:
        close_old_connections()


@pytest.mark.django_db(transaction=True)
def test_concurrent_discounts_cannot_exceed_positive_patient_debt() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=1_000,
        actor=actor,
        source_key="fin17:discount-obligation",
    )
    barrier = Barrier(2)

    def discount(source_key: str) -> Any:
        return lambda user: post_patient_entry(
            patient_id=patient.pk,
            entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
            amount_rial=700,
            reason="Concurrent approved discount",
            actor=user,
            source_key=source_key,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda source: _parallel_call(barrier, actor.pk, discount(source)),
                ("fin17:discount-a", "fin17:discount-b"),
            )
        )

    assert sorted(results) == ["posted", "rejected"]
    account = PatientAccount.objects.get(patient=patient)
    assert account.balance_rial == 300
    assert (
        PatientLedgerEntry.objects.filter(
            account=account,
            entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        ).count()
        == 1
    )


@pytest.mark.django_db(transaction=True)
def test_concurrent_discount_and_patient_payment_serialize_on_account_balance() -> None:
    actor = _actor()
    patient = _patient(actor)
    post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=1_000,
        actor=actor,
        source_key="fin17:discount-payment-obligation",
    )
    barrier = Barrier(2)

    def discount(user: Any) -> Any:
        return post_patient_entry(
            patient_id=patient.pk,
            entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
            amount_rial=700,
            reason="Concurrent patient discount",
            actor=user,
            source_key="fin17:discount-payment-discount",
        )

    def payment(user: Any) -> Any:
        return record_patient_payment(
            patient_id=patient.pk,
            cash_amount_rial=500,
            card_amount_rial=0,
            actor=user,
            source_key="fin17:discount-payment-receipt",
        )

    operations = (discount, payment)
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda operation: _parallel_call(barrier, actor.pk, operation),
                operations,
            )
        )

    assert results[1] == "posted"
    assert results[0] in {"posted", "rejected"}
    account = PatientAccount.objects.get(patient=patient)
    discount_entry = PatientLedgerEntry.objects.filter(
        source_key="fin17:discount-payment-discount"
    ).first()
    payment_entry = PatientLedgerEntry.objects.get(source_key="fin17:discount-payment-receipt")
    discount_amount = discount_entry.amount_rial if discount_entry is not None else 0
    assert discount_amount in {0, 700}
    assert payment_entry.amount_rial == 500
    assert payment_entry.payment_tender.cash_amount_rial == 500
    assert CashboxMovement.objects.filter(patient_payment=payment_entry.payment_tender).count() == 1

    ledger_balance = sum(
        PatientLedgerEntry.objects.filter(account=account).values_list(
            "balance_delta_rial",
            flat=True,
        )
    )
    assert account.balance_rial == ledger_balance == 500 - discount_amount


@pytest.mark.django_db(transaction=True)
def test_concurrent_payment_allocations_cannot_settle_one_obligation_twice() -> None:
    actor = _actor()
    patient = _patient(actor)
    obligation = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=1_000,
        actor=actor,
        source_key="fin17:allocation-obligation",
    )
    first_receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=700,
        actor=actor,
        source_key="fin17:allocation-receipt-a",
    )
    second_receipt = post_patient_entry(
        patient_id=patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=700,
        actor=actor,
        source_key="fin17:allocation-receipt-b",
    )
    barrier = Barrier(2)

    def allocation(receipt_id: Any, source_key: str) -> Any:
        return lambda user: allocate_patient_credit(
            credit_entry_id=receipt_id,
            obligation_entry_id=obligation.pk,
            amount_rial=700,
            actor=user,
            source_key=source_key,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda args: _parallel_call(barrier, actor.pk, allocation(*args)),
                (
                    (first_receipt.pk, "fin17:allocation-a"),
                    (second_receipt.pk, "fin17:allocation-b"),
                ),
            )
        )

    assert sorted(results) == ["posted", "rejected"]
    allocations = PatientLedgerAllocation.objects.filter(obligation_entry=obligation)
    assert allocations.count() == 1
    assert sum(item.amount_rial for item in allocations) == 700
    assert PatientAccount.objects.get(patient=patient).balance_rial == -400


@pytest.mark.django_db(transaction=True)
def test_concurrent_expense_reversals_cannot_exceed_original_cash_expense() -> None:
    actor = _actor()
    expense, _ = record_clinic_expense(
        expense_date=date(2026, 12, 1),
        category="Maintenance",
        description="Concurrent reversal fixture",
        amount_rial=1_000,
        payment_method=ClinicExpense.PaymentMethod.CASH,
        actor=actor,
        source_key="fin17:expense-reversal:original",
    )
    barrier = Barrier(2)

    def reversal(source_key: str) -> Any:
        return lambda user: reverse_clinic_expense(
            expense_id=expense.pk,
            reversal_date=date(2026, 12, 2),
            amount_rial=700,
            reason="Concurrent partial refund",
            actor=user,
            source_key=source_key,
        )

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(
            executor.map(
                lambda source: _parallel_call(barrier, actor.pk, reversal(source)),
                ("fin17:expense-reversal:a", "fin17:expense-reversal:b"),
            )
        )

    assert sorted(results) == ["posted", "rejected"]
    reversals = ClinicExpenseReversal.objects.filter(expense=expense)
    assert reversals.count() == 1
    assert reversals.get().amount_rial == 700
    assert (
        CashboxMovement.objects.filter(
            movement_type=CashboxMovement.MovementType.EXPENSE_REVERSAL,
            expense_reversal__expense=expense,
        ).count()
        == 1
    )


@pytest.mark.django_db
def test_patient_payment_rolls_back_ledger_tender_account_and_audit_when_cashbox_write_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    actor = _actor()
    patient = _patient(actor)
    source_key = "fin17:payment-rollback:cashbox-failure"
    initial_ledger_count = PatientLedgerEntry.objects.count()
    initial_tender_count = PatientPaymentTender.objects.count()
    initial_cashbox_count = CashboxMovement.objects.count()
    initial_audit_count = AuditEvent.objects.filter(
        module="finance",
        action="patient_payment.recorded",
    ).count()

    cashbox_manager = CashboxMovement.objects

    def fail_cashbox_write(*args: object, **kwargs: object) -> CashboxMovement:
        raise RuntimeError("injected failure while writing patient cashbox movement")

    monkeypatch.setattr(cashbox_manager, "create", fail_cashbox_write)

    with pytest.raises(RuntimeError, match="injected failure"):
        record_patient_payment(
            patient_id=patient.pk,
            cash_amount_rial=250_000,
            card_amount_rial=0,
            actor=actor,
            source_key=source_key,
            description="Rollback acceptance test payment",
        )

    assert PatientLedgerEntry.objects.count() == initial_ledger_count
    assert PatientPaymentTender.objects.count() == initial_tender_count
    assert CashboxMovement.objects.count() == initial_cashbox_count
    assert not PatientLedgerEntry.objects.filter(source_key=source_key).exists()
    assert not PatientAccount.objects.filter(patient=patient).exists()
    assert (
        AuditEvent.objects.filter(
            module="finance",
            action="patient_payment.recorded",
        ).count()
        == initial_audit_count
    )
