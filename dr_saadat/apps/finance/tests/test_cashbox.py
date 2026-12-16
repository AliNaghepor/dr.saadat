"""FIN-15 clinic payment channel, cashbox and expense invariants."""

from datetime import UTC, date, datetime
from typing import Any
from unittest.mock import patch

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError, transaction

from dr_saadat.apps.clinic.models import ClinicProfile, Installation
from dr_saadat.apps.finance.application.cashbox import (
    CashboxDuplicateSource,
    CashboxInputInvalid,
    CashboxReferenceUnavailable,
    create_payment_channel,
    deactivate_payment_channel,
    get_cashbox_balance,
    list_cashbox_movements,
    list_clinic_expenses,
    record_cashbox_adjustment,
    record_clinic_expense,
    record_patient_payment,
    reverse_clinic_expense,
)
from dr_saadat.apps.finance.application.ledger import post_patient_entry
from dr_saadat.apps.finance.models import (
    CashboxMovement,
    ClinicExpense,
    ClinicExpenseReversal,
    PatientAccount,
    PatientLedgerEntry,
    PatientPaymentTender,
    PaymentChannel,
)
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role
from dr_saadat.apps.patients.models import Patient

User = get_user_model()


def _actor(*, superuser: bool = True) -> Any:
    count = User.objects.count() + 1
    if superuser:
        user = User.objects.create_superuser(
            username=f"fin15-user-{count}",
            email=f"fin15-user-{count}@example.test",
            password="Strong-test-password-123",
        )
    else:
        user = User.objects.create_user(
            username=f"fin15-user-{count}",
            email=f"fin15-user-{count}@example.test",
            password="Strong-test-password-123",
        )
    IdentityProfile.objects.create(user=user)
    return user


def _patient(actor: Any) -> Patient:
    count = Patient.objects.count() + 1
    return Patient.objects.create(
        file_number=f"{count:08d}",
        alternate_identifier=f"FIN15-PAT-{count}",
        first_name="Cashbox",
        last_name=f"Patient {count}",
        created_by=actor,
        updated_by=actor,
    )


def _terminal(actor: Any, *, name: str = "Main POS") -> PaymentChannel:
    return create_payment_channel(
        name=name,
        channel_type=PaymentChannel.ChannelType.CARD_TERMINAL,
        terminal_identifier=f"POS-{PaymentChannel.objects.count() + 1:03d}",
        actor=actor,
    )


@pytest.mark.django_db
def test_cash_patient_payment_posts_ledger_tender_and_cashbox_inflow_atomically() -> None:
    actor = _actor()
    patient = _patient(actor)

    entry, tender, movement = record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=7_000,
        card_amount_rial=0,
        actor=actor,
        source_key="fin15:patient-payment:cash:1",
    )

    account = PatientAccount.objects.get(patient=patient)
    assert entry.entry_type == PatientLedgerEntry.EntryType.RECEIPT
    assert entry.amount_rial == 7_000
    assert account.balance_rial == -7_000
    assert tender.cash_amount_rial == 7_000
    assert tender.card_amount_rial == 0
    assert tender.payment_channel is None
    assert movement is not None
    assert movement.direction == CashboxMovement.Direction.IN
    assert movement.amount_rial == 7_000
    assert movement.patient_payment_id == tender.pk


@pytest.mark.django_db
def test_card_patient_payment_requires_active_terminal_and_tracking_number() -> None:
    actor = _actor()
    patient = _patient(actor)
    terminal = _terminal(actor)

    entry, tender, movement = record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=2_000,
        card_amount_rial=8_000,
        actor=actor,
        source_key="fin15:patient-payment:card:1",
        payment_channel_id=terminal.pk,
        tracking_number="TRACE-0001",
    )

    assert entry.amount_rial == 10_000
    assert tender.payment_channel_id == terminal.pk
    assert tender.tracking_number == "TRACE-0001"
    assert movement is not None
    assert movement.amount_rial == 2_000
    assert CashboxMovement.objects.filter(movement_type="patient_receipt").count() == 1

    with pytest.raises(CashboxInputInvalid, match="tracking number"):
        record_patient_payment(
            patient_id=patient.pk,
            cash_amount_rial=0,
            card_amount_rial=100,
            actor=actor,
            source_key="fin15:patient-payment:missing-trace",
            payment_channel_id=terminal.pk,
        )


