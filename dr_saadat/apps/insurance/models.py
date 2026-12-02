"""Insurer directory and effective-dated clinic insurance contracts."""

import uuid
from datetime import date
from decimal import Decimal
from typing import Any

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


class InsuranceTariffVersion(models.Model):
    """A complete, immutable tariff catalogue version owned by one insurer."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    insurer = models.ForeignKey(
        Insurer,
        on_delete=models.PROTECT,
        related_name="tariff_versions",
    )
    version_number = models.PositiveIntegerField()
    is_active = models.BooleanField(default=False)
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_insurance_tariff_versions",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-version_number",)
        constraints = [
            models.UniqueConstraint(
                fields=("insurer", "version_number"),
                name="ins_tariff_ver_insurer_num_uniq",
            ),
            models.UniqueConstraint(
                fields=("insurer",),
                condition=Q(is_active=True),
                name="ins_tariff_one_active_per_insurer",
            ),
            models.CheckConstraint(
                condition=Q(version_number__gte=1),
                name="ins_insurer_tariff_ver_positive",
            ),
        ]
        indexes = [
            models.Index(
                fields=("insurer", "is_active", "-version_number"),
                name="ins_tariff_ver_active_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.insurer.code} tariff v{self.version_number}"


class InsuranceTariffItem(models.Model):
    """One insurer-facing service and its price inside a tariff version."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    tariff_version = models.ForeignKey(
        InsuranceTariffVersion,
        on_delete=models.PROTECT,
        related_name="items",
    )
    code = models.CharField(max_length=64)
    description = models.CharField(max_length=500)
    price_rial = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("code", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("tariff_version", "code"),
                name="ins_tariff_item_version_code_uniq",
            ),
            models.CheckConstraint(
                condition=Q(price_rial__gte=0),
                name="ins_tariff_item_price_nonnegative",
            ),
        ]
        indexes = [
            models.Index(
                fields=("tariff_version", "code"),
                name="ins_tariff_item_code_idx",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.code} — {self.description}"


class InsuranceReferral(models.Model):
    """A fixed Rial capacity issued to one patient by one insurer."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    patient_id = models.UUIDField(db_index=True)
    # insurer is authoritative; contract is retained only for legacy referral history.
    insurer = models.ForeignKey(
        Insurer,
        on_delete=models.PROTECT,
        related_name="referrals",
    )
    contract = models.ForeignKey(
        InsuranceContract,
        on_delete=models.PROTECT,
        related_name="referrals",
        null=True,
        blank=True,
    )
    expires_at = models.DateField(null=True, blank=True)
    referral_number = models.CharField(max_length=64)
    policy_number = models.CharField(max_length=64, blank=True, default="")
    cap_amount_rial = models.PositiveBigIntegerField()
    franchise_percent = models.DecimalField(max_digits=5, decimal_places=2)
    notes = models.TextField(blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="sent_insurance_referrals",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_insurance_referrals",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("contract", "referral_number"),
                condition=Q(contract__isnull=False),
                name="ins_ref_contract_number_uniq",
            ),
            models.UniqueConstraint(
                fields=("insurer", "referral_number"),
                condition=Q(contract__isnull=True),
                name="ins_ref_insurer_number_uniq",
            ),
            models.CheckConstraint(
                condition=Q(cap_amount_rial__gte=0),
                name="ins_ref_cap_nonnegative",
            ),
            models.CheckConstraint(
                condition=Q(franchise_percent__gte=0) & Q(franchise_percent__lte=100),
                name="ins_ref_franchise_pct_valid",
            ),
            models.CheckConstraint(
                condition=Q(sent_at__isnull=True, sent_by__isnull=True)
                | Q(sent_at__isnull=False, sent_by__isnull=False),
                name="ins_ref_sent_actor_consistent",
            ),
        ]
        indexes = [
            models.Index(fields=("patient_id", "created_at"), name="ins_ref_patient_date_idx"),
            models.Index(fields=("insurer", "sent_at"), name="ins_ref_insurer_sent_idx"),
            models.Index(fields=("expires_at", "sent_at"), name="ins_ref_expiry_sent_idx"),
        ]

    def __str__(self) -> str:
        insurer_code = self.insurer.code if self.insurer_id else "unknown"
        return f"{insurer_code}/{self.referral_number}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        contract = self.contract if self.contract_id is not None else None
        if contract is not None:
            if self.insurer_id is None:
                self.insurer_id = contract.insurer_id
            if self.expires_at is None:
                self.expires_at = contract.valid_to
        super().save(*args, **kwargs)

    @property
    def expiry_date(self) -> date | None:
        return self.expires_at

    @property
    def is_sent(self) -> bool:
        return self.sent_at is not None

    def alerts(self, on_date: date | None = None) -> list[str]:
        """Informational alerts shown only until this referral is sent."""
        if self.is_sent:
            return []
        today = on_date or timezone.localdate()
        result = []
        created_date = timezone.localdate(self.created_at)
        if (today - created_date).days >= 20:
            result.append("created_20_days")
        if self.expires_at is not None:
            remaining = (self.expires_at - today).days
            if remaining <= 10:
                result.append("contract_ends_within_10_days")
        return result


class InsuranceReferralStatusHistory(models.Model):
    """Append-only audit trail for sending and reverting a referral."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    referral = models.ForeignKey(
        InsuranceReferral, on_delete=models.PROTECT, related_name="status_history"
    )
    action = models.CharField(max_length=16, choices=(("sent", "Sent"), ("reverted", "Reverted")))
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="insurance_referral_events"
    )
    changed_at = models.DateTimeField(auto_now_add=True)
    note = models.CharField(max_length=250, blank=True, default="")

    class Meta:
        ordering = ("changed_at", "pk")
        indexes = [
            models.Index(fields=("referral", "changed_at"), name="ins_ref_hist_time_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.referral_id}: {self.action}"



class InsuranceClaimBatch(models.Model):
    """Immutable submission envelope for one insurer and submission date."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    insurer = models.ForeignKey(Insurer, on_delete=models.PROTECT, related_name="claim_batches")
    batch_number = models.CharField(max_length=32)
    submitted_on = models.DateField()
    idempotency_key = models.UUIDField()
    request_fingerprint = models.CharField(max_length=64)
    notes = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_insurance_claim_batches",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-submitted_on", "-created_at", "-pk")
        constraints = [
            models.UniqueConstraint(
                fields=("insurer", "batch_number"), name="ins_claim_batch_num_uniq"
            ),
            models.UniqueConstraint(
                fields=("insurer", "idempotency_key"), name="ins_claim_batch_idem_uniq"
            ),
        ]
        indexes = [
            models.Index(
                fields=("insurer", "-submitted_on"), name="ins_claim_batch_date_idx"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.insurer.code}/{self.batch_number}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Insurance claim batches are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Insurance claim batches are immutable.")


class InsuranceClaim(models.Model):
    """Immutable insurer-facing snapshot of one completed treatment item."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending review"
        PARTIAL = "partial", "Partially reviewed"
        ACCEPTED = "accepted", "Fully accepted"
        REJECTED = "rejected", "Fully rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    batch = models.ForeignKey(
        InsuranceClaimBatch, on_delete=models.PROTECT, related_name="claims"
    )
    # Cross-module reference only: clinical owns the treatment item and its lifecycle.
    treatment_item_id = models.UUIDField(unique=True)
    treatment_session_id = models.UUIDField()
    patient_id = models.UUIDField(db_index=True)
    session_number = models.CharField(max_length=12)
    session_date = models.DateField()
    tooth_details_snapshot = models.JSONField(default=list, blank=True)
    insurance_service_snapshot = models.JSONField(default=dict, blank=True)
    referral = models.ForeignKey(
        InsuranceReferral, on_delete=models.PROTECT, related_name="claims"
    )
    referral_number_snapshot = models.CharField(max_length=64)
    treatment_code_snapshot = models.CharField(max_length=64, blank=True, default="")
    treatment_name_snapshot = models.CharField(max_length=250)
    treatment_price_snapshot = models.DecimalField(max_digits=14, decimal_places=2)
    insurance_only = models.BooleanField(default=False)
    claimed_amount_rial = models.DecimalField(max_digits=14, decimal_places=2)
    accepted_amount_rial = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    rejected_amount_rial = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(claimed_amount_rial__gt=0),
                name="ins_claim_amount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(accepted_amount_rial__gte=0)
                    & Q(rejected_amount_rial__gte=0)
                    & Q(
                        accepted_amount_rial__lte=F("claimed_amount_rial")
                        - F("rejected_amount_rial")
                    )
                ),
                name="ins_claim_review_within_amount",
            ),
        ]
        indexes = [
            models.Index(fields=("batch", "status"), name="ins_claim_batch_status_idx"),
            models.Index(fields=("referral", "created_at"), name="ins_claim_ref_date_idx"),
            models.Index(fields=("patient_id", "session_date"), name="ins_claim_patient_date_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.batch.batch_number}/{self.treatment_item_id}"

    @property
    def remaining_amount_rial(self) -> Decimal:
        return self.claimed_amount_rial - self.accepted_amount_rial - self.rejected_amount_rial

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            update_fields = kwargs.get("update_fields")
            allowed_fields = {"accepted_amount_rial", "rejected_amount_rial", "status"}
            if update_fields is None or not set(update_fields).issubset(allowed_fields):
                raise ValueError("Insurance claim snapshots are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Insurance claim snapshots are immutable.")


class InsuranceClaimReview(models.Model):
    """Append-only insurer review event; partial decisions accumulate under a claim lock."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    claim = models.ForeignKey(InsuranceClaim, on_delete=models.PROTECT, related_name="reviews")
    review_number = models.PositiveIntegerField()
    accepted_amount_rial = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    rejected_amount_rial = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    reason = models.TextField()
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="insurance_claim_reviews",
    )
    reviewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("review_number", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("claim", "review_number"), name="ins_claim_review_num_uniq"
            ),
            models.CheckConstraint(
                condition=(
                    Q(accepted_amount_rial__gte=0)
                    & Q(rejected_amount_rial__gte=0)
                    & (
                        Q(accepted_amount_rial__gt=0)
                        | Q(rejected_amount_rial__gt=0)
                    )
                ),
                name="ins_claim_review_amount_valid",
            ),
        ]
        indexes = [
            models.Index(fields=("claim", "reviewed_at"), name="ins_claim_review_date_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.claim_id}: review {self.review_number}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise ValueError("Insurance claim reviews are append-only.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> tuple[int, dict[str, int]]:
        raise ValueError("Insurance claim reviews are append-only.")
