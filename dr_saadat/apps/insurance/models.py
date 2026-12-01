"""Insurer directory and effective-dated clinic insurance contracts."""

import uuid
from datetime import date

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower
from django.utils import timezone


class Insurer(models.Model):
    """An insurer organization; deactivation preserves all historical contracts."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=150, blank=True, default="")
    phone = models.CharField(max_length=32, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_insurers",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_insurers",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "pk")
        constraints = [
            models.UniqueConstraint(Lower("name"), name="insurance_insurer_name_ci_uniq"),
        ]
        indexes = [
            models.Index(fields=("is_active", "name"), name="insurance_insurer_active_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class InsuranceContract(models.Model):
    """A dated agreement with an insurer; active contracts are immutable."""

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        TERMINATED = "terminated", "Terminated"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    insurer = models.ForeignKey(
        Insurer,
        on_delete=models.PROTECT,
        related_name="contracts",
    )
    contract_number = models.CharField(max_length=64)
    name = models.CharField(max_length=200)
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_insurance_contracts",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_insurance_contracts",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-valid_from", "insurer__name", "contract_number")
        constraints = [
            models.UniqueConstraint(
                fields=("insurer", "contract_number"),
                name="ins_contract_number_uniq",
            ),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_to__gte=F("valid_from")),
                name="ins_contract_dates_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=("insurer", "status", "valid_from"),
                name="insurance_contract_state_idx",
            ),
            models.Index(
                fields=("status", "valid_to"),
                name="ins_contract_valid_to_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.insurer.code}/{self.contract_number} — {self.name}"

    def is_valid_on(self, on_date: date | None = None) -> bool:
        effective_date = on_date or timezone.localdate()
        return (
            self.status == self.Status.ACTIVE
            and self.insurer.is_active
            and self.valid_from <= effective_date
            and (self.valid_to is None or self.valid_to >= effective_date)
        )
