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
        FIXED = "fixed", "Fixed monthly"
        FIXED_OVERTIME = "fixed_overtime", "Fixed plus overtime"
        HOURLY = "hourly", "Hourly"
        SHIFT = "shift", "Per shift"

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
    overtime_rate_rial = models.PositiveBigIntegerField(default=0)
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
                condition=Q(effective_to__isnull=True) | Q(effective_to__gte=F("effective_from")),
                name="workforce_comp_dates_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    compensation_model__in=[
                        "fixed",
                        "fixed_overtime",
                        "hourly",
                        "shift",
                    ]
                ),
                name="workforce_comp_model_valid",
            ),
            models.UniqueConstraint(
                fields=("staff", "effective_from"),
                name="workforce_comp_staff_eff_from_uniq",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.staff.full_name}: {self.compensation_model} from {self.effective_from}"


class StaffShift(models.Model):
    """Immutable attendance record; corrections are explicit void events."""

    class AttendanceState(models.TextChoices):
        PRESENT = "present", "Present"
        ABSENT = "absent", "Absent"
        LATE = "late", "Late"
        LEAVE = "leave", "Leave"
        HOLIDAY = "holiday", "Holiday"

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="shifts")
    staff_name_snapshot = models.CharField(max_length=160)
    work_date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()
    attendance_state = models.CharField(max_length=12, choices=AttendanceState.choices)
    overtime_minutes = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.APPROVED)
    notes = models.CharField(max_length=2000, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_staff_shifts")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-work_date", "-created_at")
        indexes = [models.Index(fields=("staff", "-work_date"), name="workforce_shift_staff_date_idx")]
        constraints = [
            models.CheckConstraint(condition=~Q(start_time=F("end_time")), name="workforce_shift_time_diff"),
            models.CheckConstraint(condition=Q(overtime_minutes__lte=1440), name="workforce_shift_overtime_max"),
            models.CheckConstraint(
                condition=Q(attendance_state__in=["present", "absent", "late", "leave", "holiday"]),
                name="workforce_shift_attendance_valid",
            ),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Staff shifts are immutable; record a correction event.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Staff shifts are immutable; record a correction event.")


class ShiftDoctorAssignment(models.Model):
    shift = models.ForeignKey(StaffShift, on_delete=models.PROTECT, related_name="doctor_assignments")
    doctor = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="assigned_doctor_shifts")
    assignment_order = models.PositiveSmallIntegerField()
    doctor_name_snapshot = models.CharField(max_length=160)

    class Meta:
        ordering = ("assignment_order",)
        constraints = [
            models.UniqueConstraint(fields=("shift", "doctor"), name="workforce_shift_doctor_uniq"),
            models.UniqueConstraint(fields=("shift", "assignment_order"), name="workforce_shift_doctor_order_uniq"),
            models.CheckConstraint(condition=Q(assignment_order__gt=0), name="workforce_shift_doctor_order_positive"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Shift assignments are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Shift assignments are immutable.")


class StaffShiftVoidEvent(models.Model):
    shift = models.OneToOneField(StaffShift, on_delete=models.PROTECT, related_name="void_event")
    reason = models.CharField(max_length=1000)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="voided_staff_shifts")
    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Shift correction events are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Shift correction events are immutable.")


class PayrollAdjustment(models.Model):
    class Direction(models.TextChoices):
        ADDITION = "addition", "Addition"
        DEDUCTION = "deduction", "Deduction"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="payroll_adjustments")
    period_key = models.CharField(max_length=7)
    direction = models.CharField(max_length=10, choices=Direction.choices)
    category_code = models.CharField(max_length=80)
    amount_rial = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=1000)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_payroll_adjustments")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [models.Index(fields=("staff", "period_key"), name="workforce_adj_staff_period_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(amount_rial__gt=0), name="workforce_adj_amount_positive"),
            models.CheckConstraint(condition=Q(period_key__regex=r"^\\d{4}-(0[1-9]|1[0-2])$"), name="workforce_adj_period_valid"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Payroll adjustments are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Payroll adjustments are immutable.")


class PayrollPeriod(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        ISSUED = "issued", "Issued"
        CLOSED = "closed", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    period_key = models.CharField(max_length=7, unique=True)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_payroll_periods")
    created_at = models.DateTimeField(auto_now_add=True)
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="issued_payroll_periods")
    issued_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-start_date",)
        constraints = [
            models.CheckConstraint(condition=Q(end_date__gte=F("start_date")), name="workforce_payroll_period_dates_valid"),
            models.CheckConstraint(condition=Q(status__in=["draft", "issued", "closed"]), name="workforce_payroll_period_status_valid"),
            models.CheckConstraint(
                condition=(Q(status="draft", issued_at__isnull=True, issued_by__isnull=True)
                           | Q(status__in=["issued", "closed"], issued_at__isnull=False, issued_by__isnull=False)),
                name="workforce_payroll_period_issue_state_valid",
            ),
            models.CheckConstraint(condition=Q(period_key__regex=r"^\\d{4}-(0[1-9]|1[0-2])$"), name="workforce_payroll_period_key_valid"),
        ]


class PayrollStatement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    period = models.ForeignKey(PayrollPeriod, on_delete=models.PROTECT, related_name="statements")
    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="payroll_statements")
    revision = models.PositiveSmallIntegerField(default=1)
    staff_name_snapshot = models.CharField(max_length=160)
    position_snapshot = models.CharField(max_length=80)
    compensation_snapshot = models.JSONField()
    attendance_snapshot = models.JSONField()
    lines_snapshot = models.JSONField()
    gross_amount_rial = models.PositiveBigIntegerField()
    deduction_amount_rial = models.PositiveBigIntegerField()
    net_amount_rial = models.PositiveBigIntegerField()
    issued_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="issued_payroll_statements")
    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("staff_name_snapshot",)
        constraints = [
            models.UniqueConstraint(fields=("period", "staff", "revision"), name="workforce_statement_revision_uniq"),
            models.CheckConstraint(condition=Q(revision__gt=0), name="workforce_statement_revision_positive"),
            models.CheckConstraint(condition=Q(net_amount_rial=F("gross_amount_rial") - F("deduction_amount_rial")), name="workforce_statement_net_valid"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Payroll statements are immutable; issue a new revision.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Payroll statements are immutable.")


class PayrollPayment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        CARD = "card", "Card"
        TRANSFER = "transfer", "Transfer"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    statement = models.ForeignKey(PayrollStatement, on_delete=models.PROTECT, related_name="payments")
    amount_rial = models.PositiveBigIntegerField()
    payment_method = models.CharField(max_length=10, choices=Method.choices)
    tracking_reference = models.CharField(max_length=120, blank=True)
    payment_date = models.DateField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recorded_payroll_payments")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("payment_date", "created_at")
        constraints = [models.CheckConstraint(condition=Q(amount_rial__gt=0), name="workforce_payroll_payment_positive")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Payroll payments are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Payroll payments are immutable.")


class StaffAdvance(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        SETTLED = "settled", "Settled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="advances")
    amount_rial = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=500)
    issued_date = models.DateField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="issued_staff_advances")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-issued_date",)
        constraints = [models.CheckConstraint(condition=Q(amount_rial__gt=0), name="workforce_advance_amount_positive")]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Staff advances are immutable; record repayments.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Staff advances are immutable.")


class StaffAdvanceRepayment(models.Model):
    advance = models.ForeignKey(StaffAdvance, on_delete=models.PROTECT, related_name="repayments")
    amount_rial = models.PositiveBigIntegerField()
    payroll_statement = models.ForeignKey(PayrollStatement, on_delete=models.PROTECT, null=True, blank=True, related_name="advance_repayments")
    repayment_date = models.DateField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recorded_advance_repayments")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(amount_rial__gt=0), name="workforce_advance_repayment_positive"),
            models.CheckConstraint(condition=Q(period_key__regex=r"^\\d{4}-(0[1-9]|1[0-2])$"), name="workforce_advance_repayment_period_valid"),
        ]

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Advance repayments are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Advance repayments are immutable.")
