"""Application services for clinic payment channels, cashbox and expenses."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, cast
from uuid import UUID

from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.db.models import CharField, Exists, OuterRef, Q, QuerySet, Sum, Value
from django.db.models.functions import Cast, Concat, TruncDate

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.clinic.application.timezone import clinic_localdate, clinic_timezone
from dr_saadat.apps.finance.application.ledger import (
    LedgerDuplicateSource,
    post_patient_entry,
)
from dr_saadat.apps.finance.application.patient_summary import patient_summary
from dr_saadat.apps.finance.models import (
    CashboxMovement,
    ClinicExpense,
    ClinicExpenseReversal,
    PatientAccount,
    PatientInstallmentPayment,
    PatientInstallmentPlan,
    PatientLedgerAllocation,
    PatientLedgerEntry,
    PatientPaymentTender,
    PaymentChannel,
)
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.identity.models import IdentityProfile
from dr_saadat.apps.workdays.application.commands import assert_workday_open


class CashboxInputInvalid(ValueError):
    """A cashbox, payment-channel or expense command violates a domain invariant."""


class CashboxReferenceUnavailable(ValueError):
    """A payment channel or expense reference does not exist or is inactive."""


class CashboxDuplicateSource(ValueError):
    """A source event has already been recorded."""


MAX_RIAL = 9_223_372_036_854_775_807


def _require_permission(actor: Any, permission: str) -> None:
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied("An authenticated actor is required.")
    if not actor.has_perm(permission):
        raise PermissionDenied(f"Missing permission: {permission}")


def _positive_rial(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0 or value > MAX_RIAL:
        raise CashboxInputInvalid("Amounts must be positive whole Rial integers.")
    return value


def _nonnegative_rial(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0 or value > MAX_RIAL:
        raise CashboxInputInvalid("Amounts must be non-negative whole Rial integers.")
    return value


def _required_text(value: Any, *, minimum: int, maximum: int, label: str) -> str:
    if not isinstance(value, str):
        raise CashboxInputInvalid(f"{label} must be text.")
    normalized = value.strip()
    if (
        len(normalized) < minimum
        or len(normalized) > maximum
        or any(ord(char) < 32 or ord(char) == 127 for char in normalized)
    ):
        raise CashboxInputInvalid(f"{label} length or characters are invalid.")
    return normalized


def _optional_text(value: Any, *, maximum: int, label: str) -> str:
    if value is None or value == "":
        return ""
    return _required_text(value, minimum=1, maximum=maximum, label=label)


def _business_date(value: Any, *, label: str) -> date:
    if isinstance(value, datetime) or not isinstance(value, date):
        raise CashboxInputInvalid(f"{label} must be a date.")
    return value


def _source_key(value: Any, *, label: str = "Source key") -> str:
    return _required_text(value, minimum=1, maximum=128, label=label)


def _require_manager(actor: Any) -> None:
    if not getattr(actor, "is_authenticated", False) or not getattr(actor, "is_active", False):
        raise PermissionDenied("An active, authenticated actor is required for expense reversals.")
    profile = IdentityProfile.objects.filter(user=actor).only("is_locked").first()
    if profile is not None and profile.is_locked:
        raise PermissionDenied("An unlocked actor is required for expense reversals.")
    if getattr(actor, "is_superuser", False):
        return
    is_manager = IdentityProfile.objects.filter(
        user=actor,
        is_locked=False,
        roles__code="manager",
        roles__is_active=True,
    ).exists()
    if not is_manager:
        raise PermissionDenied("The manager role is required for expense reversals.")


def _active_channel(
    *,
    channel_id: UUID | str | None,
    channel_type: str,
) -> PaymentChannel:
    if channel_id is None:
        raise CashboxInputInvalid("A payment channel is required for this payment method.")
    channel = (
        PaymentChannel.objects.select_for_update().filter(pk=channel_id, is_active=True).first()
    )
    if channel is None:
        raise CashboxReferenceUnavailable("The selected active payment channel does not exist.")
    if channel.channel_type != channel_type:
        raise CashboxInputInvalid("The selected payment channel has an incompatible type.")
    return channel


@transaction.atomic
def create_payment_channel(
    *,
    name: str,
    channel_type: str,
    actor: Any,
    terminal_identifier: str = "",
    bank_name: str = "",
    notes: str = "",
    request: Any = None,
) -> PaymentChannel:
    """Create a non-secret card-terminal or bank-account configuration."""
    _require_permission(actor, "finance.payment_channel.manage")
    normalized_name = _required_text(name, minimum=2, maximum=120, label="Channel name")
    normalized_terminal = _optional_text(
        terminal_identifier, maximum=64, label="Terminal identifier"
    )
    normalized_bank = _optional_text(bank_name, maximum=120, label="Bank name")
    normalized_notes = _optional_text(notes, maximum=250, label="Channel notes")
    try:
        normalized_type = PaymentChannel.ChannelType(channel_type)
    except ValueError as exc:
        raise CashboxInputInvalid("Unsupported payment channel type.") from exc

    if normalized_type == PaymentChannel.ChannelType.CARD_TERMINAL and normalized_bank:
        raise CashboxInputInvalid("A card terminal cannot be configured as a bank account.")
    if normalized_type == PaymentChannel.ChannelType.BANK_ACCOUNT:
        if not normalized_bank:
            raise CashboxInputInvalid("A bank name is required for a bank account.")
        if normalized_terminal:
            raise CashboxInputInvalid("A bank account cannot have a terminal identifier.")

    try:
        channel = PaymentChannel.objects.create(
            name=normalized_name,
            channel_type=normalized_type,
            terminal_identifier=normalized_terminal,
            bank_name=normalized_bank,
            notes=normalized_notes,
            created_by=actor,
            updated_by=actor,
        )
    except IntegrityError as exc:
        raise CashboxInputInvalid(
            "A payment channel with this name or terminal identifier already exists."
        ) from exc

    record_event(
        action="payment_channel.created",
        module="finance",
        actor=actor,
        object_type="payment_channel",
        object_id=str(channel.pk),
        request=request,
        after_data={
            "channel_type": channel.channel_type,
            "is_active": channel.is_active,
        },
    )
    return channel


@transaction.atomic
def deactivate_payment_channel(
    *,
    channel_id: UUID,
    actor: Any,
    request: Any = None,
) -> PaymentChannel:
    """Deactivate a channel without deleting historical payment references."""
    _require_permission(actor, "finance.payment_channel.manage")
    channel = PaymentChannel.objects.select_for_update().filter(pk=channel_id).first()
    if channel is None:
        raise CashboxReferenceUnavailable("The payment channel does not exist.")
    if channel.is_active:
        channel.is_active = False
        channel.updated_by = actor
        channel.save(update_fields=("is_active", "updated_by", "updated_at"))
        record_event(
            action="payment_channel.deactivated",
            module="finance",
            actor=actor,
            object_type="payment_channel",
            object_id=str(channel.pk),
            before_data={"is_active": True},
            after_data={"is_active": False},
            request=request,
        )
    return channel


def list_payment_channels(*, actor: Any, active_only: bool = True) -> QuerySet[PaymentChannel]:
    """List payment channels without exposing credentials or sensitive terminal data."""
    _require_permission(actor, "finance.payment_channel.view")
    queryset = PaymentChannel.objects.all()
    if active_only:
        queryset = queryset.filter(is_active=True)
    return queryset.order_by("name", "pk")


@transaction.atomic
def record_patient_payment(
    *,
    patient_id: UUID,
    cash_amount_rial: int,
    card_amount_rial: int,
    actor: Any,
    source_key: str,
    transfer_amount_rial: int = 0,
    salary_amount_rial: int = 0,
    payment_channel_id: UUID | None = None,
    tracking_number: str = "",
    bank_account_channel_id: UUID | None = None,
    payment_reference: str = "",
    description: str = "Patient payment",
    request: Any = None,
    installment_payment: bool = False,
) -> tuple[PatientLedgerEntry, PatientPaymentTender, CashboxMovement | None]:
    """Post one patient receipt and its tender/cashbox facts in the same transaction."""
    _require_permission(actor, "finance.patient_payment.record")
    cash_amount = _nonnegative_rial(cash_amount_rial)
    card_amount = _nonnegative_rial(card_amount_rial)
    transfer_amount = _nonnegative_rial(transfer_amount_rial)
    assert_workday_open()
    salary_amount = _nonnegative_rial(salary_amount_rial)
    if salary_amount and not installment_payment:
        raise CashboxInputInvalid("پرداخت از حقوق فقط برای اقساط مجاز است.")
    total_amount = cash_amount + card_amount + transfer_amount + salary_amount
    if total_amount > MAX_RIAL:
        raise CashboxInputInvalid("The combined patient payment exceeds the maximum Rial amount.")
    if total_amount <= 0:
        raise CashboxInputInvalid(
            "A patient payment must contain a positive cash, card, bank transfer or salary amount."
        )
    normalized_source = _source_key(source_key)
    if normalized_source.startswith("patient-payment:reversed:"):
        raise CashboxInputInvalid("Reserved payment correction source key.")
    normalized_description = _required_text(
        description, minimum=1, maximum=250, label="Payment description"
    )

    channel = None
    normalized_tracking = ""
    if card_amount > 0:
        channel = _active_channel(
            channel_id=payment_channel_id,
            channel_type=PaymentChannel.ChannelType.CARD_TERMINAL,
        )
        normalized_tracking = _required_text(
            tracking_number, minimum=1, maximum=120, label="Card tracking number"
        )
    elif payment_channel_id is not None or tracking_number:
        raise CashboxInputInvalid("Payments without a card amount cannot contain card metadata.")

    bank_account = None
    normalized_reference = ""
    if transfer_amount > 0:
        bank_account = _active_channel(
            channel_id=bank_account_channel_id,
            channel_type=PaymentChannel.ChannelType.BANK_ACCOUNT,
        )
        normalized_reference = _required_text(
            payment_reference,
            minimum=1,
            maximum=120,
            label="Bank transfer reference",
        )
    elif bank_account_channel_id is not None or payment_reference:
        raise CashboxInputInvalid(
            "Payments without a transfer amount cannot contain bank metadata."
        )

    if (
        bank_account is not None
        and PatientPaymentTender.objects.filter(
            bank_account=bank_account,
            payment_reference=normalized_reference,
        ).exists()
    ):
        raise CashboxDuplicateSource("This bank transfer reference has already been recorded.")

    if PatientLedgerEntry.objects.filter(source_key=normalized_source).exists():
        raise LedgerDuplicateSource("This patient payment source has already been posted.")

    # Ordinary receipts must not silently settle debt reserved for installments.
    # The installment command posts and maps its receipt in one outer transaction.
    account = PatientAccount.objects.select_for_update().filter(patient_id=patient_id).first()
    if account is not None and not installment_payment:
        reserved = patient_summary(patient_id)["installment_remaining_rial"]
        if reserved and total_amount > max(0, account.balance_rial - reserved):
            raise CashboxInputInvalid("Use the installment payment workflow for scheduled debt.")

    entry = post_patient_entry(
        patient_id=patient_id,
        entry_type=PatientLedgerEntry.EntryType.RECEIPT,
        amount_rial=total_amount,
        actor=actor,
        source_key=normalized_source,
        description=normalized_description,
        metadata={
            "cash_amount_rial": cash_amount,
            "card_amount_rial": card_amount,
            "transfer_amount_rial": transfer_amount,
            "salary_amount_rial": salary_amount,
            "payment_channel_id": str(channel.pk) if channel else None,
            "bank_account_id": str(bank_account.pk) if bank_account else None,
        },
    )
    try:
        tender = PatientPaymentTender.objects.create(
            ledger_entry=entry,
            cash_amount_rial=cash_amount,
            card_amount_rial=card_amount,
            transfer_amount_rial=transfer_amount,
            salary_amount_rial=salary_amount,
            payment_channel=channel,
            tracking_number=normalized_tracking,
            bank_account=bank_account,
            payment_reference=normalized_reference,
            created_by=actor,
        )
    except IntegrityError as exc:
        raise CashboxDuplicateSource(
            "A tender already exists for this receipt or bank transfer reference."
        ) from exc

    movement = None
    if cash_amount > 0:
        movement = CashboxMovement.objects.create(
            direction=CashboxMovement.Direction.IN,
            movement_type=CashboxMovement.MovementType.PATIENT_RECEIPT,
            amount_rial=cash_amount,
            source_key=f"patient-payment:{entry.pk}",
            patient_payment=tender,
            created_by=actor,
        )

    record_event(
        action="patient_payment.recorded",
        module="finance",
        actor=actor,
        object_type="patient_payment",
        object_id=str(entry.pk),
        request=request,
        after_data={
            "patient_id": str(patient_id),
            "ledger_entry_id": str(entry.pk),
            "cash_amount_rial": cash_amount,
            "card_amount_rial": card_amount,
            "transfer_amount_rial": transfer_amount,
            "salary_amount_rial": salary_amount,
            "payment_channel_id": str(channel.pk) if channel else None,
            "bank_account_id": str(bank_account.pk) if bank_account else None,
            "total_amount_rial": total_amount,
        },
    )
    return entry, tender, movement


def active_patient_payment_tenders() -> QuerySet[PatientPaymentTender]:
    """Receipts not superseded by an immutable payment correction."""
    reversed_entries = PatientLedgerEntry.objects.filter(
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        source_key=Concat(
            Value("patient-payment:reversed:"),
            Cast(OuterRef("ledger_entry_id"), output_field=CharField()),
        ),
    )
    return PatientPaymentTender.objects.filter(~Exists(reversed_entries))


def can_correct_patient_payments(actor: Any) -> bool:
    if is_reception(actor) or not all(
        actor.has_perm(code)
        for code in (
            "patients.read",
            "finance.patient_payment.view",
            "finance.patient_payment.history",
            "finance.patient_payment.record",
            "finance.cashbox.adjust",
        )
    ):
        return False
    try:
        _require_manager(actor)
    except PermissionDenied:
        return False
    return True


@transaction.atomic
def correct_cash_patient_payment(
    *,
    ledger_entry_id: UUID,
    replacement_amount_rial: int,
    reason: str,
    actor: Any,
    request: Any = None,
) -> dict[str, Any]:
    """Void a same-day, ordinary cash receipt; optionally replace it atomically."""
    if not can_correct_patient_payments(actor):
        raise PermissionDenied("Only an authorized manager may correct patient receipts.")
    replacement_amount = _nonnegative_rial(replacement_amount_rial)
    normalized_reason = _required_text(reason, minimum=3, maximum=500, label="Correction reason")
    assert_workday_open()
    tender = (
        PatientPaymentTender.objects.select_related("ledger_entry")
        .filter(ledger_entry_id=ledger_entry_id)
        .first()
    )
    if tender is None:
        raise CashboxReferenceUnavailable("رسید یافت نشد.")
    account = PatientAccount.objects.select_for_update().get(pk=tender.ledger_entry.account_id)
    original = PatientLedgerEntry.objects.select_for_update().get(pk=ledger_entry_id)
    tender = PatientPaymentTender.objects.select_for_update().get(ledger_entry_id=ledger_entry_id)
    reversal_key = f"patient-payment:reversed:{original.pk}"
    if PatientLedgerEntry.objects.filter(source_key=reversal_key).exists():
        raise CashboxDuplicateSource("این رسید قبلاً اصلاح یا حذف شده است.")
    if clinic_localdate(tender.created_at) != clinic_localdate():
        raise CashboxInputInvalid("اصلاح فعلاً فقط برای رسیدهای نقدی امروز مجاز است.")
    if (
        original.entry_type != PatientLedgerEntry.EntryType.RECEIPT
        or tender.cash_amount_rial != original.amount_rial
        or tender.card_amount_rial
        or tender.transfer_amount_rial
        or tender.salary_amount_rial
    ):
        raise CashboxInputInvalid("اصلاح پرداخت غیرنقدی نیازمند گردش اختصاصی است.")
    if not CashboxMovement.objects.filter(
        patient_payment=tender,
        direction=CashboxMovement.Direction.IN,
        movement_type=CashboxMovement.MovementType.PATIENT_RECEIPT,
        amount_rial=original.amount_rial,
    ).exists():
        raise CashboxInputInvalid("گردش صندوق رسید با مبلغ اصلی مطابقت ندارد.")
    if (
        PatientLedgerAllocation.objects.filter(credit_entry=original).exists()
        or PatientInstallmentPlan.objects.filter(account=account).exists()
        or PatientLedgerEntry.objects.filter(
            account=account,
            entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
            metadata__payment_ledger_entry_id=str(original.pk),
        ).exists()
    ):
        raise CashboxInputInvalid(
            "رسید وابسته به اقساط، تخفیف یا تخصیص مالی قابل اصلاح مستقیم نیست."
        )
    if replacement_amount == original.amount_rial:
        raise CashboxInputInvalid("مبلغ جدید با مبلغ قبلی برابر است.")
    if account.balance_rial + original.amount_rial > MAX_RIAL:
        raise CashboxInputInvalid("مانده حساب خارج از محدوده مجاز است.")
    reversal = post_patient_entry(
        patient_id=account.patient_id,
        entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
        amount_rial=original.amount_rial,
        actor=actor,
        source_key=reversal_key,
        description="Patient receipt reversal",
        reason=normalized_reason,
        metadata={"reversed_payment_id": str(original.pk)},
    )
    record_cashbox_adjustment(
        direction=CashboxMovement.Direction.OUT,
        amount_rial=original.amount_rial,
        source_key=f"patient-payment:cash-reversal:{original.pk}",
        reason=normalized_reason,
        actor=actor,
        request=request,
    )
    replacement = None
    if replacement_amount:
        replacement, _, _ = record_patient_payment(
            patient_id=account.patient_id,
            cash_amount_rial=replacement_amount,
            card_amount_rial=0,
            actor=actor,
            source_key=f"patient-payment:replacement:{original.pk}",
            description="Corrected patient payment",
            request=request,
        )
    record_event(
        action="patient_payment.corrected" if replacement else "patient_payment.reversed",
        module="finance",
        actor=actor,
        object_type="patient_payment",
        object_id=str(original.pk),
        request=request,
        before_data={"amount_rial": original.amount_rial},
        after_data={
            "amount_rial": replacement_amount,
            "reversal_entry_id": str(reversal.pk),
            "replacement_entry_id": str(replacement.pk) if replacement else None,
            "reason": normalized_reason,
        },
    )
    return {
        "reversal_entry_id": str(reversal.pk),
        "replacement_entry_id": str(replacement.pk) if replacement else None,
    }


def list_patient_payment_tenders(
    *,
    actor: Any,
    patient_id: UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    tender_type: str | None = None,
    payment_channel_id: UUID | None = None,
    bank_account_channel_id: UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Return a bounded register of patient receipt tenders and their destinations."""
    _require_permission(actor, "finance.patient_payment.view")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise CashboxInputInvalid("Patient payment page size must be between 1 and 100.")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise CashboxInputInvalid("Patient payment offset must be a non-negative integer.")
    if date_from is not None:
        date_from = _business_date(date_from, label="Patient payment start date")
    if date_to is not None:
        date_to = _business_date(date_to, label="Patient payment end date")
    if date_from and date_to and date_from > date_to:
        raise CashboxInputInvalid("Patient payment date range is invalid.")

    queryset = active_patient_payment_tenders().select_related(
        "ledger_entry__account__patient",
        "payment_channel",
        "bank_account",
        "created_by",
    )
    reception = is_reception(actor)
    if reception or not actor.has_perm("finance.patient_payment.history"):
        queryset = queryset.filter(created_at__date=clinic_localdate())
    if reception and patient_id is None:
        # Freeze the visible universe before filtering or pagination.
        recent = queryset.order_by("-created_at", "-pk").values("pk")[:10]
        queryset = queryset.filter(pk__in=recent)
    if patient_id is not None:
        _require_permission(actor, "patients.read")
        queryset = queryset.filter(ledger_entry__account__patient_id=patient_id)
    if date_from is not None or date_to is not None:
        queryset = queryset.annotate(
            clinic_created_date=TruncDate("created_at", tzinfo=clinic_timezone())
        )
    if date_from is not None:
        queryset = cast(Any, queryset).filter(clinic_created_date__gte=date_from)
    if date_to is not None:
        queryset = cast(Any, queryset).filter(clinic_created_date__lte=date_to)
    if tender_type is not None:
        if tender_type == "cash":
            queryset = queryset.filter(cash_amount_rial__gt=0)
        elif tender_type == "card":
            queryset = queryset.filter(card_amount_rial__gt=0)
        elif tender_type == "transfer":
            queryset = queryset.filter(transfer_amount_rial__gt=0)
        elif tender_type == "salary":
            queryset = queryset.filter(salary_amount_rial__gt=0)
        elif tender_type == "mixed":
            queryset = queryset.filter(
                Q(cash_amount_rial__gt=0, card_amount_rial__gt=0)
                | Q(cash_amount_rial__gt=0, transfer_amount_rial__gt=0)
                | Q(card_amount_rial__gt=0, transfer_amount_rial__gt=0)
                | (
                    Q(salary_amount_rial__gt=0)
                    & (
                        Q(cash_amount_rial__gt=0)
                        | Q(card_amount_rial__gt=0)
                        | Q(transfer_amount_rial__gt=0)
                    )
                )
            )
        else:
            raise CashboxInputInvalid("Unsupported patient payment tender filter.")
    if payment_channel_id is not None:
        queryset = queryset.filter(payment_channel_id=payment_channel_id)
    if bank_account_channel_id is not None:
        queryset = queryset.filter(bank_account_id=bank_account_channel_id)

    can_show_patient_name = actor.has_perm("patients.read")
    if can_show_patient_name and actor.has_perm("finance.view_installment_plan"):
        queryset = queryset.annotate(
            has_installment_allocations=Exists(
                PatientInstallmentPayment.objects.filter(
                    ledger_allocation__credit_entry_id=OuterRef("ledger_entry_id"),
                    installment__revision__plan__account_id=OuterRef("ledger_entry__account_id"),
                )
            )
        )
    total_count = queryset.count()
    rows = list(queryset.order_by("-created_at", "-pk")[offset : offset + limit])
    discounts = {}
    if rows and actor.has_perm("finance.apply_patient_discount"):
        ledger_ids = [str(row.ledger_entry_id) for row in rows]
        linked_discounts = PatientLedgerEntry.objects.filter(
            account_id__in={row.ledger_entry.account_id for row in rows},
            entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
            metadata__payment_ledger_entry_id__in=ledger_ids,
        ).values("account_id", "amount_rial", "reason", "metadata")
        discounts = {
            (row["account_id"], row["metadata"]["payment_ledger_entry_id"]): row
            for row in linked_discounts
        }
    can_correct = can_correct_patient_payments(actor)
    entries = [
        {
            "can_correct": can_correct
            and clinic_localdate(tender.created_at) == clinic_localdate()
            and tender.cash_amount_rial == tender.ledger_entry.amount_rial
            and not (
                tender.card_amount_rial or tender.transfer_amount_rial or tender.salary_amount_rial
            ),
            "ledger_entry_id": str(tender.ledger_entry_id),
            "tracking_serial": tender.tracking_serial,
            "has_installment_allocations": getattr(tender, "has_installment_allocations", False),
            "patient_id": str(tender.ledger_entry.account.patient_id),
            "patient_file_number": tender.ledger_entry.account.patient.file_number,
            "patient_name": (
                f"{tender.ledger_entry.account.patient.first_name} "
                f"{tender.ledger_entry.account.patient.last_name}".strip()
                if can_show_patient_name
                else None
            ),
            "amount_rial": tender.ledger_entry.amount_rial,
            "receipt_discount": discounts.get(
                (tender.ledger_entry.account_id, str(tender.ledger_entry_id))
            ),
            "cash_amount_rial": tender.cash_amount_rial,
            "card_amount_rial": tender.card_amount_rial,
            "transfer_amount_rial": tender.transfer_amount_rial,
            "salary_amount_rial": tender.salary_amount_rial,
            "payment_channel_id": (
                str(tender.payment_channel_id) if tender.payment_channel_id else None
            ),
            "payment_channel_name": (
                tender.payment_channel.name if tender.payment_channel is not None else None
            ),
            "tracking_number": tender.tracking_number,
            "bank_account_channel_id": (
                str(tender.bank_account_id) if tender.bank_account_id else None
            ),
            "bank_account_name": (
                tender.bank_account.name if tender.bank_account is not None else None
            ),
            "payment_reference": tender.payment_reference,
            "created_by": tender.created_by.get_full_name(),
            "created_at": tender.created_at,
        }
        for tender in rows
    ]
    return {"entries": entries, "total_count": total_count}


