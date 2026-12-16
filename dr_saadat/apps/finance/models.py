"""Append-only patient ledger and its rebuildable balance projection."""

import uuid
from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from dr_saadat.apps.clinic.application.timezone import clinic_localdate
from dr_saadat.apps.finance.extra_models import CashboxMovement as CashboxMovement
from dr_saadat.apps.finance.extra_models import ClinicExpense as ClinicExpense
from dr_saadat.apps.finance.extra_models import ClinicExpenseReversal as ClinicExpenseReversal
from dr_saadat.apps.finance.extra_models import PatientPaymentTender as PatientPaymentTender
from dr_saadat.apps.finance.extra_models import PaymentChannel as PaymentChannel


class PatientAccount(models.Model):
    """Fast patient-balance projection; ledger entries remain authoritative."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient = models.OneToOneField(
        "patients.Patient",
        on_delete=models.PROTECT,
        related_name="financial_account",
    )
    # Positive means the patient owes the clinic; negative means patient credit.
    balance_rial = models.BigIntegerField(default=0)
    last_posted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("patient__file_number", "pk")

    def __str__(self) -> str:
        return f"{self.patient.file_number}: {self.balance_rial} Rial"


class PatientLedgerEntry(models.Model):
    """Immutable financial event; the signed delta is calculated by the service."""

    class EntryType(models.TextChoices):
        OBLIGATION = "obligation", "Patient obligation"
        RECEIPT = "receipt", "Payment receipt"
        DISCOUNT = "discount", "Discount / write-off"
        CREDIT = "credit", "Patient credit"
        REFUND = "refund", "Patient credit refund"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        PatientAccount,
        on_delete=models.PROTECT,
        related_name="entries",
    )
    entry_type = models.CharField(max_length=16, choices=EntryType.choices)
    amount_rial = models.PositiveBigIntegerField()
    balance_delta_rial = models.BigIntegerField()
    source_key = models.CharField(max_length=128, blank=True, default="")
    description = models.CharField(max_length=250, blank=True, default="")
    reason = models.CharField(max_length=500, blank=True, default="")
    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="patient_ledger_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        permissions = [
            ("apply_patient_discount", "Can apply patient discounts"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_ledger_amount_positive",
            ),
            models.CheckConstraint(
                condition=~Q(entry_type="discount") | ~Q(reason=""),
                name="fin_ledger_discount_reason_required",
            ),
            models.CheckConstraint(
                condition=~Q(entry_type="refund") | ~Q(reason=""),
                name="fin_ledger_refund_reason_required",
            ),
            models.CheckConstraint(
                condition=(
                    Q(entry_type__in=("obligation", "refund"), balance_delta_rial=F("amount_rial"))
                    | Q(
                        entry_type__in=("receipt", "discount", "credit"),
                        balance_delta_rial=-F("amount_rial"),
                    )
                ),
                name="fin_ledger_delta_matches_type",
            ),
            models.UniqueConstraint(
                fields=("source_key",),
                condition=~Q(source_key=""),
                name="fin_ledger_source_key_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=("account", "created_at"), name="fin_ledger_account_time_idx"),
            models.Index(fields=("entry_type", "created_at"), name="fin_ledger_type_time_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.account.patient.file_number}: {self.entry_type} {self.amount_rial} Rial"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Patient ledger entries are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Patient ledger entries are append-only.")


class PatientLedgerAllocation(models.Model):
    """Append-only settlement link from a patient credit/receipt to an obligation."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    credit_entry = models.ForeignKey(
        PatientLedgerEntry,
        on_delete=models.PROTECT,
        related_name="allocations_as_credit",
    )
    obligation_entry = models.ForeignKey(
        PatientLedgerEntry,
        on_delete=models.PROTECT,
        related_name="allocations_as_obligation",
    )
    amount_rial = models.PositiveBigIntegerField()
    source_key = models.CharField(max_length=128, blank=True, default="")
    allocated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="patient_ledger_allocations",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_ledger_alloc_amount_positive",
            ),
            models.UniqueConstraint(
                fields=("source_key",),
                condition=~Q(source_key=""),
                name="fin_ledger_alloc_source_key_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=("credit_entry", "created_at"), name="fin_ledger_alloc_credit_idx"),
            models.Index(
                fields=("obligation_entry", "created_at"),
                name="fin_ledger_alloc_oblig_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.amount_rial} Rial allocation"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Patient ledger allocations are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Patient ledger allocations are append-only.")


class PatientZeroReceipt(models.Model):
    """Immutable zero-value receipt; it never creates patient credit or a ledger movement."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        PatientAccount,
        on_delete=models.PROTECT,
        related_name="zero_receipts",
    )
    cash_amount_rial = models.PositiveBigIntegerField(default=0)
    card_amount_rial = models.PositiveBigIntegerField(default=0)
    net_amount_rial = models.PositiveBigIntegerField(default=0)
    reason = models.CharField(max_length=500)
    source_key = models.CharField(max_length=128, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="patient_zero_receipts",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        permissions = [
            ("create_zero_receipt", "Can create patient zero receipts"),
            ("view_zero_receipt", "Can view patient zero receipts"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(cash_amount_rial=0, card_amount_rial=0, net_amount_rial=0),
                name="fin_zero_receipt_amounts_zero",
            ),
            models.CheckConstraint(
                condition=Q(reason__gt=""),
                name="fin_zero_receipt_reason_required",
            ),
            models.UniqueConstraint(
                fields=("source_key",),
                condition=~Q(source_key=""),
                name="fin_zero_receipt_source_key_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=("account", "created_at"), name="fin_zero_receipt_account_idx"),
        ]

    def __str__(self) -> str:
        return f"Zero receipt for {self.account.patient.file_number}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Patient zero receipts are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Patient zero receipts are append-only.")


class PatientInstallmentPlan(models.Model):
    """Stable identity for an immutable, revisioned patient installment schedule."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    account = models.ForeignKey(
        PatientAccount,
        on_delete=models.PROTECT,
        related_name="installment_plans",
    )
    # Historical plans keep their original obligation; new plans reserve account debt.
    obligation_entry = models.ForeignKey(
        PatientLedgerEntry,
        on_delete=models.PROTECT,
        related_name="installment_plans",
        null=True,
        blank=True,
    )
    creation_key = models.CharField(max_length=128, blank=True, default="")
    # NULL preserves the full-obligation principal of historical plans.
    principal_rial = models.PositiveBigIntegerField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_installment_plans",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(principal_rial__isnull=True) | Q(principal_rial__gt=0),
                name="fin_installment_plan_principal_positive",
            ),
            models.UniqueConstraint(
                fields=("obligation_entry",),
                name="fin_installment_plan_obligation_uniq",
            ),
            models.CheckConstraint(
                condition=Q(obligation_entry__isnull=False)
                | (Q(principal_rial__isnull=False) & ~Q(creation_key="")),
                name="fin_account_plan_has_principal_key",
            ),
            models.UniqueConstraint(
                fields=("account", "creation_key"),
                condition=~Q(creation_key=""),
                name="fin_account_plan_creation_key_uniq",
            ),
        ]
        permissions = [
            ("create_installment_plan", "Can create patient installment plans"),
            ("revise_installment_plan", "Can revise patient installment plans"),
            ("allocate_installment_payment", "Can allocate receipts to installments"),
            ("view_installment_plan", "Can view patient installment plans"),
        ]

    def __str__(self) -> str:
        return f"Installment plan for {self.obligation_entry_id or self.account_id}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Installment plan identity is immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Installment plan identity is immutable.")


