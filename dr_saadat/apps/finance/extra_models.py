"""Immutable clinic payment tender, cashbox and operating-expense records."""

import uuid
from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower


class PaymentChannel(models.Model):
    """Non-secret configuration for a clinic card terminal or bank account."""

    class ChannelType(models.TextChoices):
        CARD_TERMINAL = "card_terminal", "Card terminal"
        BANK_ACCOUNT = "bank_account", "Bank account"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    channel_type = models.CharField(max_length=20, choices=ChannelType.choices)
    terminal_identifier = models.CharField(max_length=64, blank=True, default="")
    bank_name = models.CharField(max_length=120, blank=True, default="")
    is_active = models.BooleanField(default=True)
    notes = models.CharField(max_length=250, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_finance_payment_channels",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_finance_payment_channels",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "pk")
        constraints = [
            models.UniqueConstraint(Lower("name"), name="fin_payment_channel_name_ci_uniq"),
            models.UniqueConstraint(
                fields=("terminal_identifier",),
                condition=~Q(terminal_identifier=""),
                name="fin_payment_channel_terminal_id_uniq",
            ),
            models.CheckConstraint(
                condition=Q(name__gt=""),
                name="fin_payment_channel_name_required",
            ),
            models.CheckConstraint(
                condition=(
                    Q(channel_type="card_terminal", bank_name="")
                    | Q(channel_type="bank_account", bank_name__gt="")
                ),
                name="fin_payment_channel_bank_name_required",
            ),
            models.CheckConstraint(
                condition=Q(channel_type="card_terminal") | Q(terminal_identifier=""),
                name="fin_payment_channel_terminal_type",
            ),
        ]
        indexes = [
            models.Index(
                fields=("channel_type", "is_active"),
                name="fin_payment_channel_active_idx",
            ),
        ]

    def __str__(self) -> str:
        return self.name

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Payment channels must be deactivated, not deleted.")