@pytest.mark.django_db
def test_card_only_patient_payment_does_not_inflate_cashbox() -> None:
    actor = _actor()
    patient = _patient(actor)
    terminal = _terminal(actor)

    _, tender, movement = record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=0,
        card_amount_rial=12_000,
        actor=actor,
        source_key="fin15:patient-payment:card-only",
        payment_channel_id=terminal.pk,
        tracking_number="TRACE-CARD-ONLY",
    )

    assert tender.card_amount_rial == 12_000
    assert movement is None
    assert get_cashbox_balance(actor=actor) == {
        "cash_in_rial": 0,
        "cash_out_rial": 0,
        "balance_rial": 0,
    }


@pytest.mark.django_db
def test_patient_payment_rejects_invalid_tender_and_inactive_terminal() -> None:
    actor = _actor()
    patient = _patient(actor)
    terminal = _terminal(actor)
    deactivate_payment_channel(channel_id=terminal.pk, actor=actor)

    with pytest.raises(CashboxReferenceUnavailable):
        record_patient_payment(
            patient_id=patient.pk,
            cash_amount_rial=0,
            card_amount_rial=1_000,
            actor=actor,
            source_key="fin15:patient-payment:inactive",
            payment_channel_id=terminal.pk,
            tracking_number="TRACE-INACTIVE",
        )

    with pytest.raises(CashboxInputInvalid):
        record_patient_payment(
            patient_id=patient.pk,
            cash_amount_rial=0,
            card_amount_rial=0,
            actor=actor,
            source_key="fin15:patient-payment:zero",
        )
    assert PatientLedgerEntry.objects.count() == 0
    assert PatientPaymentTender.objects.count() == 0


@pytest.mark.django_db
def test_patient_payment_source_key_is_idempotent() -> None:
    actor = _actor()
    patient = _patient(actor)
    record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=500,
        card_amount_rial=0,
        actor=actor,
        source_key="fin15:patient-payment:duplicate",
    )
    with pytest.raises(ValueError):
        record_patient_payment(
            patient_id=patient.pk,
            cash_amount_rial=500,
            card_amount_rial=0,
            actor=actor,
            source_key="fin15:patient-payment:duplicate",
        )
    assert PatientLedgerEntry.objects.count() == 1
    assert PatientPaymentTender.objects.count() == 1
    assert CashboxMovement.objects.count() == 1


@pytest.mark.django_db
def test_cash_expense_posts_cash_outflow_and_is_append_only() -> None:
    actor = _actor()
    expense, movement = record_clinic_expense(
        expense_date=date(2026, 12, 2),
        category="Utilities",
        description="Monthly electricity bill",
        amount_rial=25_000,
        payment_method=ClinicExpense.PaymentMethod.CASH,
        actor=actor,
        source_key="fin15:expense:electricity:1",
        payee="Electric company",
    )

    assert expense.amount_rial == 25_000
    assert expense.payment_channel is None
    assert movement is not None
    assert movement.direction == CashboxMovement.Direction.OUT
    assert movement.amount_rial == 25_000
    assert get_cashbox_balance(actor=actor)["balance_rial"] == -25_000

    with pytest.raises(ValueError, match="append-only"):
        expense.description = "Changed"
        expense.save()
    with pytest.raises(ValueError, match="append-only"):
        expense.delete()


