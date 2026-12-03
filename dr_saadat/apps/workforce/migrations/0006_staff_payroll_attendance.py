"""Add immutable staff attendance, payroll, adjustments and staged payments."""

import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q

PERMISSIONS = [
    ("staff.shift.view", "Can view staff shifts and attendance"),
    ("staff.shift.manage", "Can record staff shifts and attendance"),
    ("staff.shift.correct", "Can void and correct staff shifts"),
    ("payroll.adjustment.manage", "Can record payroll additions and deductions"),
    ("payroll.period.manage", "Can create and issue payroll periods"),
    ("payroll.statement.view", "Can view payroll statements"),
    ("payroll.payment.record", "Can record staged payroll payments"),
    ("payroll.advance.manage", "Can issue staff advances and record repayments"),
]


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    database = schema_editor.connection.alias
    for code, description in PERMISSIONS:
        permission_model.objects.using(database).get_or_create(
            code=code, defaults={"description": description}
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code__in=[code for code, _ in PERMISSIONS]
    ).delete()


APPEND_ONLY_SQL = """
CREATE OR REPLACE FUNCTION workforce_prevent_payroll_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'WORKFORCE_PAYROLL_HISTORY_IS_APPEND_ONLY' USING ERRCODE = '23514';
END;
$$;
CREATE TRIGGER workforce_shift_append_only BEFORE UPDATE OR DELETE ON workforce_staffshift
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_shift_assignment_append_only BEFORE UPDATE OR DELETE ON workforce_shiftdoctorassignment
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_shift_void_append_only BEFORE UPDATE OR DELETE ON workforce_staffshiftvoidevent
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_adjustment_append_only BEFORE UPDATE OR DELETE ON workforce_payrolladjustment
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_statement_append_only BEFORE UPDATE OR DELETE ON workforce_payrollstatement
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_payment_append_only BEFORE UPDATE OR DELETE ON workforce_payrollpayment
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_advance_append_only BEFORE UPDATE OR DELETE ON workforce_staffadvance
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_advance_repayment_append_only BEFORE UPDATE OR DELETE ON workforce_staffadvancerepayment
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
"""

SHIFT_GUARD_SQL = """
CREATE FUNCTION workforce_staff_shift_insert_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM workforce_staffmember WHERE id = NEW.staff_id FOR UPDATE;
    IF EXISTS (
        SELECT 1
          FROM workforce_staffshift existing
         WHERE existing.staff_id = NEW.staff_id
           AND existing.status IN ('pending', 'approved')
           AND NOT EXISTS (
               SELECT 1 FROM workforce_staffshiftvoidevent voided
                WHERE voided.shift_id = existing.id
           )
           AND tsrange(
               existing.work_date + existing.start_time,
               existing.work_date + existing.end_time
                   + CASE WHEN existing.end_time <= existing.start_time
                          THEN interval '1 day' ELSE interval '0 day' END,
               '[)'
           ) && tsrange(
               NEW.work_date + NEW.start_time,
               NEW.work_date + NEW.end_time
                   + CASE WHEN NEW.end_time <= NEW.start_time
                          THEN interval '1 day' ELSE interval '0 day' END,
               '[)'
           )
    ) THEN
        RAISE EXCEPTION 'STAFF_SHIFT_OVERLAPS_EXISTING_SHIFT' USING ERRCODE = '23P01';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER workforce_staff_shift_insert_guard
BEFORE INSERT ON workforce_staffshift
FOR EACH ROW EXECUTE FUNCTION workforce_staff_shift_insert_guard();
"""

SHIFT_DOCTOR_ASSIGNMENT_GUARD_SQL = """
CREATE FUNCTION workforce_shift_doctor_assignment_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    shift_state TEXT;
    assignment_count INTEGER;
BEGIN
    SELECT attendance_state INTO shift_state
      FROM workforce_staffshift
     WHERE id = NEW.shift_id
     FOR UPDATE;
    IF shift_state NOT IN ('present', 'late') THEN
        RAISE EXCEPTION 'SHIFT_DOCTOR_ASSIGNMENT_REQUIRES_ATTENDANCE' USING ERRCODE = '23514';
    END IF;
    SELECT count(*) INTO assignment_count
      FROM workforce_shiftdoctorassignment
     WHERE shift_id = NEW.shift_id;
    IF assignment_count >= 2 THEN
        RAISE EXCEPTION 'SHIFT_DOCTOR_ASSIGNMENT_LIMIT_EXCEEDED' USING ERRCODE = '23514';
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM workforce_doctor
         WHERE id = NEW.doctor_id AND is_active = TRUE
    ) THEN
        RAISE EXCEPTION 'SHIFT_DOCTOR_MUST_BE_ACTIVE' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER workforce_shift_doctor_assignment_guard
BEFORE INSERT ON workforce_shiftdoctorassignment
FOR EACH ROW EXECUTE FUNCTION workforce_shift_doctor_assignment_guard();
"""