@transaction.atomic
def record_clinic_expense(
    *,
    expense_date: date,
    category: str,
    description: str,
    amount_rial: int,
    payment_method: str,
    actor: Any,
    source_key: str,
    payee: str = "",
    payment_channel_id: UUID | None = None,
    payment_reference: str = "",
    request: Any = None,
) -> tuple[ClinicExpense, CashboxMovement | None]:
    """Record an immutable clinic expense and its cash outflow when paid in cash."""
    _require_permission(actor, "finance.expense.create")
    normalized_date = _business_date(expense_date, label="Expense date")
    assert_workday_open(normalized_date)
    normalized_category = _required_text(category, minimum=2, maximum=100, label="Expense category")
    normalized_description = _required_text(
        description, minimum=2, maximum=500, label="Expense description"
    )
    normalized_payee = _optional_text(payee, maximum=160, label="Expense payee")
    amount = _positive_rial(amount_rial)
    normalized_source = _source_key(source_key)
    normalized_reference = _optional_text(payment_reference, maximum=120, label="Payment reference")
    try:
        method = ClinicExpense.PaymentMethod(payment_method)
    except ValueError as exc:
        raise CashboxInputInvalid("Unsupported clinic expense payment method.") from exc

    channel = None
    if method == ClinicExpense.PaymentMethod.CARD:
        channel = _active_channel(
            channel_id=payment_channel_id,
            channel_type=PaymentChannel.ChannelType.CARD_TERMINAL,
        )
    elif method == ClinicExpense.PaymentMethod.TRANSFER:
        normalized_reference = _required_text(
            payment_reference,
            minimum=1,
            maximum=120,
            label="Bank transfer reference",
        )
        channel = _active_channel(
            channel_id=payment_channel_id,
            channel_type=PaymentChannel.ChannelType.BANK_ACCOUNT,
        )
    elif payment_channel_id is not None:
        raise CashboxInputInvalid("Cash and other expenses cannot reference a payment channel.")

    if ClinicExpense.objects.filter(source_key=normalized_source).exists():
        raise CashboxDuplicateSource("This expense source has already been recorded.")

    try:
        expense = ClinicExpense.objects.create(
            expense_date=normalized_date,
            category_label=normalized_category,
            payee_label=normalized_payee,
            description=normalized_description,
            amount_rial=amount,
            payment_method=method,
            payment_channel=channel,
            payment_reference=normalized_reference,
            source_key=normalized_source,
            created_by=actor,
        )
    except IntegrityError as exc:
        raise CashboxDuplicateSource(
            "This expense source or payment reference has already been recorded."
        ) from exc

    movement = None
    if method == ClinicExpense.PaymentMethod.CASH:
        movement = CashboxMovement.objects.create(
            direction=CashboxMovement.Direction.OUT,
            movement_type=CashboxMovement.MovementType.CLINIC_EXPENSE,
            amount_rial=amount,
            source_key=f"clinic-expense:{expense.pk}",
            expense=expense,
            created_by=actor,
        )

    record_event(
        action="clinic_expense.recorded",
        module="finance",
        actor=actor,
        object_type="clinic_expense",
        object_id=str(expense.pk),
        request=request,
        after_data={
            "expense_date": normalized_date.isoformat(),
            "category": normalized_category,
            "amount_rial": amount,
            "payment_method": method,
            "payment_channel_id": str(channel.pk) if channel else None,
        },
    )
    return expense, movement