@pytest.mark.django_db
def test_card_and_transfer_expenses_require_matching_active_channel() -> None:
    actor = _actor()
    terminal = _terminal(actor)
    bank = create_payment_channel(
        name="Clinic bank account",
        channel_type=PaymentChannel.ChannelType.BANK_ACCOUNT,
        bank_name="Example Bank",
        actor=actor,
    )

    card_expense, cash_movement = record_clinic_expense(
        expense_date=date(2026, 12, 2),
        category="Equipment",
        description="Dental tool purchase",
        amount_rial=90_000,
        payment_method=ClinicExpense.PaymentMethod.CARD,
        payment_channel_id=terminal.pk,
        payment_reference="POS-REF-90",
        actor=actor,
        source_key="fin15:expense:equipment:card",
    )
    transfer_expense, transfer_movement = record_clinic_expense(
        expense_date=date(2026, 12, 2),
        category="Rent",
        description="Clinic monthly rent",
        amount_rial=300_000,
        payment_method=ClinicExpense.PaymentMethod.TRANSFER,
        payment_channel_id=bank.pk,
        payment_reference="BANK-RENT-12",
        actor=actor,
        source_key="fin15:expense:rent:transfer",
    )

    assert card_expense.payment_channel_id == terminal.pk
    assert transfer_expense.payment_channel_id == bank.pk
    assert cash_movement is None
    assert transfer_movement is None
    assert CashboxMovement.objects.count() == 0

    with pytest.raises(CashboxInputInvalid):
        record_clinic_expense(
            expense_date=date(2026, 12, 2),
            category="Equipment",
            description="Wrong channel type",
            amount_rial=1_000,
            payment_method=ClinicExpense.PaymentMethod.CARD,
            payment_channel_id=bank.pk,
            actor=actor,
            source_key="fin15:expense:wrong-channel",
        )


@pytest.mark.django_db
def test_cash_expense_partial_reversal_returns_cash_and_cannot_over_reverse() -> None:
    actor = _actor()
    expense, _ = record_clinic_expense(
        expense_date=date(2026, 12, 1),
        category="Supplies",
        description="Clinic supplies",
        amount_rial=10_000,
        payment_method=ClinicExpense.PaymentMethod.CASH,
        actor=actor,
        source_key="fin15:expense:supplies",
    )

    reversal, movement = reverse_clinic_expense(
        expense_id=expense.pk,
        reversal_date=date(2026, 12, 2),
        amount_rial=3_000,
        reason="Supplier returned part of the purchase",
        actor=actor,
        source_key="fin15:expense:supplies:reversal:1",
    )
    assert reversal.expense_id == expense.pk
    assert movement is not None
    assert movement.direction == CashboxMovement.Direction.IN
    assert movement.amount_rial == 3_000
    assert get_cashbox_balance(actor=actor)["balance_rial"] == -7_000

    with pytest.raises(CashboxInputInvalid, match="cannot exceed"):
        reverse_clinic_expense(
            expense_id=expense.pk,
            reversal_date=date(2026, 12, 3),
            amount_rial=7_001,
            reason="Attempt to reverse more than the remaining amount",
            actor=actor,
            source_key="fin15:expense:supplies:reversal:too-much",
        )
    assert ClinicExpenseReversal.objects.filter(expense=expense).count() == 1


@pytest.mark.django_db
def test_non_cash_expense_reversal_does_not_change_cashbox() -> None:
    actor = _actor()
    terminal = _terminal(actor)
    expense, _ = record_clinic_expense(
        expense_date=date(2026, 12, 1),
        category="Equipment",
        description="Card-paid clinic equipment",
        amount_rial=5_000,
        payment_method=ClinicExpense.PaymentMethod.CARD,
        payment_channel_id=terminal.pk,
        actor=actor,
        source_key="fin15:expense:card:reversal",
    )

    reversal, movement = reverse_clinic_expense(
        expense_id=expense.pk,
        reversal_date=date(2026, 12, 2),
        amount_rial=5_000,
        reason="Full card refund received",
        actor=actor,
        source_key="fin15:expense:card:reversal:full",
    )
    assert reversal.amount_rial == 5_000
    assert movement is None
    assert get_cashbox_balance(actor=actor)["balance_rial"] == 0


