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
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_staff_shifts"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-work_date", "-created_at")
        indexes = [
            models.Index(fields=("staff", "-work_date"), name="workforce_shift_staff_date_idx")
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(start_time=F("end_time")), name="workforce_shift_time_diff"
            ),
            models.CheckConstraint(
                condition=Q(overtime_minutes__lte=1440), name="workforce_shift_overtime_max"
            ),
            models.CheckConstraint(
                condition=Q(attendance_state__in=["present", "absent", "late", "leave", "holiday"]),
                name="workforce_shift_attendance_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.staff_name_snapshot} - {self.work_date}"


class ShiftDoctorAssignment(models.Model):
    shift = models.ForeignKey(
        StaffShift, on_delete=models.PROTECT, related_name="doctor_assignments"
    )
    doctor = models.ForeignKey(
        Doctor, on_delete=models.PROTECT, related_name="assigned_doctor_shifts"
    )
    assignment_order = models.PositiveSmallIntegerField()
    doctor_name_snapshot = models.CharField(max_length=160)

    class Meta:
        ordering = ("assignment_order",)
        constraints = [
            models.UniqueConstraint(fields=("shift", "doctor"), name="workforce_shift_doctor_uniq"),
            models.UniqueConstraint(
                fields=("shift", "assignment_order"), name="workforce_shift_doctor_order_uniq"
            ),
            models.CheckConstraint(
                condition=Q(assignment_order__gt=0), name="workforce_shift_doctor_order_positive"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.doctor_name_snapshot} - {self.shift_id}"


class StaffShiftVoidEvent(models.Model):
    shift = models.OneToOneField(StaffShift, on_delete=models.PROTECT, related_name="void_event")
    reason = models.CharField(max_length=1000)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="voided_staff_shifts"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return f"Void event for shift {self.shift_id}"


class PayrollAdjustment(models.Model):
    class Direction(models.TextChoices):
        ADDITION = "addition", "Addition"
        DEDUCTION = "deduction", "Deduction"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    staff = models.ForeignKey(
        StaffMember, on_delete=models.PROTECT, related_name="payroll_adjustments"
    )
    period_key = models.CharField(max_length=7)
    direction = models.CharField(max_length=10, choices=Direction.choices)
    category_code = models.CharField(max_length=80)
    amount_rial = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=1000)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_payroll_adjustments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        indexes = [
            models.Index(fields=("staff", "period_key"), name="workforce_adj_staff_period_idx")
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_adj_amount_positive"
            ),
            models.CheckConstraint(
                condition=Q(period_key__regex=r"^\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_adj_period_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.staff.full_name} - {self.period_key} - {self.direction}"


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
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_payroll_periods"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="issued_payroll_periods",
    )
    issued_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-start_date",)
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="workforce_payroll_period_dates_valid",
            ),
            models.CheckConstraint(
                condition=Q(status__in=["draft", "issued", "closed"]),
                name="workforce_payroll_period_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    Q(status="draft", issued_at__isnull=True, issued_by__isnull=True)
                    | Q(
                        status__in=["issued", "closed"],
                        issued_at__isnull=False,
                        issued_by__isnull=False,
                    )
                ),
                name="workforce_payroll_period_issue_state_valid",
            ),
            models.CheckConstraint(
                condition=Q(period_key__regex=r"^\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_payroll_period_key_valid",
            ),
        ]

    def __str__(self) -> str:
        return self.period_key