class PatientInstallmentPlanRevision(models.Model):
    """Immutable snapshot of one approved installment schedule revision."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey(
        PatientInstallmentPlan,
        on_delete=models.PROTECT,
        related_name="revisions",
    )
    revision_number = models.PositiveIntegerField()
    down_payment_rial = models.PositiveBigIntegerField(default=0)
    down_payment_allocation = models.ForeignKey(
        PatientLedgerAllocation,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="installment_plan_down_payments",
    )
    installment_count = models.PositiveSmallIntegerField()
    reason = models.CharField(max_length=500, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_installment_plan_revisions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("plan", "revision_number")
        constraints = [
            models.UniqueConstraint(
                fields=("plan", "revision_number"),
                name="fin_installment_revision_number_uniq",
            ),
            models.CheckConstraint(
                condition=Q(installment_count__gt=0),
                name="fin_installment_revision_count_positive",
            ),
        ]

    def __str__(self) -> str:
        return f"Installment plan {self.plan_id}, revision {self.revision_number}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Installment plan revisions are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Installment plan revisions are append-only.")


class PatientInstallment(models.Model):
    """One due item in an immutable installment plan revision."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    revision = models.ForeignKey(
        PatientInstallmentPlanRevision,
        on_delete=models.PROTECT,
        related_name="installments",
    )
    sequence = models.PositiveSmallIntegerField()
    amount_rial = models.PositiveBigIntegerField()
    due_date = models.DateField()
    carried_paid_amount_rial = models.PositiveBigIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("sequence", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("revision", "sequence"),
                name="fin_installment_sequence_uniq",
            ),
            models.CheckConstraint(
                condition=Q(sequence__gt=0),
                name="fin_installment_sequence_positive",
            ),
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_installment_amount_positive",
            ),
            models.CheckConstraint(
                condition=Q(carried_paid_amount_rial__lte=models.F("amount_rial")),
                name="fin_installment_carried_paid_lte_amount",
            ),
        ]

    def __str__(self) -> str:
        return f"Installment {self.sequence}: {self.amount_rial} Rial due {self.due_date}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Installment schedule rows are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Installment schedule rows are append-only.")

    @property
    def paid_amount_rial(self) -> int:
        allocated = self.payments.aggregate(total=models.Sum("amount_rial"))["total"] or 0
        return self.carried_paid_amount_rial + allocated

    @property
    def cancelled_amount_rial(self) -> int:
        try:
            return self.cancellation.cancelled_amount_rial
        except PatientInstallmentCancellation.DoesNotExist:
            return 0

    @property
    def remaining_amount_rial(self) -> int:
        return 0 if self.cancelled_amount_rial else self.amount_rial - self.paid_amount_rial

    @property
    def status(self) -> str:
        if self.cancelled_amount_rial:
            return "cancelled"
        if self.remaining_amount_rial == 0:
            return "paid"
        if self.paid_amount_rial:
            return "partial"
        if self.due_date < clinic_localdate():
            return "overdue"
        return "unpaid"