@pytest.mark.django_db
def test_cashbox_opening_balance_adjustments_and_current_balance() -> None:
    actor = _actor()
    opening = record_cashbox_adjustment(
        direction=CashboxMovement.Direction.IN,
        amount_rial=100_000,
        reason="Opening cash float",
        source_key="fin15:cashbox:opening:1",
        actor=actor,
        opening_balance=True,
    )
    expense, _ = record_clinic_expense(
        expense_date=date(2026, 12, 2),
        category="Cleaning",
        description="Cleaning supplies",
        amount_rial=20_000,
        payment_method=ClinicExpense.PaymentMethod.CASH,
        actor=actor,
        source_key="fin15:expense:cleaning",
    )
    record_cashbox_adjustment(
        direction=CashboxMovement.Direction.OUT,
        amount_rial=5_000,
        reason="Documented cash correction",
        source_key="fin15:cashbox:adjustment:1",
        actor=actor,
    )

    with pytest.raises(CashboxInputInvalid, match="must be an inflow"):
        record_cashbox_adjustment(
            direction=CashboxMovement.Direction.OUT,
            amount_rial=1_000,
            reason="Invalid opening balance direction",
            source_key="fin15:cashbox:opening:invalid",
            actor=actor,
            opening_balance=True,
        )

    assert opening.movement_type == CashboxMovement.MovementType.OPENING_BALANCE
    assert expense.amount_rial == 20_000
    assert get_cashbox_balance(actor=actor) == {
        "cash_in_rial": 100_000,
        "cash_out_rial": 25_000,
        "balance_rial": 75_000,
    }


@pytest.mark.django_db
def test_expense_register_filters_and_returns_reversal_adjusted_amounts() -> None:
    actor = _actor()
    expense, _ = record_clinic_expense(
        expense_date=date(2026, 12, 2),
        category="Maintenance",
        description="Dental chair maintenance",
        amount_rial=40_000,
        payment_method=ClinicExpense.PaymentMethod.CASH,
        actor=actor,
        source_key="fin15:expense:maintenance",
    )
    reverse_clinic_expense(
        expense_id=expense.pk,
        reversal_date=date(2026, 12, 3),
        amount_rial=10_000,
        reason="Partial supplier refund",
        actor=actor,
        source_key="fin15:expense:maintenance:reversal",
    )

    result = list_clinic_expenses(
        actor=actor,
        date_from=date(2026, 12, 1),
        date_to=date(2026, 12, 3),
        category="Maintenance",
    )
    assert result["total_count"] == 1
    assert result["page_gross_amount_rial"] == 40_000
    assert result["page_reversed_amount_rial"] == 10_000
    assert result["page_net_amount_rial"] == 30_000
    assert result["entries"][0]["net_amount_rial"] == 30_000


@pytest.mark.django_db
def test_database_rejects_direct_mutation_of_expenses_and_cashbox_movements() -> None:
    actor = _actor()
    expense, movement = record_clinic_expense(
        expense_date=date(2026, 12, 2),
        category="Office",
        description="Office supplies",
        amount_rial=2_000,
        payment_method=ClinicExpense.PaymentMethod.CASH,
        actor=actor,
        source_key="fin15:expense:immutable",
    )
    assert movement is not None

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            ClinicExpense.objects.filter(pk=expense.pk).update(description="Tampered")
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            CashboxMovement.objects.filter(pk=movement.pk).delete()


@pytest.mark.django_db
def test_database_rejects_direct_tender_amount_mismatch() -> None:
    actor = _actor()
    patient = _patient(actor)
    entry, _, _ = record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=1_000,
        card_amount_rial=0,
        actor=actor,
        source_key="fin15:tender:trigger",
    )
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientPaymentTender.objects.create(
                ledger_entry=entry,
                cash_amount_rial=999,
                card_amount_rial=0,
                created_by=actor,
            )


