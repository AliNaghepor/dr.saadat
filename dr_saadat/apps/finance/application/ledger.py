"""Transactional posting and allocation services for patient accounts."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.finance.models import (
    PatientAccount,
    PatientLedgerAllocation,
    PatientLedgerEntry,
    PatientZeroReceipt,
)
from dr_saadat.apps.patients.application.references import patient_exists
from dr_saadat.apps.workdays.application.commands import assert_workday_open


class LedgerInputInvalid(ValueError):
    """A ledger command violates a financial invariant."""


class LedgerDuplicateSource(ValueError):
    """A source event has already been posted to the ledger."""


class LedgerReferenceUnavailable(ValueError):
    """A patient or ledger entry does not exist."""


@transaction.atomic
def refund_patient_credit(
    *,
    patient_id: UUID,
    amount_rial: int,
    reason: str,
    actor: Any,
    source_key: str = "",
    request: Any = None,
) -> PatientLedgerEntry:
    """Refund only the patient's unallocated positive credit; never reverse settled debt."""
    _require_permission(actor, "payments.refund")
    assert_workday_open()
    amount = _positive_rial_amount(amount_rial)
    normalized_reason = reason.strip() if isinstance(reason, str) else ""
    if not normalized_reason:
        raise LedgerInputInvalid("A patient credit refund reason is required.")
    if len(normalized_reason) > 500:
        raise LedgerInputInvalid("A patient credit refund reason cannot exceed 500 characters.")

    if source_key and PatientLedgerEntry.objects.filter(source_key=source_key).exists():
        raise LedgerDuplicateSource("This refund source has already been posted.")

    if not patient_exists(patient_id):
        raise LedgerReferenceUnavailable("The selected patient does not exist.")

    PatientAccount.objects.get_or_create(patient_id=patient_id)
    account = PatientAccount.objects.select_for_update().get(patient_id=patient_id)
    balance_before = account.balance_rial
    if account.balance_rial >= 0 or amount > -account.balance_rial:
        raise LedgerInputInvalid("A refund cannot exceed the patient's available positive credit.")

    try:
        with transaction.atomic():
            entry = PatientLedgerEntry.objects.create(
                account=account,
                entry_type=PatientLedgerEntry.EntryType.REFUND,
                amount_rial=amount,
                balance_delta_rial=amount,
                source_key=source_key,
                description="Patient credit refund",
                reason=normalized_reason,
                metadata={"refund_kind": "patient_credit"},
                created_by=actor,
            )
    except IntegrityError as exc:
        if source_key:
            raise LedgerDuplicateSource("This refund source has already been posted.") from exc
        raise

    account.balance_rial += amount
    account.last_posted_at = timezone.now()
    account.save(update_fields=("balance_rial", "last_posted_at", "updated_at"))
    record_event(
        actor=actor,
        action="finance.patient_ledger.refunded",
        module="finance",
        object_type="patient_ledger_entry",
        object_id=str(entry.pk),
        before_data={"balance_rial": balance_before},
        after_data={
            "entry_type": entry.entry_type,
            "amount_rial": entry.amount_rial,
            "balance_delta_rial": entry.balance_delta_rial,
            "balance_rial": account.balance_rial,
        },
        request=request,
    )
    return entry


