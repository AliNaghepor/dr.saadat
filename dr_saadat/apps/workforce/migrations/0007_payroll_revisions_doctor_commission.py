"""Add immutable payroll revisions and doctor commission ledgers."""

import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q

PERMISSIONS = [
    ("payroll.statement.correct", "Can correct an unpaid payroll statement"),
    ("payroll.doctor.commission.view", "Can view doctor commission rates and accruals"),
    ("payroll.doctor.commission.manage", "Can manage doctor commission rates and accruals"),
    ("payroll.doctor.commission.pay", "Can record doctor commission payments"),
    ("payroll.doctor.commission.reverse", "Can reverse doctor commission payments"),
]


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    database = schema_editor.connection.alias
    for code, description in PERMISSIONS:
        permission_model.objects.using(database).get_or_create(
            code=code, defaults={"description": description}
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    apps.get_model("identity", "PermissionCode").objects.using(
        schema_editor.connection.alias
    ).filter(code__in=[code for code, _ in PERMISSIONS]).delete()


APPEND_ONLY_SQL = """
CREATE TRIGGER workforce_statement_revision_event_append_only
BEFORE UPDATE OR DELETE ON workforce_payrollstatementrevisionevent
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_doctor_commission_rate_append_only
BEFORE UPDATE OR DELETE ON workforce_doctorcommissionrate
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_doctor_commission_accrual_append_only
BEFORE UPDATE OR DELETE ON workforce_doctorcommissionaccrual
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_doctor_commission_payment_append_only
BEFORE UPDATE OR DELETE ON workforce_doctorcommissionpayment
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
CREATE TRIGGER workforce_doctor_commission_allocation_append_only
BEFORE UPDATE OR DELETE ON workforce_doctorcommissionpaymentallocation
FOR EACH ROW EXECUTE FUNCTION workforce_prevent_payroll_mutation();
"""

REVERSE_APPEND_ONLY_SQL = """
DROP TRIGGER IF EXISTS workforce_doctor_commission_allocation_append_only ON workforce_doctorcommissionpaymentallocation;
DROP TRIGGER IF EXISTS workforce_doctor_commission_payment_append_only ON workforce_doctorcommissionpayment;
DROP TRIGGER IF EXISTS workforce_doctor_commission_accrual_append_only ON workforce_doctorcommissionaccrual;
DROP TRIGGER IF EXISTS workforce_doctor_commission_rate_append_only ON workforce_doctorcommissionrate;
DROP TRIGGER IF EXISTS workforce_statement_revision_event_append_only ON workforce_payrollstatementrevisionevent;
"""

RATE_GUARD_SQL = """
CREATE FUNCTION workforce_doctor_commission_rate_insert_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM workforce_doctor WHERE id = NEW.doctor_id FOR UPDATE;
    IF EXISTS (
        SELECT 1 FROM workforce_doctorcommissionrate r
        WHERE r.doctor_id = NEW.doctor_id
          AND (r.effective_to IS NULL OR r.effective_to >= NEW.effective_from)
          AND (NEW.effective_to IS NULL OR r.effective_from <= NEW.effective_to)
          AND NOT (r.effective_to IS NULL AND NEW.effective_to IS NULL AND r.effective_from < NEW.effective_from)
    ) THEN
        RAISE EXCEPTION 'DOCTOR_COMMISSION_RATE_OVERLAP' USING ERRCODE = '23P01';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER workforce_doctor_commission_rate_insert_guard
BEFORE INSERT ON workforce_doctorcommissionrate
FOR EACH ROW EXECUTE FUNCTION workforce_doctor_commission_rate_insert_guard();
"""

REVERSE_RATE_GUARD_SQL = """
DROP TRIGGER IF EXISTS workforce_doctor_commission_rate_insert_guard ON workforce_doctorcommissionrate;
DROP FUNCTION IF EXISTS workforce_doctor_commission_rate_insert_guard();
"""

REVISION_GUARD_SQL = """
CREATE FUNCTION workforce_payroll_statement_revision_event_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
    previous_row RECORD;
    replacement_row RECORD;
BEGIN
    SELECT period_id, staff_id, revision
      INTO previous_row
      FROM workforce_payrollstatement
     WHERE id = NEW.previous_statement_id;
    SELECT period_id, staff_id, revision, supersedes_id
      INTO replacement_row
      FROM workforce_payrollstatement
     WHERE id = NEW.replacement_statement_id;
    IF previous_row IS NULL OR replacement_row IS NULL
       OR replacement_row.supersedes_id IS DISTINCT FROM NEW.previous_statement_id
       OR replacement_row.period_id IS DISTINCT FROM previous_row.period_id
       OR replacement_row.staff_id IS DISTINCT FROM previous_row.staff_id
       OR replacement_row.revision <> previous_row.revision + 1 THEN
        RAISE EXCEPTION 'INVALID_PAYROLL_STATEMENT_REVISION_LINK' USING ERRCODE = '23514';
    END IF;
    IF EXISTS (
        SELECT 1
          FROM workforce_payrollstatement s
          JOIN workforce_payrollpayment p ON p.statement_id = s.id
         WHERE s.period_id = previous_row.period_id
           AND s.staff_id = previous_row.staff_id
    ) THEN
        RAISE EXCEPTION 'PAID_PAYROLL_STATEMENT_CANNOT_BE_REVISED' USING ERRCODE = '23514';
    END IF;
    IF EXISTS (
        SELECT 1 FROM workforce_payrollstatement
         WHERE supersedes_id = NEW.previous_statement_id
           AND id <> NEW.replacement_statement_id
    ) THEN
        RAISE EXCEPTION 'PAYROLL_STATEMENT_ALREADY_SUPERSEDED' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER workforce_payroll_statement_revision_event_guard
BEFORE INSERT ON workforce_payrollstatementrevisionevent
FOR EACH ROW EXECUTE FUNCTION workforce_payroll_statement_revision_event_guard();

CREATE FUNCTION workforce_payroll_payment_current_revision_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM workforce_payrollstatement
         WHERE supersedes_id = NEW.statement_id
    ) THEN
        RAISE EXCEPTION 'PAYMENT_FOR_SUPERSEDED_PAYROLL_STATEMENT' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER workforce_payroll_payment_current_revision_guard
BEFORE INSERT ON workforce_payrollpayment
FOR EACH ROW EXECUTE FUNCTION workforce_payroll_payment_current_revision_guard();
"""

REVERSE_REVISION_GUARD_SQL = """
DROP TRIGGER IF EXISTS workforce_payroll_payment_current_revision_guard ON workforce_payrollpayment;
DROP FUNCTION IF EXISTS workforce_payroll_payment_current_revision_guard();
DROP TRIGGER IF EXISTS workforce_payroll_statement_revision_event_guard ON workforce_payrollstatementrevisionevent;
DROP FUNCTION IF EXISTS workforce_payroll_statement_revision_event_guard();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0006_fin15_reversal_authorization_and_transfer_reference"),
        ("identity", "0003_organization_permissions"),
        ("insurance", "0010_insurance_claims_and_receipts"),
        ("treatments", "0011_treatment_insurance_only_read_permission"),
        ("workforce", "0006_staff_payroll_attendance"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="payrollstatement",
            name="supersedes",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="revisions",
                to="workforce.payrollstatement",
            ),
        ),
        migrations.CreateModel(
            name="PayrollStatementRevisionEvent",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("reason", models.CharField(max_length=1000)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="payroll_statement_revision_events",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "previous_statement",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="revision_event",
                        to="workforce.payrollstatement",
                    ),
                ),
                (
                    "replacement_statement",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="revision_source_event",
                        to="workforce.payrollstatement",
                    ),
                ),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.AddConstraint(
            model_name="payrollstatementrevisionevent",
            constraint=models.CheckConstraint(
                condition=Q(reason__gt=""), name="workforce_stmt_revision_reason_required"
            ),
        ),
        migrations.CreateModel(
            name="DoctorCommissionRate",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("effective_from", models.DateField()),
                ("effective_to", models.DateField(blank=True, null=True)),
                ("free_rate", models.DecimalField(decimal_places=2, max_digits=5)),
                ("franchise_rate", models.DecimalField(decimal_places=2, max_digits=5)),
                ("insurance_rate", models.DecimalField(decimal_places=2, max_digits=5)),
                (
                    "insurance_basis",
                    models.CharField(
                        choices=[
                            ("performed_value", "Performed insurance value"),
                            ("insurer_received", "Insurer received"),
                        ],
                        max_length=24,
                    ),
                ),
                (
                    "free_payout_cadence",
                    models.CharField(
                        choices=[
                            ("monthly", "Monthly"),
                            ("quarterly", "Quarterly"),
                            ("manual", "Manual"),
                        ],
                        max_length=12,
                    ),
                ),
                (
                    "franchise_payout_cadence",
                    models.CharField(
                        choices=[
                            ("monthly", "Monthly"),
                            ("quarterly", "Quarterly"),
                            ("manual", "Manual"),
                        ],
                        max_length=12,
                    ),
                ),
                (
                    "insurance_payout_cadence",
                    models.CharField(
                        choices=[
                            ("monthly", "Monthly"),
                            ("quarterly", "Quarterly"),
                            ("manual", "Manual"),
                        ],
                        max_length=12,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_doctor_commission_rates",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "doctor",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="commission_rates",
                        to="workforce.doctor",
                    ),
                ),
            ],
            options={"ordering": ("doctor_id", "-effective_from", "pk")},
        ),
        migrations.AddIndex(
            model_name="doctorcommissionrate",
            index=models.Index(
                fields=["doctor", "-effective_from"], name="workforce_comm_rate_eff_idx"
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionrate",
            constraint=models.UniqueConstraint(
                fields=("doctor", "effective_from"), name="workforce_comm_rate_doctor_start_uniq"
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionrate",
            constraint=models.CheckConstraint(
                condition=Q(effective_to__isnull=True) | Q(effective_to__gte=F("effective_from")),
                name="workforce_comm_rate_dates_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionrate",
            constraint=models.CheckConstraint(
                condition=Q(free_rate__gte=0, free_rate__lte=100)
                & Q(franchise_rate__gte=0, franchise_rate__lte=100)
                & Q(insurance_rate__gte=0, insurance_rate__lte=100),
                name="workforce_comm_rates_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionrate",
            constraint=models.CheckConstraint(
                condition=Q(insurance_basis__in=["performed_value", "insurer_received"])
                & Q(free_payout_cadence__in=["monthly", "quarterly", "manual"])
                & Q(franchise_payout_cadence__in=["monthly", "quarterly", "manual"])
                & Q(insurance_payout_cadence__in=["monthly", "quarterly", "manual"]),
                name="workforce_comm_rate_options_valid",
            ),
        ),
        migrations.CreateModel(
            name="DoctorCommissionAccrual",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "bucket",
                    models.CharField(
                        choices=[
                            ("free", "Free"),
                            ("franchise", "Franchise"),
                            ("insurance", "Insurance"),
                        ],
                        max_length=12,
                    ),
                ),
                ("period_key", models.CharField(max_length=7)),
                ("treatment_item_id", models.UUIDField()),
                ("source_version", models.CharField(max_length=160)),
                ("basis_amount_rial", models.PositiveBigIntegerField()),
                ("applied_rate", models.DecimalField(decimal_places=2, max_digits=5)),
                ("calculated_amount_rial", models.PositiveBigIntegerField()),
                (
                    "payout_cadence",
                    models.CharField(
                        choices=[
                            ("monthly", "Monthly"),
                            ("quarterly", "Quarterly"),
                            ("manual", "Manual"),
                        ],
                        max_length=12,
                    ),
                ),
                ("source_snapshot", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "doctor",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="commission_accruals",
                        to="workforce.doctor",
                    ),
                ),
            ],
            options={"ordering": ("-period_key", "doctor_id", "bucket", "id")},
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionaccrual",
            constraint=models.UniqueConstraint(
                fields=("doctor", "bucket", "period_key", "source_version"),
                name="workforce_comm_accrual_source_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionaccrual",
            constraint=models.CheckConstraint(
                condition=Q(basis_amount_rial__gte=0), name="workforce_comm_basis_nonnegative"
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionaccrual",
            constraint=models.CheckConstraint(
                condition=Q(calculated_amount_rial__gte=0), name="workforce_comm_amount_nonnegative"
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionaccrual",
            constraint=models.CheckConstraint(
                condition=Q(applied_rate__gte=0, applied_rate__lte=100),
                name="workforce_comm_rate_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionaccrual",
            constraint=models.CheckConstraint(
                condition=Q(bucket__in=["free", "franchise", "insurance"])
                & Q(payout_cadence__in=["monthly", "quarterly", "manual"]),
                name="workforce_comm_accrual_options_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionaccrual",
            constraint=models.CheckConstraint(
                condition=Q(period_key__regex=r"^\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_comm_period_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionaccrual",
            constraint=models.CheckConstraint(
                condition=Q(source_version__gt=""), name="workforce_comm_source_version_required"
            ),
        ),
        migrations.AddIndex(
            model_name="doctorcommissionaccrual",
            index=models.Index(
                fields=["doctor", "period_key", "bucket"], name="wf_comm_accrual_period_idx"
            ),
        ),
        migrations.AddIndex(
            model_name="doctorcommissionaccrual",
            index=models.Index(fields=["treatment_item_id"], name="workforce_comm_treatment_idx"),
        ),
        migrations.CreateModel(
            name="DoctorCommissionPayment",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("doctor_name_snapshot", models.CharField(max_length=200)),
                ("period_key", models.CharField(max_length=7)),
                ("payment_date", models.DateField()),
                ("amount_rial", models.PositiveBigIntegerField()),
                (
                    "payment_method",
                    models.CharField(
                        choices=[
                            ("cash", "Cash"),
                            ("card", "Card"),
                            ("transfer", "Transfer"),
                            ("other", "Other"),
                        ],
                        max_length=10,
                    ),
                ),
                ("tracking_reference", models.CharField(blank=True, default="", max_length=120)),
                ("reversal_reason", models.CharField(blank=True, default="", max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="recorded_doctor_commission_payments",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "doctor",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="commission_payments",
                        to="workforce.doctor",
                    ),
                ),
                (
                    "expense",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="doctor_commission_payment",
                        to="finance.clinicexpense",
                    ),
                ),
                (
                    "expense_reversal",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="doctor_commission_payment_reversal",
                        to="finance.clinicexpensereversal",
                    ),
                ),
                (
                    "reverses_payment",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reversal_payments",
                        to="workforce.doctorcommissionpayment",
                    ),
                ),
            ],
            options={"ordering": ("payment_date", "created_at")},
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionpayment",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_comm_payment_positive"
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionpayment",
            constraint=models.CheckConstraint(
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
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionpayment",
            constraint=models.CheckConstraint(
                condition=Q(payment_method__in=["cash", "card", "transfer", "other"]),
                name="workforce_comm_payment_method_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionpayment",
            constraint=models.CheckConstraint(
                condition=Q(period_key__regex=r"^\d{4}-(0[1-9]|1[0-2])$"),
                name="workforce_comm_payment_period_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="doctorcommissionpayment",
            index=models.Index(
                fields=["doctor", "period_key", "payment_date"], name="workforce_comm_payment_idx"
            ),
        ),
        migrations.CreateModel(
            name="DoctorCommissionPaymentAllocation",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "bucket",
                    models.CharField(
                        choices=[
                            ("free", "Free"),
                            ("franchise", "Franchise"),
                            ("insurance", "Insurance"),
                        ],
                        max_length=12,
                    ),
                ),
                ("amount_rial", models.PositiveBigIntegerField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "accrual",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="allocations",
                        to="workforce.doctorcommissionaccrual",
                    ),
                ),
                (
                    "payment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="allocations",
                        to="workforce.doctorcommissionpayment",
                    ),
                ),
                (
                    "reverses_allocation",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reversal_allocations",
                        to="workforce.doctorcommissionpaymentallocation",
                    ),
                ),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionpaymentallocation",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="workforce_comm_alloc_positive"
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionpaymentallocation",
            constraint=models.CheckConstraint(
                condition=Q(accrual__isnull=False, reverses_allocation__isnull=True)
                | Q(accrual__isnull=True, reverses_allocation__isnull=False),
                name="workforce_comm_alloc_source_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorcommissionpaymentallocation",
            constraint=models.CheckConstraint(
                condition=Q(bucket__in=["free", "franchise", "insurance"]),
                name="workforce_comm_alloc_bucket_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="doctorcommissionpaymentallocation",
            index=models.Index(fields=["accrual"], name="wf_comm_alloc_accrual_idx"),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
        migrations.RunSQL(APPEND_ONLY_SQL, REVERSE_APPEND_ONLY_SQL),
        migrations.RunSQL(REVISION_GUARD_SQL, REVERSE_REVISION_GUARD_SQL),
        migrations.RunSQL(RATE_GUARD_SQL, REVERSE_RATE_GUARD_SQL),
    ]