@pytest.mark.django_db
def test_unprivileged_user_cannot_create_channels_or_expenses() -> None:
    actor = _actor(superuser=False)

    with pytest.raises(PermissionDenied):
        create_payment_channel(
            name="Unauthorized terminal",
            channel_type=PaymentChannel.ChannelType.CARD_TERMINAL,
            actor=actor,
        )
    with pytest.raises(PermissionDenied):
        record_clinic_expense(
            expense_date=date(2026, 12, 2),
            category="Office",
            description="Unauthorized expense",
            amount_rial=1_000,
            payment_method=ClinicExpense.PaymentMethod.CASH,
            actor=actor,
            source_key="fin15:expense:unauthorized",
        )
    assert PaymentChannel.objects.count() == 0
    assert ClinicExpense.objects.count() == 0


@pytest.mark.django_db
def test_expense_source_key_is_idempotent_and_money_is_bounded_to_bigint() -> None:
    actor = _actor()
    record_clinic_expense(
        expense_date=date(2026, 12, 2),
        category="Office",
        description="Office supplies",
        amount_rial=5_000,
        payment_method=ClinicExpense.PaymentMethod.CASH,
        actor=actor,
        source_key="fin15:expense:idempotent",
    )
    with pytest.raises(ValueError):
        record_clinic_expense(
            expense_date=date(2026, 12, 2),
            category="Office",
            description="Office supplies",
            amount_rial=5_000,
            payment_method=ClinicExpense.PaymentMethod.CASH,
            actor=actor,
            source_key="fin15:expense:idempotent",
        )

    with pytest.raises(CashboxInputInvalid, match="positive whole Rial"):
        record_clinic_expense(
            expense_date=date(2026, 12, 2),
            category="Office",
            description="Office supplies",
            amount_rial=9_223_372_036_854_775_808,
            payment_method=ClinicExpense.PaymentMethod.CASH,
            actor=actor,
            source_key="fin15:expense:overflow",
        )
    with pytest.raises(CashboxInputInvalid, match="positive whole Rial"):
        record_clinic_expense(
            expense_date=date(2026, 12, 2),
            category="Office",
            description="Office supplies",
            amount_rial=True,
            payment_method=ClinicExpense.PaymentMethod.CASH,
            actor=actor,
            source_key="fin15:expense:boolean",
        )
    assert ClinicExpense.objects.count() == 1


@pytest.mark.django_db
def test_used_payment_channel_identity_cannot_be_rewritten_or_deleted() -> None:
    actor = _actor()
    patient = _patient(actor)
    terminal = _terminal(actor)
    record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=0,
        card_amount_rial=2_000,
        actor=actor,
        source_key="fin15:channel:referenced",
        payment_channel_id=terminal.pk,
        tracking_number="TRACE-CHANNEL",
    )

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PaymentChannel.objects.filter(pk=terminal.pk).update(name="Replaced terminal")
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PaymentChannel.objects.filter(pk=terminal.pk).delete()

    deactivated = deactivate_payment_channel(channel_id=terminal.pk, actor=actor)
    assert deactivated.is_active is False
    tender = PatientPaymentTender.objects.get(ledger_entry__source_key="fin15:channel:referenced")
    assert tender.payment_channel_id == terminal.pk


@pytest.mark.django_db
def test_database_trigger_prevents_direct_expense_over_reversal() -> None:
    actor = _actor()
    expense, _ = record_clinic_expense(
        expense_date=date(2026, 12, 1),
        category="Maintenance",
        description="Chair maintenance",
        amount_rial=1_000,
        payment_method=ClinicExpense.PaymentMethod.CASH,
        actor=actor,
        source_key="fin15:expense:db-reversal",
    )
    reversal, _ = reverse_clinic_expense(
        expense_id=expense.pk,
        reversal_date=date(2026, 12, 2),
        amount_rial=700,
        reason="First partial refund",
        actor=actor,
        source_key="fin15:expense:db-reversal:1",
    )

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            ClinicExpenseReversal.objects.create(
                expense=expense,
                reversal_date=date(2026, 12, 3),
                amount_rial=301,
                reason="Direct over-reversal",
                source_key="fin15:expense:db-reversal:direct",
                created_by=actor,
            )

    with pytest.raises(ValueError, match="append-only"):
        reversal.delete()
    assert ClinicExpenseReversal.objects.filter(expense=expense).count() == 1