@transaction.atomic
def record_staff_payroll_expense(
    *,
    expense_date: date,
    amount_rial: int,
    payment_method: str,
    actor: Any,
    source_key: str,
    payee: str,
    payment_channel_id: UUID | None = None,
    payment_reference: str = "",
    expense_category: str = "Staff payroll",
    expense_description: str = "Staff payroll payment installment",
) -> tuple[ClinicExpense, CashboxMovement | None]:
    """Create the expense leg of an already-authorized payroll payment.

    This is an internal part of the payroll.payment.record command, not a
    separate finance.expense.create action. The caller owns authorization and
    the surrounding transaction.
    """
    normalized_date = _business_date(expense_date, label="Payroll expense date")
    assert_workday_open(normalized_date)
    normalized_payee = _required_text(payee, minimum=1, maximum=160, label="Payroll payee")
    amount = _positive_rial(amount_rial)
    normalized_source = _source_key(source_key)
    normalized_reference = _optional_text(
        payment_reference, maximum=120, label="Payroll payment reference"
    )
    try:
        method = ClinicExpense.PaymentMethod(payment_method)
    except ValueError as exc:
        raise CashboxInputInvalid("Unsupported payroll payment method.") from exc

    channel = None
    if method == ClinicExpense.PaymentMethod.CARD:
        channel = _active_channel(
            channel_id=payment_channel_id,
            channel_type=PaymentChannel.ChannelType.CARD_TERMINAL,
        )
    elif method == ClinicExpense.PaymentMethod.TRANSFER:
        normalized_reference = _required_text(
            payment_reference,
            minimum=1,
            maximum=120,
            label="Bank transfer reference",
        )
        channel = _active_channel(
            channel_id=payment_channel_id,
            channel_type=PaymentChannel.ChannelType.BANK_ACCOUNT,
        )
    elif payment_channel_id is not None:
        raise CashboxInputInvalid(
            "Cash and other payroll payments cannot reference a payment channel."
        )

    try:
        expense = ClinicExpense.objects.create(
            expense_date=normalized_date,
            category_label=_required_text(
                expense_category, minimum=2, maximum=100, label="Expense category"
            ),
            payee_label=normalized_payee,
            description=_required_text(
                expense_description, minimum=2, maximum=500, label="Expense description"
            ),
            amount_rial=amount,
            payment_method=method,
            payment_channel=channel,
            payment_reference=normalized_reference,
            source_key=normalized_source,
            created_by=actor,
        )
    except IntegrityError as exc:
        raise CashboxDuplicateSource(
            "This payroll expense source or payment reference has already been recorded."
        ) from exc

    movement = None
    if method == ClinicExpense.PaymentMethod.CASH:
        movement = CashboxMovement.objects.create(
            direction=CashboxMovement.Direction.OUT,
            movement_type=CashboxMovement.MovementType.CLINIC_EXPENSE,
            amount_rial=amount,
            source_key=f"clinic-expense:{expense.pk}",
            expense=expense,
            created_by=actor,
        )

    record_event(
        action=(
            "doctor_commission_expense.recorded"
            if expense_category == "Doctor commission"
            else "staff_payroll_expense.recorded"
        ),
        module="finance",
        actor=actor,
        object_type="clinic_expense",
        object_id=str(expense.pk),
        after_data={
            "expense_date": normalized_date.isoformat(),
            "category": expense.category_label,
            "payee": normalized_payee,
            "amount_rial": amount,
            "payment_method": method,
            "payment_channel_id": str(channel.pk) if channel else None,
            "source_key": normalized_source,
        },
    )
    return expense, movement


