"""Doctor and staff profiles owned by the workforce bounded context."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class Doctor(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    license_number = models.CharField(max_length=64, blank=True, default="")
    specialty = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_doctors"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="updated_doctors"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("last_name", "first_name", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("license_number",),
                condition=~models.Q(license_number=""),
                name="workforce_doctor_license_uniq",
            ),
        ]
        indexes = [models.Index(fields=("is_active", "last_name"), name="workforce_doc_active_idx")]

    def __str__(self) -> str:
        return f"Dr. {self.first_name} {self.last_name}".strip()


class StaffMember(models.Model):
    """Operational staff identity, intentionally separate from authentication roles."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        INACTIVE = "inactive", "Inactive"
        ON_LEAVE = "on_leave", "On leave"
        TERMINATED = "terminated", "Terminated"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name = models.CharField(max_length=160)
    phone = models.CharField(max_length=20, blank=True)
    mobile = models.CharField(max_length=20, blank=True)
    position_code = models.CharField(max_length=80)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ACTIVE)
    start_date = models.DateField(null=True, blank=True)
    end_date = models.DateField(null=True, blank=True)
    linked_user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="staff_member",
        null=True,
        blank=True,
    )
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_staff_members",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="updated_staff_members",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("full_name", "pk")
        indexes = [models.Index(fields=("status", "full_name"), name="workforce_staff_status_idx")]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__isnull=True)
                | Q(start_date__isnull=True)
                | Q(end_date__gte=F("start_date")),
                name="workforce_staff_dates_valid",
            )
        ]

    def __str__(self) -> str:
        return self.full_name


class StaffCompensationTerm(models.Model):
    """Effective-dated compensation agreement; revisions are new records."""

    class CompensationModel(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        HOURLY = "hourly", "Hourly"
        PER_SHIFT = "per_shift", "Per shift"
        FIXED_PLUS_COMMISSION = "fixed_plus_commission", "Fixed plus commission"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    staff = models.ForeignKey(
        StaffMember,
        on_delete=models.PROTECT,
        related_name="compensation_terms",
    )
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    compensation_model = models.CharField(
        max_length=32,
        choices=CompensationModel.choices,
    )
    base_amount_rial = models.PositiveBigIntegerField(default=0)
    hourly_amount_rial = models.PositiveBigIntegerField(default=0)
    per_shift_amount_rial = models.PositiveBigIntegerField(default=0)
    overtime_multiplier = models.DecimalField(
        max_digits=6,
        decimal_places=3,
        default="1.400",
    )
    reason = models.CharField(max_length=500)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_staff_compensation_terms",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("staff_id", "-effective_from", "pk")
        indexes = [
            models.Index(
                fields=("staff", "-effective_from"),
                name="workforce_comp_staff_eff_idx",
            )
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True)
                | Q(effective_to__gte=F("effective_from")),
                name="workforce_comp_dates_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    compensation_model__in=[
                        "monthly",
                        "hourly",
                        "per_shift",
                        "fixed_plus_commission",
                    ]
                ),
                name="workforce_comp_model_valid",
            ),
            models.CheckConstraint(
                condition=Q(overtime_multiplier__gte=1)
                & Q(overtime_multiplier__lte=5),
                name="workforce_comp_overtime_valid",
            ),
            models.CheckConstraint(
                condition=Q(compensation_model="hourly", hourly_amount_rial__gt=0)
                | ~Q(compensation_model="hourly"),
                name="workforce_comp_hourly_rate_valid",
            ),
            models.CheckConstraint(
                condition=Q(compensation_model="per_shift", per_shift_amount_rial__gt=0)
                | ~Q(compensation_model="per_shift"),
                name="workforce_comp_shift_rate_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.staff.full_name}: {self.compensation_model} from {self.effective_from}"