REVERSE_SHIFT_DOCTOR_ASSIGNMENT_GUARD_SQL = """
DROP TRIGGER IF EXISTS workforce_shift_doctor_assignment_guard ON workforce_shiftdoctorassignment;
DROP FUNCTION IF EXISTS workforce_shift_doctor_assignment_guard();
"""

PAYROLL_PERIOD_GUARD_SQL = """
CREATE FUNCTION workforce_payroll_period_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'PAYROLL_PERIOD_IS_IMMUTABLE' USING ERRCODE = '23514';
    END IF;
    IF NEW.period_key IS DISTINCT FROM OLD.period_key
       OR NEW.start_date IS DISTINCT FROM OLD.start_date
       OR NEW.end_date IS DISTINCT FROM OLD.end_date
       OR NEW.created_by_id IS DISTINCT FROM OLD.created_by_id
       OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
        RAISE EXCEPTION 'PAYROLL_PERIOD_DEFINITION_IS_IMMUTABLE' USING ERRCODE = '23514';
    END IF;
    IF OLD.status = 'draft' AND NEW.status = 'issued'
       AND NEW.issued_by_id IS NOT NULL AND NEW.issued_at IS NOT NULL THEN
        RETURN NEW;
    END IF;
    IF OLD.status = 'issued' AND NEW.status = 'closed'
       AND NEW.issued_by_id IS NOT DISTINCT FROM OLD.issued_by_id
       AND NEW.issued_at IS NOT DISTINCT FROM OLD.issued_at THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'INVALID_PAYROLL_PERIOD_TRANSITION' USING ERRCODE = '23514';
END;
$$;
CREATE TRIGGER workforce_payroll_period_guard
BEFORE UPDATE OR DELETE ON workforce_payrollperiod
FOR EACH ROW EXECUTE FUNCTION workforce_payroll_period_guard();
"""

REVERSE_PAYROLL_PERIOD_GUARD_SQL = """
DROP TRIGGER IF EXISTS workforce_payroll_period_guard ON workforce_payrollperiod;
DROP FUNCTION IF EXISTS workforce_payroll_period_guard();
"""

REVERSE_SHIFT_GUARD_SQL = """
DROP TRIGGER IF EXISTS workforce_staff_shift_insert_guard ON workforce_staffshift;
DROP FUNCTION IF EXISTS workforce_staff_shift_insert_guard();
"""