@transaction.atomic
def reverse_clinic_expense(
    *,
    expense_id: UUID,
    reversal_date: date,
    amount_rial: int,
    reason: str,
    actor: Any,
    source_key: str,
    request: Any = None,
    commission_reversal: bool = False,
) -> tuple[ClinicExpenseReversal, CashboxMovement | None]:
    """Record a permission-controlled partial/full reversal without mutating the expense."""
    _require_manager(actor)
    _require_permission(actor, "finance.expense.reverse")
    normalized_date = _business_date(reversal_date, label="Expense reversal date")
    assert_workday_open(normalized_date)
    amount = _positive_rial(amount_rial)
    normalized_reason = _required_text(
        reason, minimum=3, maximum=500, label="Expense reversal reason"
    )
    normalized_source = _source_key(source_key)
    expense = ClinicExpense.objects.select_for_update().filter(pk=expense_id).first()
    if expense is None:
        raise CashboxReferenceUnavailable("The clinic expense does not exist.")
    if expense.source_key.startswith(("staff-advance:", "staff-payroll-payment:")):
        raise CashboxInputInvalid(
            "Workforce-linked expenses require their own correction workflow."
        )
    if expense.source_key.startswith("doctor-commission-payment:") and not commission_reversal:
        raise CashboxInputInvalid("Use the doctor commission reversal workflow.")
    if normalized_date < expense.expense_date:
        raise CashboxInputInvalid("An expense reversal date cannot precede the original expense.")

    already_reversed = (
        ClinicExpenseReversal.objects.filter(expense=expense).aggregate(total=Sum("amount_rial"))[
            "total"
        ]
        or 0
    )
    if amount > expense.amount_rial - already_reversed:
        raise CashboxInputInvalid("Expense reversals cannot exceed the remaining original amount.")
    if ClinicExpenseReversal.objects.filter(source_key=normalized_source).exists():
        raise CashboxDuplicateSource("This expense reversal source has already been recorded.")

    try:
        reversal = ClinicExpenseReversal.objects.create(
            expense=expense,
            reversal_date=normalized_date,
            amount_rial=amount,
            reason=normalized_reason,
            source_key=normalized_source,
            created_by=actor,
        )
    except IntegrityError as exc:
        raise CashboxDuplicateSource(
            "This expense reversal source has already been recorded."
        ) from exc

    movement = None
    if expense.payment_method == ClinicExpense.PaymentMethod.CASH:
        movement = CashboxMovement.objects.create(
            direction=CashboxMovement.Direction.IN,
            movement_type=CashboxMovement.MovementType.EXPENSE_REVERSAL,
            amount_rial=amount,
            source_key=f"expense-reversal:{reversal.pk}",
            expense_reversal=reversal,
            created_by=actor,
        )

    record_event(
        action="clinic_expense.reversed",
        module="finance",
        actor=actor,
        object_type="clinic_expense_reversal",
        object_id=str(reversal.pk),
        request=request,
        after_data={
            "expense_id": str(expense.pk),
            "reversal_date": normalized_date.isoformat(),
            "amount_rial": amount,
        },
    )
    return reversal, movement


