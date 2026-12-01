"""Insurer directory and effective-dated clinic insurance contracts."""

import uuid
from datetime import date
from decimal import Decimal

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
    franchise_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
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
            models.CheckConstraint(
                condition=Q(franchise_percent__gte=0) & Q(franchise_percent__lte=100),
                name="ins_contract_franchise_pct_valid",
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


class TariffCategory(models.Model):
    """A manageable group for clinic treatment tariffs."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=150)
    description = models.TextField(blank=True, default="")
    sort_order = models.PositiveSmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_tariff_categories",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_tariff_categories",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("sort_order", "name", "pk")
        constraints = [
            models.UniqueConstraint(Lower("name"), name="ins_tariff_cat_name_ci_uniq"),
        ]
        indexes = [
            models.Index(
                fields=("is_active", "sort_order"),
                name="ins_tariff_cat_active_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class Tariff(models.Model):
    """A stable clinic service identity with separately versioned prices."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=64, unique=True)
    name = models.CharField(max_length=250)
    category = models.ForeignKey(
        TariffCategory,
        on_delete=models.PROTECT,
        related_name="tariffs",
    )
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_tariffs",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_tariffs",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("category__sort_order", "name", "pk")
        indexes = [
            models.Index(
                fields=("category", "is_active"),
                name="ins_tariff_category_active_idx",
            ),
            models.Index(fields=("is_active", "code"), name="ins_tariff_active_code_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"


class TariffVersion(models.Model):
    """An immutable Rial price valid over an inclusive date interval."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tariff = models.ForeignKey(
        Tariff,
        on_delete=models.PROTECT,
        related_name="versions",
    )
    version_number = models.PositiveIntegerField()
    price_rial = models.PositiveBigIntegerField()
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_tariff_versions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-version_number",)
        constraints = [
            models.UniqueConstraint(
                fields=("tariff", "version_number"),
                name="ins_tariff_version_number_uniq",
            ),
            models.UniqueConstraint(
                fields=("tariff", "valid_from"),
                name="ins_tariff_version_start_uniq",
            ),
            models.CheckConstraint(
                condition=Q(version_number__gte=1),
                name="ins_tariff_ver_num_positive",
            ),
            models.CheckConstraint(
                condition=Q(valid_to__isnull=True) | Q(valid_to__gte=F("valid_from")),
                name="ins_tariff_version_dates_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=("tariff", "valid_from", "valid_to"),
                name="ins_tariff_version_dates_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.tariff.code} v{self.version_number}"

    def is_valid_on(self, on_date: date | None = None) -> bool:
        effective_date = on_date or timezone.localdate()
        return self.valid_from <= effective_date and (
            self.valid_to is None or self.valid_to >= effective_date
        )


class InsuranceService(models.Model):
    """An insurer-owned service code and title, independent of clinic tariffs."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    insurer = models.ForeignKey(
        Insurer,
        on_delete=models.PROTECT,
        related_name="insurance_services",
    )
    code = models.CharField(max_length=64)
    title = models.CharField(max_length=250)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_insurance_services",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_insurance_services",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("title", "code", "pk")
        constraints = [
            models.UniqueConstraint(
                F("insurer_id"),
                Lower("code"),
                name="ins_service_insurer_code_ci_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=("insurer", "is_active", "title"),
                name="ins_service_active_title_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.insurer.code}/{self.code} — {self.title}"


class TariffInsuranceServiceMapping(models.Model):
    """Connect a clinic tariff to an insurer-owned service code."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tariff = models.ForeignKey(
        Tariff,
        on_delete=models.PROTECT,
        related_name="insurance_service_mappings",
    )
    insurance_service = models.ForeignKey(
        InsuranceService,
        on_delete=models.PROTECT,
        related_name="tariff_mappings",
    )
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_tariff_insurance_mappings",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_tariff_insurance_mappings",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("tariff__code", "insurance_service__insurer__code", "insurance_service__code")
        constraints = [
            models.UniqueConstraint(
                fields=("tariff", "insurance_service"),
                condition=Q(is_active=True),
                name="ins_tariff_service_active_uniq",
            ),
        ]
        indexes = [
            models.Index(
                fields=("tariff", "is_active"),
                name="ins_tariff_map_tariff_idx",
            ),
            models.Index(
                fields=("insurance_service", "is_active"),
                name="ins_tariff_map_service_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.tariff.code} → {self.insurance_service.code}"