class PatientPaymentTender(models.Model):
    """Immutable cash/card breakdown for one patient receipt ledger entry."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    ledger_entry = models.OneToOneField(
        "finance.PatientLedgerEntry",
        on_delete=models.PROTECT,
        related_name="payment_tender",
    )
    tracking_serial = models.PositiveBigIntegerField(
        unique=True,
        editable=False,
        db_default=models.Func(
            models.Value("finance_patient_tender_tracking_seq"), function="nextval"
        ),
    )
    cash_amount_rial = models.PositiveBigIntegerField(default=0)
    card_amount_rial = models.PositiveBigIntegerField(default=0)
    transfer_amount_rial = models.PositiveBigIntegerField(default=0)
    salary_amount_rial = models.PositiveBigIntegerField(default=0)
    payment_channel = models.ForeignKey(
        PaymentChannel,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="patient_tenders",
    )
    tracking_number = models.CharField(max_length=120, blank=True, default="")
    bank_account = models.ForeignKey(
        PaymentChannel,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="patient_bank_transfers",
    )
    payment_reference = models.CharField(max_length=120, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_patient_payment_tenders",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(cash_amount_rial__gt=0)
                    | Q(card_amount_rial__gt=0)
                    | Q(transfer_amount_rial__gt=0)
                    | Q(salary_amount_rial__gt=0)
                ),
                name="fin_patient_tender_positive",
            ),
            models.CheckConstraint(
                condition=Q(card_amount_rial=0, payment_channel__isnull=True, tracking_number="")
                | Q(card_amount_rial__gt=0, payment_channel__isnull=False, tracking_number__gt=""),
                name="fin_patient_tender_card_metadata",
            ),
            models.CheckConstraint(
                condition=Q(
                    transfer_amount_rial=0,
                    bank_account__isnull=True,
                    payment_reference="",
                )
                | Q(
                    transfer_amount_rial__gt=0,
                    bank_account__isnull=False,
                    payment_reference__gt="",
                ),
                name="fin_patient_tender_transfer_metadata",
            ),
            models.UniqueConstraint(
                fields=("bank_account", "payment_reference"),
                condition=~Q(payment_reference=""),
                name="fin_patient_tender_bank_ref_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=("payment_channel", "created_at"),
                name="fin_tender_channel_time_idx",
            ),
            models.Index(
                fields=("bank_account", "created_at"),
                name="fin_tender_bank_time_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"Patient receipt tender {self.ledger_entry_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Patient payment tenders are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Patient payment tenders are append-only.")


class ClinicExpense(models.Model):
    """Append-only operating expense; corrections are separate reversal records."""

    class PaymentMethod(models.TextChoices):
        CASH = "cash", "Cash"
        CARD = "card", "Card"
        TRANSFER = "transfer", "Bank transfer"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense_date = models.DateField()
    category_label = models.CharField(max_length=100)
    payee_label = models.CharField(max_length=160, blank=True, default="")
    description = models.CharField(max_length=500)
    amount_rial = models.PositiveBigIntegerField()
    payment_method = models.CharField(max_length=12, choices=PaymentMethod.choices)
    payment_channel = models.ForeignKey(
        PaymentChannel,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="clinic_expenses",
    )
    payment_reference = models.CharField(max_length=120, blank=True, default="")
    source_key = models.CharField(max_length=128)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_clinic_expenses",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-expense_date", "-created_at", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_expense_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(category_label__gt=""),
                name="fin_expense_category_required",
            ),
            models.CheckConstraint(
                condition=Q(description__gt=""),
                name="fin_expense_description_required",
            ),
            models.CheckConstraint(
                condition=Q(source_key__gt=""),
                name="fin_expense_source_key_required",
            ),
            models.CheckConstraint(
                condition=(
                    Q(payment_method="card", payment_channel__isnull=False)
                    | Q(payment_method="transfer", payment_channel__isnull=False)
                    | Q(
                        payment_method__in=("cash", "other"),
                        payment_channel__isnull=True,
                    )
                ),
                name="fin_expense_channel_matches_method",
            ),
            models.UniqueConstraint(
                fields=("source_key",),
                name="fin_expense_source_key_uniq",
            ),
            models.UniqueConstraint(
                fields=("payment_reference",),
                condition=~Q(payment_reference=""),
                name="fin_expense_payment_ref_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=("expense_date", "id"), name="fin_expense_date_idx"),
            models.Index(
                fields=("category_label", "expense_date"),
                name="fin_expense_category_date_idx",
            ),
            models.Index(
                fields=("payment_method", "expense_date"),
                name="fin_expense_method_date_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.category_label}: {self.amount_rial} Rial"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Clinic expenses are append-only; use a reversal.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Clinic expenses are append-only; use a reversal.")


class ClinicExpenseReversal(models.Model):
    """Immutable partial or full reversal linked to its original clinic expense."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense = models.ForeignKey(
        ClinicExpense,
        on_delete=models.PROTECT,
        related_name="reversals",
    )
    reversal_date = models.DateField()
    amount_rial = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=500)
    source_key = models.CharField(max_length=128)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_clinic_expense_reversals",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("reversal_date", "created_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_expense_reversal_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(reason__gt=""),
                name="fin_expense_reversal_reason_required",
            ),
            models.CheckConstraint(
                condition=Q(source_key__gt=""),
                name="fin_expense_reversal_source_required",
            ),
            models.UniqueConstraint(
                fields=("source_key",),
                name="fin_expense_reversal_source_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=("expense", "reversal_date"),
                name="fin_exp_rev_expense_date_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"Reversal {self.amount_rial} Rial for {self.expense_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Clinic expense reversals are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Clinic expense reversals are append-only.")


class CashboxMovement(models.Model):
    """Append-only cash-on-hand ledger; card and bank movements are excluded."""

    class Direction(models.TextChoices):
        IN = "in", "Cash in"
        OUT = "out", "Cash out"

    class MovementType(models.TextChoices):
        PATIENT_RECEIPT = "patient_receipt", "Patient cash receipt"
        CLINIC_EXPENSE = "clinic_expense", "Clinic cash expense"
        EXPENSE_REVERSAL = "expense_reversal", "Cash expense reversal"
        OPENING_BALANCE = "opening_balance", "Opening cash balance"
        ADJUSTMENT = "adjustment", "Manual cash adjustment"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    direction = models.CharField(max_length=3, choices=Direction.choices)
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    amount_rial = models.PositiveBigIntegerField()
    source_key = models.CharField(max_length=160, unique=True)
    patient_payment = models.OneToOneField(
        PatientPaymentTender,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="cashbox_movement",
    )
    expense = models.OneToOneField(
        ClinicExpense,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="cashbox_movement",
    )
    expense_reversal = models.OneToOneField(
        ClinicExpenseReversal,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="cashbox_movement",
    )
    reason = models.CharField(max_length=500, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_cashbox_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_cashbox_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(direction__in=("in", "out")),
                name="fin_cashbox_direction_valid",
            ),
            models.CheckConstraint(
                condition=~Q(movement_type="opening_balance") | Q(direction="in"),
                name="fin_cashbox_opening_inflow",
            ),
            models.CheckConstraint(
                condition=(
                    Q(
                        movement_type="patient_receipt",
                        direction="in",
                        patient_payment__isnull=False,
                        expense__isnull=True,
                        expense_reversal__isnull=True,
                    )
                    | Q(
                        movement_type="clinic_expense",
                        direction="out",
                        patient_payment__isnull=True,
                        expense__isnull=False,
                        expense_reversal__isnull=True,
                    )
                    | Q(
                        movement_type="expense_reversal",
                        direction="in",
                        patient_payment__isnull=True,
                        expense__isnull=True,
                        expense_reversal__isnull=False,
                    )
                    | Q(
                        movement_type__in=("opening_balance", "adjustment"),
                        patient_payment__isnull=True,
                        expense__isnull=True,
                        expense_reversal__isnull=True,
                        reason__gt="",
                    )
                ),
                name="fin_cashbox_source_matches_type",
            ),
            models.CheckConstraint(
                condition=Q(source_key__gt=""),
                name="fin_cashbox_source_key_required",
            ),
        ]
        indexes = [
            models.Index(fields=("direction", "created_at"), name="fin_cashbox_direction_time_idx"),
            models.Index(fields=("movement_type", "created_at"), name="fin_cashbox_type_time_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.direction}: {self.amount_rial} Rial"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Cashbox movements are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Cashbox movements are append-only.")