@transaction.atomic
def record_cashbox_adjustment(
    *,
    direction: str,
    amount_rial: int,
    reason: str,
    source_key: str,
    actor: Any,
    opening_balance: bool = False,
    request: Any = None,
) -> CashboxMovement:
    """Record an explicitly reasoned opening balance or manual cash correction."""
    _require_permission(actor, "finance.cashbox.adjust")
    assert_workday_open()
    amount = _positive_rial(amount_rial)
    normalized_reason = _required_text(
        reason, minimum=3, maximum=500, label="Cashbox adjustment reason"
    )
    normalized_source = _required_text(
        source_key, minimum=1, maximum=160, label="Cashbox source key"
    )
    try:
        normalized_direction = CashboxMovement.Direction(direction)
    except ValueError as exc:
        raise CashboxInputInvalid("Cashbox direction must be 'in' or 'out'.") from exc

    if opening_balance and normalized_direction != CashboxMovement.Direction.IN:
        raise CashboxInputInvalid("An opening cash balance must be an inflow.")

    movement_type = (
        CashboxMovement.MovementType.OPENING_BALANCE
        if opening_balance
        else CashboxMovement.MovementType.ADJUSTMENT
    )
    try:
        movement = CashboxMovement.objects.create(
            direction=normalized_direction,
            movement_type=movement_type,
            amount_rial=amount,
            source_key=normalized_source,
            reason=normalized_reason,
            created_by=actor,
        )
    except IntegrityError as exc:
        raise CashboxDuplicateSource("This cashbox source has already been recorded.") from exc

    record_event(
        action="cashbox.adjusted",
        module="finance",
        actor=actor,
        object_type="cashbox_movement",
        object_id=str(movement.pk),
        request=request,
        after_data={
            "direction": normalized_direction,
            "movement_type": movement_type,
            "amount_rial": amount,
        },
    )
    return movement