@pytest.mark.django_db
def test_expense_reversal_requires_manager_role_even_if_permission_is_granted() -> None:
    owner = _actor()
    expense, _ = record_clinic_expense(
        expense_date=date(2026, 12, 1),
        category="Office",
        description="Office furniture",
        amount_rial=5_000,
        payment_method=ClinicExpense.PaymentMethod.CASH,
        actor=owner,
        source_key="fin15:expense:manager-only",
    )
    ordinary_actor = _actor(superuser=False)
    role = Role.objects.create(code="fin15_non_manager", name="Non-manager role")
    role.permissions.add(PermissionCode.objects.get(code="finance.expense.reverse"))
    ordinary_actor.identity_profile.roles.add(role)

    with pytest.raises(PermissionDenied, match="manager role"):
        reverse_clinic_expense(
            expense_id=expense.pk,
            reversal_date=date(2026, 12, 2),
            amount_rial=1_000,
            reason="Unauthorized reversal",
            actor=ordinary_actor,
            source_key="fin15:expense:manager-only:reversal",
        )
    assert ClinicExpenseReversal.objects.filter(expense=expense).count() == 0

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            ClinicExpenseReversal.objects.create(
                expense=expense,
                reversal_date=date(2026, 12, 2),
                amount_rial=1_000,
                reason="Direct SQL-style unauthorized reversal",
                source_key="fin15:expense:manager-only:direct-db",
                created_by=ordinary_actor,
            )
    assert ClinicExpenseReversal.objects.filter(expense=expense).count() == 0


@pytest.mark.django_db
def test_locked_superuser_cannot_reverse_clinic_expense() -> None:
    actor = _actor()
    expense, _ = record_clinic_expense(
        expense_date=date(2026, 12, 1),
        category="Office",
        description="Office furniture",
        amount_rial=5_000,
        payment_method=ClinicExpense.PaymentMethod.CASH,
        actor=actor,
        source_key="fin15:expense:locked-superuser",
    )
    actor.identity_profile.lock_account()

    with pytest.raises(PermissionDenied, match="unlocked actor"):
        reverse_clinic_expense(
            expense_id=expense.pk,
            reversal_date=date(2026, 12, 2),
            amount_rial=1_000,
            reason="Locked superuser reversal",
            actor=actor,
            source_key="fin15:expense:locked-superuser:reversal",
        )
    assert ClinicExpenseReversal.objects.filter(expense=expense).count() == 0

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            ClinicExpenseReversal.objects.create(
                expense=expense,
                reversal_date=date(2026, 12, 2),
                amount_rial=1_000,
                reason="Direct locked-superuser reversal",
                source_key="fin15:expense:locked-superuser:direct-db",
                created_by=actor,
            )
    assert ClinicExpenseReversal.objects.filter(expense=expense).count() == 0