class PayrollStatement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    period = models.ForeignKey(PayrollPeriod, on_delete=models.PROTECT, related_name="statements")
    staff = models.ForeignKey(
        StaffMember, on_delete=models.PROTECT, related_name="payroll_statements"
    )
    revision = models.PositiveSmallIntegerField(default=1)
    supersedes = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="revisions"
    )
    staff_name_snapshot = models.CharField(max_length=160)
    position_snapshot = models.CharField(max_length=80)
    compensation_snapshot = models.JSONField()
    attendance_snapshot = models.JSONField()
    lines_snapshot = models.JSONField()
    gross_amount_rial = models.PositiveBigIntegerField()
    deduction_amount_rial = models.PositiveBigIntegerField()
    net_amount_rial = models.PositiveBigIntegerField()
    issued_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="issued_payroll_statements"
    )
    issued_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("staff_name_snapshot",)
        indexes = [models.Index(fields=("period", "staff"), name="workforce_stmt_period_idx")]
        constraints = [
            models.UniqueConstraint(
                fields=("period", "staff", "revision"), name="workforce_statement_revision_uniq"
            ),
            models.CheckConstraint(
                condition=Q(revision__gt=0), name="workforce_statement_revision_positive"
            ),
            models.CheckConstraint(
                condition=Q(net_amount_rial=F("gross_amount_rial") - F("deduction_amount_rial")),
                name="workforce_statement_net_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.staff_name_snapshot} - {self.period.period_key}"


class PayrollPayment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        CARD = "card", "Card"
        TRANSFER = "transfer", "Transfer"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    statement = models.ForeignKey(
        PayrollStatement, on_delete=models.PROTECT, related_name="payments"
    )
    expense = models.OneToOneField(
        "finance.ClinicExpense",
        on_delete=models.PROTECT,
        related_name="staff_payroll_payment",
    )
    amount_rial = models.PositiveBigIntegerField()
    payment_method = models.CharField(max_length=10, choices=Method.choices)
    tracking_reference = models.CharField(max_length=120, blank=True)
    payment_date = models.DateField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="recorded_payroll_payments"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("payment_date", "created_at")
        indexes = [
            models.Index(fields=("statement", "payment_date"), name="workforce_payment_stmt_idx")
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_payroll_payment_positive"
            )
        ]

    def __str__(self) -> str:
        return f"{self.statement_id} - {self.amount_rial}"


class StaffAdvance(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    expense = models.OneToOneField(
        "finance.ClinicExpense",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="staff_advance",
    )
    staff = models.ForeignKey(StaffMember, on_delete=models.PROTECT, related_name="advances")
    amount_rial = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=500)
    issued_date = models.DateField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="issued_staff_advances"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-issued_date",)
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_advance_amount_positive"
            )
        ]

    def __str__(self) -> str:
        return f"{self.staff.full_name} - {self.amount_rial}"