def get_cashbox_balance(*, actor: Any) -> dict[str, int]:
    """Return cash-only totals; card and bank receipts never inflate cash on hand."""
    _require_permission(actor, "finance.cashbox.view")
    cash_in = (
        CashboxMovement.objects.filter(direction=CashboxMovement.Direction.IN).aggregate(
            total=Sum("amount_rial")
        )["total"]
        or 0
    )
    cash_out = (
        CashboxMovement.objects.filter(direction=CashboxMovement.Direction.OUT).aggregate(
            total=Sum("amount_rial")
        )["total"]
        or 0
    )
    return {
        "cash_in_rial": cash_in,
        "cash_out_rial": cash_out,
        "balance_rial": cash_in - cash_out,
    }


def list_cashbox_movements(
    *,
    actor: Any,
    date_from: date | None = None,
    date_to: date | None = None,
    direction: str | None = None,
    movement_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Return a bounded, filterable page of the append-only physical-cash ledger."""
    _require_permission(actor, "finance.cashbox.view")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise CashboxInputInvalid("Cashbox page size must be between 1 and 100.")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise CashboxInputInvalid("Cashbox offset must be a non-negative integer.")
    if date_from is not None:
        date_from = _business_date(date_from, label="Cashbox start date")
    if date_to is not None:
        date_to = _business_date(date_to, label="Cashbox end date")
    if date_from and date_to and date_from > date_to:
        raise CashboxInputInvalid("Cashbox date range is invalid.")

    normalized_direction = None
    if direction is not None:
        try:
            normalized_direction = CashboxMovement.Direction(direction)
        except ValueError as exc:
            raise CashboxInputInvalid("Unsupported cashbox direction filter.") from exc

    normalized_type = None
    if movement_type is not None:
        try:
            normalized_type = CashboxMovement.MovementType(movement_type)
        except ValueError as exc:
            raise CashboxInputInvalid("Unsupported cashbox movement-type filter.") from exc

    queryset = CashboxMovement.objects.all()
    if date_from is not None or date_to is not None:
        queryset = queryset.annotate(
            clinic_created_date=TruncDate("created_at", tzinfo=clinic_timezone())
        )
    if date_from is not None:
        queryset = cast(Any, queryset).filter(clinic_created_date__gte=date_from)
    if date_to is not None:
        queryset = cast(Any, queryset).filter(clinic_created_date__lte=date_to)
    if normalized_direction is not None:
        queryset = queryset.filter(direction=normalized_direction)
    if normalized_type is not None:
        queryset = queryset.filter(movement_type=normalized_type)

    total_count = queryset.count()
    entries = list(
        queryset.select_related(
            "patient_payment",
            "expense",
            "expense_reversal",
            "created_by",
        ).order_by("-created_at", "-pk")[offset : offset + limit]
    )
    return {"entries": entries, "total_count": total_count}


def list_clinic_expenses(
    *,
    actor: Any,
    date_from: date | None = None,
    date_to: date | None = None,
    category: str | None = None,
    payment_method: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Return a bounded expense-register page with gross, reversed and net totals."""
    _require_permission(actor, "finance.expense.view")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise CashboxInputInvalid("Expense page size must be between 1 and 100.")
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise CashboxInputInvalid("Expense offset must be a non-negative integer.")
    if date_from is not None:
        date_from = _business_date(date_from, label="Expense start date")
    if date_to is not None:
        date_to = _business_date(date_to, label="Expense end date")
    if date_from and date_to and date_from > date_to:
        raise CashboxInputInvalid("Expense date range is invalid.")
    normalized_category = (
        _optional_text(category, maximum=100, label="Expense category filter") or None
    )
    if payment_method is not None:
        try:
            payment_method = ClinicExpense.PaymentMethod(payment_method)
        except ValueError as exc:
            raise CashboxInputInvalid("Unsupported expense payment-method filter.") from exc

    queryset = ClinicExpense.objects.all()
    if date_from is not None:
        queryset = queryset.filter(expense_date__gte=date_from)
    if date_to is not None:
        queryset = queryset.filter(expense_date__lte=date_to)
    if normalized_category is not None:
        queryset = queryset.filter(category_label=normalized_category)
    if payment_method is not None:
        queryset = queryset.filter(payment_method=payment_method)

    total_count = queryset.count()
    rows = list(
        queryset.select_related("payment_channel", "created_by").prefetch_related(
            "reversals__created_by"
        )[offset : offset + limit]
    )
    entries: list[dict[str, Any]] = []
    gross_total = 0
    reversed_total = 0
    for expense in rows:
        reversed_amount = sum(reversal.amount_rial for reversal in expense.reversals.all())
        gross_total += expense.amount_rial
        reversed_total += reversed_amount
        entries.append(
            {
                "expense_id": str(expense.pk),
                "expense_date": expense.expense_date,
                "category": expense.category_label,
                "payee": expense.payee_label,
                "description": expense.description,
                "amount_rial": expense.amount_rial,
                "reversed_amount_rial": reversed_amount,
                "net_amount_rial": expense.amount_rial - reversed_amount,
                "payment_method": expense.payment_method,
                "payment_channel_id": (
                    str(expense.payment_channel_id) if expense.payment_channel_id else None
                ),
                "payment_channel": (
                    expense.payment_channel.name if expense.payment_channel is not None else None
                ),
                "payment_reference": expense.payment_reference,
                "reversals": [
                    {
                        "id": str(reversal.pk),
                        "reversal_date": reversal.reversal_date,
                        "amount_rial": reversal.amount_rial,
                        "reason": reversal.reason,
                        "created_by": reversal.created_by.get_username(),
                        "created_at": reversal.created_at,
                    }
                    for reversal in expense.reversals.all()
                ],
                "created_by": expense.created_by.get_username(),
                "created_at": expense.created_at,
            }
        )
    return {
        "entries": entries,
        "total_count": total_count,
        "page_gross_amount_rial": gross_total,
        "page_reversed_amount_rial": reversed_total,
        "page_net_amount_rial": gross_total - reversed_total,
    }