REVERSE_APPEND_ONLY_SQL = """
DROP TRIGGER IF EXISTS workforce_advance_repayment_append_only ON workforce_staffadvancerepayment;
DROP TRIGGER IF EXISTS workforce_advance_append_only ON workforce_staffadvance;
DROP TRIGGER IF EXISTS workforce_payment_append_only ON workforce_payrollpayment;
DROP TRIGGER IF EXISTS workforce_statement_append_only ON workforce_payrollstatement;
DROP TRIGGER IF EXISTS workforce_adjustment_append_only ON workforce_payrolladjustment;
DROP TRIGGER IF EXISTS workforce_shift_void_append_only ON workforce_staffshiftvoidevent;
DROP TRIGGER IF EXISTS workforce_shift_assignment_append_only ON workforce_shiftdoctorassignment;
DROP TRIGGER IF EXISTS workforce_shift_append_only ON workforce_staffshift;
DROP FUNCTION IF EXISTS workforce_prevent_payroll_mutation();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0006_fin15_reversal_authorization_and_transfer_reference"),
        ("identity", "0003_organization_permissions"),
        ("workforce", "0005_staff_compensation_terms"),
    ]

    operations = [
        migrations.CreateModel(
            name="StaffShift",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        primary_key=True, default=uuid.uuid4, editable=False, serialize=False
                    ),
                ),
                ("staff_name_snapshot", models.CharField(max_length=160)),
                ("work_date", models.DateField()),
                ("start_time", models.TimeField()),
                ("end_time", models.TimeField()),
                (
                    "attendance_state",
                    models.CharField(
                        max_length=12,
                        choices=[
                            ("present", "Present"),
                            ("absent", "Absent"),
                            ("late", "Late"),
                            ("leave", "Leave"),
                            ("holiday", "Holiday"),
                        ],
                    ),
                ),
                ("overtime_minutes", models.PositiveSmallIntegerField(default=0)),
                (
                    "status",
                    models.CharField(
                        max_length=12,
                        default="approved",
                        choices=[
                            ("pending", "Pending"),
                            ("approved", "Approved"),
                            ("rejected", "Rejected"),
                        ],
                    ),
                ),
                ("notes", models.CharField(max_length=2000, blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        to=settings.AUTH_USER_MODEL,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_staff_shifts",
                    ),
                ),
                (
                    "staff",
                    models.ForeignKey(
                        to="workforce.staffmember",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="shifts",
                    ),
                ),
            ],
            options={"ordering": ("-work_date", "-created_at")},
        ),
        migrations.AddIndex(
            model_name="staffshift",
            index=models.Index(
                fields=["staff", "-work_date"], name="workforce_shift_staff_date_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="staffshift",
            constraint=models.CheckConstraint(
                condition=~Q(start_time=F("end_time")), name="workforce_shift_time_diff"
            ),
        ),
        migrations.AddConstraint(
            model_name="staffshift",
            constraint=models.CheckConstraint(
                condition=Q(overtime_minutes__lte=1440), name="workforce_shift_overtime_max"
            ),
        ),
        migrations.AddConstraint(
            model_name="staffshift",
            constraint=models.CheckConstraint(
                condition=Q(attendance_state__in=["present", "absent", "late", "leave", "holiday"]),
                name="workforce_shift_attendance_valid",
            ),
        ),
        migrations.CreateModel(
            name="ShiftDoctorAssignment",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        primary_key=True, serialize=False, auto_created=True, verbose_name="ID"
                    ),
                ),
                ("assignment_order", models.PositiveSmallIntegerField()),
                ("doctor_name_snapshot", models.CharField(max_length=160)),
                (
                    "doctor",
                    models.ForeignKey(
                        to="workforce.doctor",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="assigned_doctor_shifts",
                    ),
                ),
                (
                    "shift",
                    models.ForeignKey(
                        to="workforce.staffshift",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="doctor_assignments",
                    ),
                ),
            ],
            options={"ordering": ("assignment_order",)},
        ),
        migrations.AddConstraint(
            model_name="shiftdoctorassignment",
            constraint=models.UniqueConstraint(
                fields=("shift", "doctor"), name="workforce_shift_doctor_uniq"
            ),
        ),
        migrations.AddConstraint(
            model_name="shiftdoctorassignment",
            constraint=models.UniqueConstraint(
                fields=("shift", "assignment_order"), name="workforce_shift_doctor_order_uniq"
            ),
        ),
        migrations.AddConstraint(
            model_name="shiftdoctorassignment",
            constraint=models.CheckConstraint(
                condition=Q(assignment_order__gt=0), name="workforce_shift_doctor_order_positive"
            ),
        ),
        migrations.CreateModel(
            name="StaffShiftVoidEvent",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        primary_key=True, serialize=False, auto_created=True, verbose_name="ID"
                    ),
                ),
                ("reason", models.CharField(max_length=1000)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        to=settings.AUTH_USER_MODEL,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="voided_staff_shifts",
                    ),
                ),
                (
                    "shift",
                    models.OneToOneField(
                        to="workforce.staffshift",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="void_event",
                    ),
                ),
            ],
        ),
        migrations.CreateModel(
            name="PayrollAdjustment",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        primary_key=True, default=uuid.uuid4, editable=False, serialize=False
                    ),
                ),
                ("period_key", models.CharField(max_length=7)),
                (
                    "direction",
                    models.CharField(
                        max_length=10,
                        choices=[("addition", "Addition"), ("deduction", "Deduction")],
                    ),
                ),
                ("category_code", models.CharField(max_length=80)),
                ("amount_rial", models.PositiveBigIntegerField()),
                ("reason", models.CharField(max_length=1000)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        to=settings.AUTH_USER_MODEL,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_payroll_adjustments",
                    ),
                ),
                (
                    "staff",
                    models.ForeignKey(
                        to="workforce.staffmember",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="payroll_adjustments",
                    ),
                ),
            ],
            options={"ordering": ("created_at",)},
        ),
        migrations.AddIndex(
            model_name="payrolladjustment",
            index=models.Index(
                fields=["staff", "period_key"], name="workforce_adj_staff_period_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="payrolladjustment",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_adj_amount_positive"
            ),
        ),
        migrations.AddConstraint(
            model_name="payrolladjustment",
            constraint=models.CheckConstraint(
                condition=Q(period_key__regex=r"^\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_adj_period_valid",
            ),
        ),
        migrations.CreateModel(
            name="PayrollPeriod",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        primary_key=True, default=uuid.uuid4, editable=False, serialize=False
                    ),
                ),
                ("period_key", models.CharField(max_length=7, unique=True)),
                ("start_date", models.DateField()),
                ("end_date", models.DateField()),
                (
                    "status",
                    models.CharField(
                        max_length=10,
                        default="draft",
                        choices=[("draft", "Draft"), ("issued", "Issued"), ("closed", "Closed")],
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        to=settings.AUTH_USER_MODEL,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_payroll_periods",
                    ),
                ),
                (
                    "issued_by",
                    models.ForeignKey(
                        to=settings.AUTH_USER_MODEL,
                        on_delete=django.db.models.deletion.PROTECT,
                        null=True,
                        blank=True,
                        related_name="issued_payroll_periods",
                    ),
                ),
                ("issued_at", models.DateTimeField(null=True, blank=True)),
            ],
            options={"ordering": ("-start_date",)},
        ),
        migrations.AddConstraint(
            model_name="payrollperiod",
            constraint=models.CheckConstraint(
                condition=Q(end_date__gte=F("start_date")),
                name="workforce_payroll_period_dates_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="payrollperiod",
            constraint=models.CheckConstraint(
                condition=Q(status__in=["draft", "issued", "closed"]),
                name="workforce_payroll_period_status_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="payrollperiod",
            constraint=models.CheckConstraint(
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
        ),
        migrations.AddConstraint(
            model_name="payrollperiod",
            constraint=models.CheckConstraint(
                condition=Q(period_key__regex=r"^\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_payroll_period_key_valid",
            ),
        ),
        migrations.CreateModel(
            name="PayrollStatement",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        primary_key=True, default=uuid.uuid4, editable=False, serialize=False
                    ),
                ),
                ("revision", models.PositiveSmallIntegerField(default=1)),
                ("staff_name_snapshot", models.CharField(max_length=160)),
                ("position_snapshot", models.CharField(max_length=80)),
                ("compensation_snapshot", models.JSONField()),
                ("attendance_snapshot", models.JSONField()),
                ("lines_snapshot", models.JSONField()),
                ("gross_amount_rial", models.PositiveBigIntegerField()),
                ("deduction_amount_rial", models.PositiveBigIntegerField()),
                ("net_amount_rial", models.PositiveBigIntegerField()),
                ("issued_at", models.DateTimeField(auto_now_add=True)),
                (
                    "issued_by",
                    models.ForeignKey(
                        to=settings.AUTH_USER_MODEL,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="issued_payroll_statements",
                    ),
                ),
                (
                    "period",
                    models.ForeignKey(
                        to="workforce.payrollperiod",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="statements",
                    ),
                ),
                (
                    "staff",
                    models.ForeignKey(
                        to="workforce.staffmember",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="payroll_statements",
                    ),
                ),
            ],
            options={"ordering": ("staff_name_snapshot",)},
        ),
        migrations.AddIndex(
            model_name="payrollstatement",
            index=models.Index(fields=["period", "staff"], name="workforce_stmt_period_idx"),
        ),
        migrations.AddConstraint(
            model_name="payrollstatement",
            constraint=models.UniqueConstraint(
                fields=("period", "staff", "revision"), name="workforce_statement_revision_uniq"
            ),
        ),
        migrations.AddConstraint(
            model_name="payrollstatement",
            constraint=models.CheckConstraint(
                condition=Q(revision__gt=0), name="workforce_statement_revision_positive"
            ),
        ),
        migrations.AddConstraint(
            model_name="payrollstatement",
            constraint=models.CheckConstraint(
                condition=Q(net_amount_rial=F("gross_amount_rial") - F("deduction_amount_rial")),
                name="workforce_statement_net_valid",
            ),
        ),
        migrations.CreateModel(
            name="PayrollPayment",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        primary_key=True, default=uuid.uuid4, editable=False, serialize=False
                    ),
                ),
                ("amount_rial", models.PositiveBigIntegerField()),
                (
                    "payment_method",
                    models.CharField(
                        max_length=10,
                        choices=[
                            ("cash", "Cash"),
                            ("card", "Card"),
                            ("transfer", "Transfer"),
                            ("other", "Other"),
                        ],
                    ),
                ),
                ("tracking_reference", models.CharField(max_length=120, blank=True)),
                ("payment_date", models.DateField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        to=settings.AUTH_USER_MODEL,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="recorded_payroll_payments",
                    ),
                ),
                (
                    "expense",
                    models.OneToOneField(
                        to="finance.clinicexpense",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="staff_payroll_payment",
                    ),
                ),
                (
                    "statement",
                    models.ForeignKey(
                        to="workforce.payrollstatement",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="payments",
                    ),
                ),
            ],
            options={"ordering": ("payment_date", "created_at")},
        ),
        migrations.AddIndex(
            model_name="payrollpayment",
            index=models.Index(
                fields=["statement", "payment_date"], name="workforce_payment_stmt_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="payrollpayment",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_payroll_payment_positive"
            ),
        ),
        migrations.CreateModel(
            name="StaffAdvance",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        primary_key=True, default=uuid.uuid4, editable=False, serialize=False
                    ),
                ),
                ("amount_rial", models.PositiveBigIntegerField()),
                ("reason", models.CharField(max_length=500)),
                ("issued_date", models.DateField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        to=settings.AUTH_USER_MODEL,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="issued_staff_advances",
                    ),
                ),
                (
                    "staff",
                    models.ForeignKey(
                        to="workforce.staffmember",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="advances",
                    ),
                ),
            ],
            options={"ordering": ("-issued_date",)},
        ),
        migrations.AddConstraint(
            model_name="staffadvance",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_advance_amount_positive"
            ),
        ),
        migrations.CreateModel(
            name="StaffAdvanceRepayment",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        primary_key=True, serialize=False, auto_created=True, verbose_name="ID"
                    ),
                ),
                ("amount_rial", models.PositiveBigIntegerField()),
                ("repayment_date", models.DateField()),
                ("period_key", models.CharField(max_length=7)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "advance",
                    models.ForeignKey(
                        to="workforce.staffadvance",
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="repayments",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        to=settings.AUTH_USER_MODEL,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="recorded_advance_repayments",
                    ),
                ),
                (
                    "payroll_statement",
                    models.ForeignKey(
                        to="workforce.payrollstatement",
                        on_delete=django.db.models.deletion.PROTECT,
                        null=True,
                        blank=True,
                        related_name="advance_repayments",
                    ),
                ),
            ],
        ),
        migrations.AddIndex(
            model_name="staffadvancerepayment",
            index=models.Index(
                fields=["advance", "repayment_date"], name="workforce_adv_repay_date_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="staffadvancerepayment",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_advance_repayment_positive"
            ),
        ),
        migrations.AddConstraint(
            model_name="staffadvancerepayment",
            constraint=models.CheckConstraint(
                condition=Q(period_key__regex=r"^\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_advance_repayment_period_valid",
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
        migrations.RunSQL(APPEND_ONLY_SQL, REVERSE_APPEND_ONLY_SQL),
        migrations.RunSQL(SHIFT_GUARD_SQL, REVERSE_SHIFT_GUARD_SQL),
        migrations.RunSQL(
            SHIFT_DOCTOR_ASSIGNMENT_GUARD_SQL, REVERSE_SHIFT_DOCTOR_ASSIGNMENT_GUARD_SQL
        ),
        migrations.RunSQL(PAYROLL_PERIOD_GUARD_SQL, REVERSE_PAYROLL_PERIOD_GUARD_SQL),
    ]