class StaffAdvanceRepayment(models.Model):
    advance = models.ForeignKey(StaffAdvance, on_delete=models.PROTECT, related_name="repayments")
    amount_rial = models.PositiveBigIntegerField()
    period_key = models.CharField(max_length=7)
    payroll_statement = models.ForeignKey(
        PayrollStatement,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="advance_repayments",
    )
    repayment_date = models.DateField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_advance_repayments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=("advance", "repayment_date"), name="workforce_adv_repay_date_idx")
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_advance_repayment_positive"
            ),
            models.CheckConstraint(
                condition=Q(period_key__regex=r"^\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_advance_repayment_period_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.advance_id} - {self.amount_rial}"


class PayrollStatementRevisionEvent(models.Model):
    """Append-only explanation linking a superseded statement to its replacement."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    previous_statement = models.OneToOneField(
        PayrollStatement, on_delete=models.PROTECT, related_name="revision_event"
    )
    replacement_statement = models.OneToOneField(
        PayrollStatement, on_delete=models.PROTECT, related_name="revision_source_event"
    )
    reason = models.CharField(max_length=1000)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="payroll_statement_revision_events",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(reason__gt=""), name="workforce_stmt_revision_reason_required"
            ),
        ]

    def __str__(self) -> str:
        return f"Statement revision {self.previous_statement_id} -> {self.replacement_statement_id}"


class DoctorCommissionRate(models.Model):
    """Effective-dated, immutable commission rates for one doctor."""

    class InsuranceBasis(models.TextChoices):
        PERFORMED_VALUE = "performed_value", "Performed insurance value"
        INSURER_RECEIVED = "insurer_received", "Insurer received"

    class Cadence(models.TextChoices):
        MONTHLY = "monthly", "Monthly"
        QUARTERLY = "quarterly", "Quarterly"
        MANUAL = "manual", "Manual"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT, related_name="commission_rates")
    effective_from = models.DateField()
    effective_to = models.DateField(null=True, blank=True)
    free_rate = models.DecimalField(max_digits=5, decimal_places=2)
    franchise_rate = models.DecimalField(max_digits=5, decimal_places=2)
    insurance_rate = models.DecimalField(max_digits=5, decimal_places=2)
    insurance_basis = models.CharField(max_length=24, choices=InsuranceBasis.choices)
    free_payout_cadence = models.CharField(max_length=12, choices=Cadence.choices)
    franchise_payout_cadence = models.CharField(max_length=12, choices=Cadence.choices)
    insurance_payout_cadence = models.CharField(max_length=12, choices=Cadence.choices)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_doctor_commission_rates",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("doctor_id", "-effective_from", "pk")
        indexes = [
            models.Index(fields=("doctor", "-effective_from"), name="workforce_comm_rate_eff_idx")
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("doctor", "effective_from"), name="workforce_comm_rate_doctor_start_uniq"
            ),
            models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gte=F("effective_from")),
                name="workforce_comm_rate_dates_valid",
            ),
            models.CheckConstraint(
                condition=Q(free_rate__gte=0, free_rate__lte=100)
                & Q(franchise_rate__gte=0, franchise_rate__lte=100)
                & Q(insurance_rate__gte=0, insurance_rate__lte=100),
                name="workforce_comm_rates_valid",
            ),
            models.CheckConstraint(
                condition=Q(insurance_basis__in=["performed_value", "insurer_received"])
                & Q(free_payout_cadence__in=["monthly", "quarterly", "manual"])
                & Q(franchise_payout_cadence__in=["monthly", "quarterly", "manual"])
                & Q(insurance_payout_cadence__in=["monthly", "quarterly", "manual"]),
                name="workforce_comm_rate_options_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.doctor} commission rates from {self.effective_from}"


class DoctorCommissionAccrual(models.Model):
    """Immutable commission earned from a completed treatment source."""

    class Bucket(models.TextChoices):
        FREE = "free", "Free"
        FRANCHISE = "franchise", "Franchise"
        INSURANCE = "insurance", "Insurance"

    class State(models.TextChoices):
        ACCRUED = "accrued", "Accrued"
        PARTIALLY_PAID = "partially_paid", "Partially paid"
        PAID = "paid", "Paid"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT, related_name="commission_accruals")
    bucket = models.CharField(max_length=12, choices=Bucket.choices)
    period_key = models.CharField(max_length=8)
    treatment_item_id = models.UUIDField()
    source_version = models.CharField(max_length=160)
    basis_amount_rial = models.PositiveBigIntegerField()
    applied_rate = models.DecimalField(max_digits=5, decimal_places=2)
    calculated_amount_rial = models.PositiveBigIntegerField()
    payout_cadence = models.CharField(max_length=12, choices=DoctorCommissionRate.Cadence.choices)
    source_snapshot = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-period_key", "doctor_id", "bucket", "id")
        constraints = [
            models.UniqueConstraint(
                fields=("doctor", "bucket", "period_key", "source_version"),
                name="workforce_comm_accrual_source_uniq",
            ),
            models.CheckConstraint(
                condition=Q(basis_amount_rial__gte=0), name="workforce_comm_basis_nonnegative"
            ),
            models.CheckConstraint(
                condition=Q(calculated_amount_rial__gte=0), name="workforce_comm_amount_nonnegative"
            ),
            models.CheckConstraint(
                condition=Q(applied_rate__gte=0, applied_rate__lte=100),
                name="workforce_comm_rate_valid",
            ),
            models.CheckConstraint(
                condition=Q(bucket__in=["free", "franchise", "insurance"])
                & Q(payout_cadence__in=["monthly", "quarterly", "manual"]),
                name="workforce_comm_accrual_options_valid",
            ),
            models.CheckConstraint(
                condition=Q(period_key__regex=r"^J?\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_comm_period_valid",
            ),
            models.CheckConstraint(
                condition=Q(source_version__gt=""), name="workforce_comm_source_version_required"
            ),
        ]
        indexes = [
            models.Index(
                fields=("doctor", "period_key", "bucket"), name="wf_comm_accrual_period_idx"
            ),
            models.Index(fields=("treatment_item_id",), name="workforce_comm_treatment_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.doctor} {self.bucket} commission for {self.period_key}"


class DoctorCommissionPayment(models.Model):
    class Method(models.TextChoices):
        CASH = "cash", "Cash"
        CARD = "card", "Card"
        TRANSFER = "transfer", "Transfer"
        OTHER = "other", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    doctor = models.ForeignKey(Doctor, on_delete=models.PROTECT, related_name="commission_payments")
    doctor_name_snapshot = models.CharField(max_length=200)
    period_key = models.CharField(max_length=8)
    payment_date = models.DateField()
    amount_rial = models.PositiveBigIntegerField()
    payment_method = models.CharField(max_length=10, choices=Method.choices)
    tracking_reference = models.CharField(max_length=120, blank=True, default="")
    expense = models.OneToOneField(
        "finance.ClinicExpense",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="doctor_commission_payment",
    )
    expense_reversal = models.OneToOneField(
        "finance.ClinicExpenseReversal",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="doctor_commission_payment_reversal",
    )
    reversal_reason = models.CharField(max_length=500, blank=True, default="")
    reverses_payment = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal_payments"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="recorded_doctor_commission_payments",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("payment_date", "created_at")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_comm_payment_positive"
            ),
            models.CheckConstraint(
                condition=Q(
                    reverses_payment__isnull=True,
                    reversal_reason="",
                    expense__isnull=False,
                    expense_reversal__isnull=True,
                )
                | Q(
                    reverses_payment__isnull=False,
                    reversal_reason__gt="",
                    expense__isnull=True,
                    expense_reversal__isnull=False,
                ),
                name="workforce_comm_reversal_reason_valid",
            ),
            models.CheckConstraint(
                condition=Q(payment_method__in=["cash", "card", "transfer", "other"]),
                name="workforce_comm_payment_method_valid",
            ),
            models.CheckConstraint(
                condition=Q(period_key__regex=r"^J?\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_comm_payment_period_valid",
            ),
        ]
        indexes = [
            models.Index(
                fields=("doctor", "period_key", "payment_date"), name="workforce_comm_payment_idx"
            )
        ]

    def __str__(self) -> str:
        return f"{self.doctor_name_snapshot} commission payment {self.amount_rial}"


class DoctorCommissionPaymentAllocation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payment = models.ForeignKey(
        DoctorCommissionPayment, on_delete=models.PROTECT, related_name="allocations"
    )
    accrual = models.ForeignKey(
        DoctorCommissionAccrual,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="allocations",
    )
    bucket = models.CharField(max_length=12, choices=DoctorCommissionAccrual.Bucket.choices)
    amount_rial = models.PositiveBigIntegerField()
    reverses_allocation = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversal_allocations"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "pk")
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_comm_alloc_positive"
            ),
            models.CheckConstraint(
                condition=Q(accrual__isnull=False, reverses_allocation__isnull=True)
                | Q(accrual__isnull=True, reverses_allocation__isnull=False),
                name="workforce_comm_alloc_source_valid",
            ),
            models.CheckConstraint(
                condition=Q(bucket__in=["free", "franchise", "insurance"]),
                name="workforce_comm_alloc_bucket_valid",
            ),
        ]
        indexes = [models.Index(fields=("accrual",), name="wf_comm_alloc_accrual_idx")]

    def __str__(self) -> str:
        return f"Commission allocation {self.amount_rial} for payment {self.payment_id}"
