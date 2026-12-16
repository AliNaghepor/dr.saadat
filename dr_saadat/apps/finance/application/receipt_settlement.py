"""Atomic settlement of ordinary debt with tender, discount and an optional zero receipt."""

from hashlib import sha256
from typing import Any

from django.core.exceptions import PermissionDenied
from django.db import transaction

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.finance.application.cashbox import MAX_RIAL, record_patient_payment
from dr_saadat.apps.finance.application.ledger import (
    LedgerDuplicateSource,
    LedgerInputInvalid,
    LedgerReferenceUnavailable,
    issue_patient_zero_receipt,
    post_patient_entry,
)
from dr_saadat.apps.finance.application.patient_summary import patient_summary
from dr_saadat.apps.finance.models import (
    CashboxMovement,
    PatientAccount,
    PatientLedgerEntry,
    PatientPaymentTender,
)
from dr_saadat.apps.patients.models import Patient


@transaction.atomic
def record_patient_receipt(
    *,
    discount_amount_rial: int = 0,
    discount_reason: str = "",
    **payment: Any,
) -> dict[str, Any]:
    """Post the combined operation or roll back its tender, audit and discount together."""
    entry: PatientLedgerEntry | None
    tender: PatientPaymentTender | None
    movement: CashboxMovement | None
    account: PatientAccount | None
    if discount_amount_rial == 0:
        entry, tender, movement = record_patient_payment(**payment)
        return {"entry": entry, "tender": tender, "movement": movement}

    actor = payment["actor"]
    patient_id = payment["patient_id"]
    request = payment.get("request")
    source_key = payment["source_key"].strip()
    if not actor.has_perm("finance.patient_payment.record"):
        raise PermissionDenied("You do not have permission to record a patient payment.")
    if not actor.has_perm("patients.read") or not actor.has_perm("finance.apply_patient_discount"):
        raise PermissionDenied("You do not have permission to discount patient debt.")
    total = sum(
        payment.get(f"{method}_amount_rial", 0) for method in ("cash", "card", "transfer", "salary")
    )
    if total == 0 and not actor.has_perm("finance.create_zero_receipt"):
        raise PermissionDenied("You do not have permission to create a zero receipt.")
    if PatientLedgerEntry.objects.filter(source_key=source_key).exists():
        raise LedgerDuplicateSource("This patient payment source has already been posted.")
    if not 0 < discount_amount_rial <= MAX_RIAL or not discount_reason.strip():
        raise LedgerInputInvalid("A reason and positive Rial amount are required for a discount.")

    if total > 0:
        # Keep cashbox lock order (channels before account). Its write is tentative;
        # the outer transaction rolls it back if the combined amount is invalid.
        entry, tender, movement = record_patient_payment(**payment)
        account = entry.account
    else:
        account = PatientAccount.objects.select_for_update().filter(patient_id=patient_id).first()
        if account is None:
            if not Patient.objects.filter(pk=patient_id).exists():
                raise LedgerReferenceUnavailable("The selected patient does not exist.")
            raise LedgerInputInvalid("The patient has no ordinary outstanding debt.")
        if PatientLedgerEntry.objects.filter(source_key=source_key).exists():
            raise LedgerDuplicateSource("This patient payment source has already been posted.")
        entry = tender = movement = None

    summary = patient_summary(patient_id)
    ordinary_debt_before = max(
        0, summary["balance_rial"] + total - summary["installment_remaining_rial"]
    )
    if total + discount_amount_rial > ordinary_debt_before:
        raise LedgerInputInvalid("Payment and discount cannot exceed ordinary outstanding debt.")
    if total == 0 and discount_amount_rial != ordinary_debt_before:
        raise LedgerInputInvalid("A zero receipt requires discounting the full ordinary debt.")

    zero = None
    if entry is None:
        zero = issue_patient_zero_receipt(
            account_id=account.pk,
            reason=discount_reason,
            actor=actor,
            source_key=source_key,
        )
        record_event(
            action="patient_zero_receipt.created",
            module="finance",
            actor=actor,
            object_type="patient_zero_receipt",
            object_id=str(zero.pk),
            request=request,
            after_data={"patient_id": str(patient_id), "amount_rial": 0},
        )
        discount_key = source_key  # Shares the ordinary payment idempotency namespace.
        metadata = {"zero_receipt_id": str(zero.pk)}
    else:
        discount_key = f"receipt-discount:{sha256(source_key.encode()).hexdigest()}"
        metadata = {"payment_ledger_entry_id": str(entry.pk)}

    discount = post_patient_entry(
        patient_id=patient_id,
        entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        actor=actor,
        source_key=discount_key,
        description="Patient receipt discount",
        amount_rial=discount_amount_rial,
        reason=discount_reason,
        metadata=metadata,
    )
    record_event(
        action="patient_discount.recorded",
        module="finance",
        actor=actor,
        object_type="patient_discount",
        object_id=str(discount.pk),
        request=request,
        after_data={"patient_id": str(patient_id), "amount_rial": discount.amount_rial, **metadata},
    )
    return {
        "entry": entry,
        "tender": tender,
        "movement": movement,
        "discount": discount,
        "zero": zero,
    }
