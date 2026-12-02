"""Append-only patient ledger and its rebuildable balance projection."""

import uuid
from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q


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
    metadata = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="patient_ledger_entries",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_ledger_amount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(entry_type="obligation", balance_delta_rial=F("amount_rial"))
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
