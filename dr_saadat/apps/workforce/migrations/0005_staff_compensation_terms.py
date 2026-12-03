"""Add effective-dated staff compensation agreements."""

import uuid
from typing import Any

from django.conf import settings
import django.db.models.deletion
from django.db import migrations, models
from django.db.models import F, Q


PERMISSIONS = [
    ("payroll.compensation.view", "Can view staff compensation terms"),
    ("payroll.compensation.manage", "Can create staff compensation terms"),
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


GUARD_SQL = """
CREATE FUNCTION workforce_staff_compensation_guard() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1
      FROM workforce_staffmember
     WHERE id = NEW.staff_id
     FOR UPDATE;

    IF EXISTS (
        SELECT 1
          FROM workforce_staffcompensationterm existing
         WHERE existing.staff_id = NEW.staff_id
           AND existing.effective_from <= COALESCE(NEW.effective_to, 'infinity'::date)
           AND COALESCE(existing.effective_to, 'infinity'::date) >= NEW.effective_from
    ) THEN
        RAISE EXCEPTION 'STAFF_COMPENSATION_TERM_OVERLAP'
            USING ERRCODE = '23P01';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER workforce_staff_compensation_no_overlap
BEFORE INSERT ON workforce_staffcompensationterm
FOR EACH ROW EXECUTE FUNCTION workforce_staff_compensation_guard();

CREATE FUNCTION workforce_staff_compensation_immutable() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'STAFF_COMPENSATION_TERM_IS_APPEND_ONLY'
        USING ERRCODE = '23514';
END;
$$;

CREATE TRIGGER workforce_staff_compensation_append_only
BEFORE UPDATE OR DELETE ON workforce_staffcompensationterm
FOR EACH ROW EXECUTE FUNCTION workforce_staff_compensation_immutable();
"""

REVERSE_GUARD_SQL = """
DROP TRIGGER IF EXISTS workforce_staff_compensation_append_only
    ON workforce_staffcompensationterm;
DROP FUNCTION IF EXISTS workforce_staff_compensation_immutable();
DROP TRIGGER IF EXISTS workforce_staff_compensation_no_overlap
    ON workforce_staffcompensationterm;
DROP FUNCTION IF EXISTS workforce_staff_compensation_guard();
"""


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("identity", "0003_organization_permissions"),
        ("workforce", "0004_staff_permissions"),
    ]

    operations = [
        migrations.CreateModel(
            name="StaffCompensationTerm",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("effective_from", models.DateField()),
                ("effective_to", models.DateField(blank=True, null=True)),
                (
                    "compensation_model",
                    models.CharField(
                        choices=[
                            ("monthly", "Monthly"),
                            ("hourly", "Hourly"),
                            ("per_shift", "Per shift"),
                            ("fixed_plus_commission", "Fixed plus commission"),
                        ],
                        max_length=32,
                    ),
                ),
                ("base_amount_rial", models.PositiveBigIntegerField(default=0)),
                ("hourly_amount_rial", models.PositiveBigIntegerField(default=0)),
                ("per_shift_amount_rial", models.PositiveBigIntegerField(default=0)),
                (
                    "overtime_multiplier",
                    models.DecimalField(decimal_places=3, default="1.400", max_digits=6),
                ),
                ("reason", models.CharField(max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_staff_compensation_terms",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "staff",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="compensation_terms",
                        to="workforce.staffmember",
                    ),
                ),
            ],
            options={
                "ordering": ("staff_id", "-effective_from", "pk"),
            },
        ),
        migrations.AddIndex(
            model_name="staffcompensationterm",
            index=models.Index(
                fields=["staff", "-effective_from"],
                name="workforce_comp_staff_eff_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="staffcompensationterm",
            constraint=models.CheckConstraint(
                condition=Q(effective_to__isnull=True)
                | Q(effective_to__gte=F("effective_from")),
                name="workforce_comp_dates_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="staffcompensationterm",
            constraint=models.CheckConstraint(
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
        ),
        migrations.AddConstraint(
            model_name="staffcompensationterm",
            constraint=models.CheckConstraint(
                condition=Q(overtime_multiplier__gte=1)
                & Q(overtime_multiplier__lte=5),
                name="workforce_comp_overtime_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="staffcompensationterm",
            constraint=models.CheckConstraint(
                condition=Q(compensation_model="hourly", hourly_amount_rial__gt=0)
                | ~Q(compensation_model="hourly"),
                name="workforce_comp_hourly_rate_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="staffcompensationterm",
            constraint=models.CheckConstraint(
                condition=Q(compensation_model="per_shift", per_shift_amount_rial__gt=0)
                | ~Q(compensation_model="per_shift"),
                name="workforce_comp_shift_rate_valid",
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
        migrations.RunSQL(GUARD_SQL, REVERSE_GUARD_SQL),
    ]