@pytest.mark.django_db
def test_bank_transfer_patient_payment_targets_bank_account_without_cash_inflow() -> None:
    actor = _actor()
    patient = _patient(actor)
    bank = create_payment_channel(
        name="Patient transfer account",
        channel_type=PaymentChannel.ChannelType.BANK_ACCOUNT,
        bank_name="Example Bank",
        actor=actor,
    )

    entry, tender, movement = record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=0,
        card_amount_rial=0,
        transfer_amount_rial=125_000,
        actor=actor,
        source_key="fin04:patient-payment:transfer",
        bank_account_channel_id=bank.pk,
        payment_reference="BANK-TRANSFER-125",
    )

    assert entry.amount_rial == 125_000
    assert tender.transfer_amount_rial == 125_000
    assert tender.bank_account_id == bank.pk
    assert tender.payment_reference == "BANK-TRANSFER-125"
    assert movement is None
    assert get_cashbox_balance(actor=actor)["balance_rial"] == 0

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PaymentChannel.objects.filter(pk=bank.pk).update(bank_name="Changed bank")
    deactivate_payment_channel(channel_id=bank.pk, actor=actor)
    with pytest.raises(CashboxReferenceUnavailable):
        record_patient_payment(
            patient_id=patient.pk,
            cash_amount_rial=0,
            card_amount_rial=0,
            transfer_amount_rial=1_000,
            actor=actor,
            source_key="fin04:patient-payment:inactive-bank",
            bank_account_channel_id=bank.pk,
            payment_reference="INACTIVE-BANK-REF",
        )


@pytest.mark.django_db
def test_bank_transfer_reference_is_unique_per_destination_account() -> None:
    actor = _actor()
    first_patient = _patient(actor)
    second_patient = _patient(actor)
    bank = create_payment_channel(
        name="Unique transfer reference bank",
        channel_type=PaymentChannel.ChannelType.BANK_ACCOUNT,
        bank_name="Example Bank",
        actor=actor,
    )

    record_patient_payment(
        patient_id=first_patient.pk,
        cash_amount_rial=0,
        card_amount_rial=0,
        transfer_amount_rial=5_000,
        actor=actor,
        source_key="fin15:patient-transfer:unique-reference:first",
        bank_account_channel_id=bank.pk,
        payment_reference="BANK-UNIQUE-REF-001",
    )

    with pytest.raises(CashboxDuplicateSource, match="reference"):
        record_patient_payment(
            patient_id=second_patient.pk,
            cash_amount_rial=0,
            card_amount_rial=0,
            transfer_amount_rial=7_000,
            actor=actor,
            source_key="fin15:patient-transfer:unique-reference:second",
            bank_account_channel_id=bank.pk,
            payment_reference="BANK-UNIQUE-REF-001",
        )

    assert PatientLedgerEntry.objects.count() == 1
    assert PatientPaymentTender.objects.count() == 1

    second_receipt = post_patient_entry(
        patient_id=second_patient.pk,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=7_000,
        actor=actor,
        source_key="fin15:patient-transfer:unique-reference:direct-ledger",
    )
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            PatientPaymentTender.objects.create(
                ledger_entry=second_receipt,
                cash_amount_rial=0,
                card_amount_rial=0,
                transfer_amount_rial=7_000,
                bank_account=bank,
                payment_reference="BANK-UNIQUE-REF-001",
                created_by=actor,
            )
    assert PatientPaymentTender.objects.count() == 1


@pytest.mark.django_db
def test_mixed_cash_card_and_transfer_tender_matches_one_receipt() -> None:
    actor = _actor()
    patient = _patient(actor)
    terminal = _terminal(actor)
    bank = create_payment_channel(
        name="Mixed payment bank",
        channel_type=PaymentChannel.ChannelType.BANK_ACCOUNT,
        bank_name="Example Bank",
        actor=actor,
    )

    entry, tender, movement = record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=1_000,
        card_amount_rial=2_000,
        transfer_amount_rial=3_000,
        actor=actor,
        source_key="fin04:patient-payment:mixed",
        payment_channel_id=terminal.pk,
        tracking_number="MIXED-CARD-TRACE",
        bank_account_channel_id=bank.pk,
        payment_reference="MIXED-BANK-REF",
    )

    assert entry.amount_rial == 6_000
    assert (
        tender.cash_amount_rial + tender.card_amount_rial + tender.transfer_amount_rial
        == entry.amount_rial
    )
    assert tender.payment_channel_id == terminal.pk
    assert tender.bank_account_id == bank.pk
    assert movement is not None
    assert movement.amount_rial == 1_000