class PatientInstallmentCancellation(models.Model):
    """Release the unpaid reservation without changing the schedule or ledger."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    installment = models.OneToOneField(
        PatientInstallment, on_delete=models.PROTECT, related_name="cancellation"
    )
    cancelled_amount_rial = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=500)
    cancelled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(cancelled_amount_rial__gt=0) & ~Q(reason=""),
                name="fin_installment_cancellation_valid",
            ),
        ]

    def __str__(self) -> str:
        return (
            f"Cancellation of installment {self.installment_id}: {self.cancelled_amount_rial} Rial"
        )


class PatientInstallmentPayment(models.Model):
    """Append-only mapping of a ledger allocation onto a specific installment."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    installment = models.ForeignKey(
        PatientInstallment,
        on_delete=models.PROTECT,
        related_name="payments",
    )
    ledger_allocation = models.ForeignKey(
        PatientLedgerAllocation,
        on_delete=models.PROTECT,
        related_name="installment_payments",
    )
    amount_rial = models.PositiveBigIntegerField()
    source_key = models.CharField(max_length=128, blank=True, default="")
    allocated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="patient_installment_payments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_installment_payment_amount_positive",
            ),
            models.UniqueConstraint(
                fields=("source_key",),
                condition=~Q(source_key=""),
                name="fin_installment_payment_source_uniq",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.amount_rial} Rial installment payment"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Installment payment allocations are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Installment payment allocations are append-only.")