def _positive_rial_amount(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise LedgerInputInvalid("Ledger amounts must be positive whole Rial integers.")
    return value


def _require_permission(actor: Any, permission: str) -> None:
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied("An authenticated actor is required.")
    if not actor.has_perm(permission):
        raise PermissionDenied(f"Missing permission: {permission}")


@transaction.atomic
def post_patient_entry(
    *,
    patient_id: UUID,
    entry_type: str,
    amount_rial: int,
    actor: Any,
    source_key: str = "",
    description: str = "",
    reason: str = "",
    metadata: dict[str, Any] | None = None,
    request: Any = None,
) -> PatientLedgerEntry:
    """Append one event and update the patient's balance projection atomically."""
    assert_workday_open()
    amount = _positive_rial_amount(amount_rial)
    try:
        normalized_type = PatientLedgerEntry.EntryType(entry_type)
    except ValueError as exc:
        raise LedgerInputInvalid("Unsupported patient ledger entry type.") from exc

    if normalized_type == PatientLedgerEntry.EntryType.REFUND:
        raise LedgerInputInvalid(
            "Patient credit refunds must use the dedicated refund_patient_credit command."
        )

    normalized_reason = reason.strip() if isinstance(reason, str) else ""
    if normalized_type == PatientLedgerEntry.EntryType.DISCOUNT:
        _require_permission(actor, "finance.apply_patient_discount")
        if not normalized_reason:
            raise LedgerInputInvalid("A discount reason is required.")
    elif reason and not normalized_reason:
        raise LedgerInputInvalid("A supplied ledger reason cannot be blank.")

    if normalized_type == PatientLedgerEntry.EntryType.OBLIGATION:
        delta = amount
    else:
        delta = -amount

    if metadata is not None and not isinstance(metadata, dict):
        raise LedgerInputInvalid("Ledger metadata must be a JSON object.")

    if source_key and PatientLedgerEntry.objects.filter(source_key=source_key).exists():
        raise LedgerDuplicateSource("This source event has already been posted.")

    if not patient_exists(patient_id):
        raise LedgerReferenceUnavailable("The selected patient does not exist.")

    PatientAccount.objects.get_or_create(patient_id=patient_id)
    account = PatientAccount.objects.select_for_update().get(patient_id=patient_id)
    balance_before = account.balance_rial
    if normalized_type == PatientLedgerEntry.EntryType.DISCOUNT and (
        account.balance_rial <= 0 or amount > account.balance_rial
    ):
        raise LedgerInputInvalid(
            "A discount cannot exceed the patient's positive outstanding debt."
        )

    try:
        with transaction.atomic():
            entry = PatientLedgerEntry.objects.create(
                account=account,
                entry_type=normalized_type,
                amount_rial=amount,
                balance_delta_rial=delta,
                source_key=source_key,
                description=description,
                reason=normalized_reason,
                metadata=metadata or {},
                created_by=actor,
            )
    except IntegrityError as exc:
        if source_key:
            raise LedgerDuplicateSource("This source event has already been posted.") from exc
        raise

    account.balance_rial += delta
    account.last_posted_at = timezone.now()
    account.save(update_fields=("balance_rial", "last_posted_at", "updated_at"))
    record_event(
        actor=actor,
        action="finance.patient_ledger.posted",
        module="finance",
        object_type="patient_ledger_entry",
        object_id=str(entry.pk),
        before_data={"balance_rial": balance_before},
        after_data={
            "entry_type": entry.entry_type,
            "amount_rial": entry.amount_rial,
            "balance_delta_rial": entry.balance_delta_rial,
            "balance_rial": account.balance_rial,
        },
        request=request,
    )
    return entry


class ZeroReceiptInputInvalid(ValueError):
    """A zero receipt violates its audit or amount invariants."""


class ZeroReceiptDuplicateSource(ValueError):
    """A zero receipt source event has already been recorded."""


@transaction.atomic
def issue_patient_zero_receipt(
    *,
    account_id: UUID,
    reason: str,
    actor: Any,
    source_key: str = "",
    request: Any = None,
) -> PatientZeroReceipt:
    """Record a reasoned zero-value receipt without creating a ledger credit."""
    _require_permission(actor, "finance.create_zero_receipt")
    assert_workday_open()
    normalized_reason = reason.strip() if isinstance(reason, str) else ""
    if not normalized_reason:
        raise ZeroReceiptInputInvalid("A zero receipt reason is required.")
    if len(normalized_reason) > 500:
        raise ZeroReceiptInputInvalid("A zero receipt reason cannot exceed 500 characters.")
    if source_key and PatientZeroReceipt.objects.filter(source_key=source_key).exists():
        raise ZeroReceiptDuplicateSource("This zero receipt source has already been recorded.")

    account = PatientAccount.objects.select_for_update().filter(pk=account_id).first()
    if account is None:
        raise LedgerReferenceUnavailable("The patient financial account does not exist.")

    try:
        receipt = PatientZeroReceipt.objects.create(
            account=account,
            cash_amount_rial=0,
            card_amount_rial=0,
            net_amount_rial=0,
            reason=normalized_reason,
            source_key=source_key,
            created_by=actor,
        )
    except IntegrityError as exc:
        if source_key:
            raise ZeroReceiptDuplicateSource(
                "This zero receipt source has already been recorded."
            ) from exc
        raise

    record_event(
        actor=actor,
        action="finance.patient_zero_receipt.issued",
        module="finance",
        object_type="patient_zero_receipt",
        object_id=str(receipt.pk),
        after_data={
            "cash_amount_rial": receipt.cash_amount_rial,
            "card_amount_rial": receipt.card_amount_rial,
            "net_amount_rial": receipt.net_amount_rial,
        },
        request=request,
    )
    return receipt


@transaction.atomic
def allocate_patient_credit(
    *,
    credit_entry_id: UUID,
    obligation_entry_id: UUID,
    amount_rial: int,
    actor: Any,
    source_key: str = "",
    request: Any = None,
) -> PatientLedgerAllocation:
    """Allocate an existing patient receipt/credit to an outstanding obligation.

    Allocation is a settlement relationship, not a second balance movement.
    """
    assert_workday_open()
    amount = _positive_rial_amount(amount_rial)
    if source_key and PatientLedgerAllocation.objects.filter(source_key=source_key).exists():
        raise LedgerDuplicateSource("This allocation source has already been recorded.")

    entries = {
        entry.pk: entry
        for entry in PatientLedgerEntry.objects.filter(
            pk__in=(credit_entry_id, obligation_entry_id)
        ).order_by("pk")
    }
    if len(entries) != 2:
        raise LedgerReferenceUnavailable("One or more ledger entries do not exist.")
    credit = entries[credit_entry_id]
    obligation = entries[obligation_entry_id]
    if credit.account_id != obligation.account_id:
        raise LedgerInputInvalid("Ledger allocations must belong to the same patient account.")
    if credit.entry_type not in {
        PatientLedgerEntry.EntryType.RECEIPT,
        PatientLedgerEntry.EntryType.CREDIT,
    }:
        raise LedgerInputInvalid("The source entry must be a receipt or patient credit.")
    if obligation.entry_type != PatientLedgerEntry.EntryType.OBLIGATION:
        raise LedgerInputInvalid("The target entry must be a patient obligation.")

    PatientAccount.objects.select_for_update().get(pk=credit.account_id)
    locked = {
        entry.pk: entry
        for entry in PatientLedgerEntry.objects.select_for_update()
        .filter(pk__in=(credit_entry_id, obligation_entry_id))
        .order_by("pk")
    }
    credit = locked[credit_entry_id]
    obligation = locked[obligation_entry_id]
    allocated_credit = (
        PatientLedgerAllocation.objects.filter(credit_entry=credit).aggregate(
            total=Sum("amount_rial")
        )["total"]
        or 0
    )
    allocated_obligation = (
        PatientLedgerAllocation.objects.filter(obligation_entry=obligation).aggregate(
            total=Sum("amount_rial")
        )["total"]
        or 0
    )
    if amount > credit.amount_rial - allocated_credit:
        raise LedgerInputInvalid("Allocation exceeds the available patient credit.")
    if amount > obligation.amount_rial - allocated_obligation:
        raise LedgerInputInvalid("Allocation exceeds the outstanding obligation.")

    try:
        with transaction.atomic():
            allocation = PatientLedgerAllocation.objects.create(
                credit_entry=credit,
                obligation_entry=obligation,
                amount_rial=amount,
                source_key=source_key,
                allocated_by=actor,
            )
    except IntegrityError as exc:
        if source_key:
            raise LedgerDuplicateSource(
                "This allocation source has already been recorded."
            ) from exc
        raise

    record_event(
        actor=actor,
        action="finance.patient_credit.allocated",
        module="finance",
        object_type="patient_ledger_allocation",
        object_id=str(allocation.pk),
        after_data={
            "credit_entry_id": str(credit.pk),
            "obligation_entry_id": str(obligation.pk),
            "amount_rial": allocation.amount_rial,
        },
        request=request,
    )
    return allocation


@transaction.atomic
def rebuild_patient_account_balance(*, account_id: UUID) -> int:
    """Rebuild the cached signed balance from the immutable ledger."""
    account = PatientAccount.objects.select_for_update().filter(pk=account_id).first()
    if account is None:
        raise LedgerReferenceUnavailable("The patient account does not exist.")
    balance = (
        PatientLedgerEntry.objects.filter(account=account).aggregate(
            total=Sum("balance_delta_rial")
        )["total"]
        or 0
    )
    account.balance_rial = balance
    account.last_posted_at = (
        account.entries.order_by("-created_at").values_list("created_at", flat=True).first()
    )
    account.save(update_fields=("balance_rial", "last_posted_at", "updated_at"))
    return balance