@pytest.mark.django_db
def test_cash_receipt_correction_is_atomic_and_preserves_original() -> None:
    from dr_saadat.apps.finance.application.cashbox import (
        active_patient_payment_tenders,
        correct_cash_patient_payment,
    )

    actor = _actor()
    patient = _patient(actor)
    original, _, _ = record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=7000,
        card_amount_rial=0,
        actor=actor,
        source_key="cash-correction-original",
    )
    corrected = correct_cash_patient_payment(
        ledger_entry_id=original.pk,
        replacement_amount_rial=3000,
        reason="Incorrect receipt amount",
        actor=actor,
    )
    assert corrected["replacement_entry_id"]
    assert PatientAccount.objects.get(patient=patient).balance_rial == -3000
    assert get_cashbox_balance(actor=actor)["balance_rial"] == 3000
    assert PatientLedgerEntry.objects.filter(pk=original.pk).exists()
    assert not active_patient_payment_tenders().filter(ledger_entry_id=original.pk).exists()
    assert (
        active_patient_payment_tenders()
        .filter(ledger_entry_id=corrected["replacement_entry_id"])
        .exists()
    )

    with pytest.raises(CashboxDuplicateSource):
        correct_cash_patient_payment(
            ledger_entry_id=original.pk,
            replacement_amount_rial=0,
            reason="Duplicate correction",
            actor=actor,
        )
    from uuid import UUID

    replacement_id = UUID(corrected["replacement_entry_id"])
    correct_cash_patient_payment(
        ledger_entry_id=replacement_id,
        replacement_amount_rial=0,
        reason="Incorrect receipt",
        actor=actor,
    )
    assert PatientAccount.objects.get(patient=patient).balance_rial == 0
    assert get_cashbox_balance(actor=actor)["balance_rial"] == 0
    assert not active_patient_payment_tenders().exists()


@pytest.mark.django_db
def test_cash_receipt_correction_requires_manager() -> None:
    from dr_saadat.apps.finance.application.cashbox import correct_cash_patient_payment

    actor = _actor()
    patient = _patient(actor)
    original, _, _ = record_patient_payment(
        patient_id=patient.pk,
        cash_amount_rial=7000,
        card_amount_rial=0,
        actor=actor,
        source_key="cash-correction-forbidden",
    )
    with pytest.raises(PermissionDenied):
        correct_cash_patient_payment(
            ledger_entry_id=original.pk,
            replacement_amount_rial=0,
            reason="Unauthorized correction",
            actor=_actor(superuser=False),
        )
    assert PatientAccount.objects.get(patient=patient).balance_rial == -7000


@pytest.mark.django_db
def test_cashbox_movement_date_filter_uses_clinic_local_date() -> None:
    actor = _actor()
    patient = _patient(actor)
    installation = Installation.objects.create()
    ClinicProfile.objects.create(
        installation=installation,
        name="Berlin cashbox clinic",
        timezone="Europe/Berlin",
    )

    with patch(
        "dr_saadat.apps.finance.application.cashbox.assert_workday_open",
        return_value=None,
    ):
        with patch(
            "django.utils.timezone.now",
            return_value=datetime(2026, 12, 5, 22, 30, tzinfo=UTC),
        ):
            record_patient_payment(
                patient_id=patient.pk,
                cash_amount_rial=1_000,
                card_amount_rial=0,
                actor=actor,
                source_key="cashbox:clinic-date:included",
            )
        with patch(
            "django.utils.timezone.now",
            return_value=datetime(2026, 12, 5, 23, 30, tzinfo=UTC),
        ):
            record_patient_payment(
                patient_id=patient.pk,
                cash_amount_rial=2_000,
                card_amount_rial=0,
                actor=actor,
                source_key="cashbox:clinic-date:excluded",
            )

    result = list_cashbox_movements(
        actor=actor,
        date_from=date(2026, 12, 5),
        date_to=date(2026, 12, 5),
    )

    assert result["total_count"] == 1
    assert len(result["entries"]) == 1
    assert result["entries"][0].amount_rial == 1_000
