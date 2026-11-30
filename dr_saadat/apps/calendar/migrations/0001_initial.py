from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


PERMISSIONS = [
    ("calendar.read", "Can read calendar and official holidays"),
    ("calendar.manage", "Can install signed calendar packages"),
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


CREATE_IMMUTABILITY_FUNCTION = """
CREATE OR REPLACE FUNCTION clinic_calendar_reject_mutation()
RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'Iran calendar package records are immutable';
END;
$$ LANGUAGE plpgsql;
"""

DROP_IMMUTABILITY_FUNCTION = """
DROP FUNCTION IF EXISTS clinic_calendar_reject_mutation();
"""


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("identity", "0003_organization_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="IranCalendarPackage",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("release_sequence", models.PositiveBigIntegerField(unique=True)),
                ("version", models.CharField(max_length=64, unique=True)),
                ("schema_version", models.PositiveSmallIntegerField(default=1)),
                ("source", models.CharField(max_length=200)),
                ("source_url", models.URLField(max_length=500)),
                ("valid_from", models.DateField()),
                ("valid_until", models.DateField()),
                ("content_sha256", models.CharField(max_length=64)),
                ("signing_key_id", models.CharField(max_length=100)),
                ("signature", models.CharField(max_length=128)),
                ("installed_at", models.DateTimeField(auto_now_add=True)),
                (
                    "installed_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="installed_iran_calendar_packages",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("-release_sequence",)},
        ),
        migrations.AddConstraint(
            model_name="irancalendarpackage",
            constraint=models.CheckConstraint(
                condition=models.Q(valid_from__lte=models.F("valid_until")),
                name="calendar_package_date_range_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="irancalendarpackage",
            constraint=models.CheckConstraint(
                condition=models.Q(schema_version=1),
                name="calendar_package_schema_supported",
            ),
        ),
        migrations.CreateModel(
            name="IranCalendarHoliday",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("date", models.DateField()),
                ("title", models.CharField(max_length=200)),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("national", "National"),
                            ("religious", "Religious"),
                            ("mourning", "Mourning"),
                            ("other", "Other"),
                        ],
                        max_length=16,
                    ),
                ),
                (
                    "package",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="holidays",
                        to="clinic_calendar.irancalendarpackage",
                    ),
                ),
            ],
            options={"ordering": ("date", "title")},
        ),
        migrations.AddConstraint(
            model_name="irancalendarholiday",
            constraint=models.UniqueConstraint(
                fields=("package", "date", "title"),
                name="calendar_package_holiday_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="irancalendarholiday",
            index=models.Index(fields=["date"], name="calendar_holiday_date_idx"),
        ),
        migrations.CreateModel(
            name="ActiveIranCalendarPackage",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("activated_at", models.DateTimeField(auto_now=True)),
                (
                    "package",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to="clinic_calendar.irancalendarpackage",
                    ),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="activeirancalendarpackage",
            constraint=models.CheckConstraint(
                condition=models.Q(id=1), name="calendar_active_singleton"
            ),
        ),
        migrations.RunSQL(
            CREATE_IMMUTABILITY_FUNCTION,
            DROP_IMMUTABILITY_FUNCTION,
        ),
        migrations.RunSQL(
            """
            CREATE TRIGGER clinic_calendar_package_immutable
            BEFORE UPDATE OR DELETE ON clinic_calendar_irancalendarpackage
            FOR EACH ROW EXECUTE FUNCTION clinic_calendar_reject_mutation();
            """,
            """
            DROP TRIGGER IF EXISTS clinic_calendar_package_immutable
            ON clinic_calendar_irancalendarpackage;
            """,
        ),
        migrations.RunSQL(
            """
            CREATE TRIGGER clinic_calendar_holiday_immutable
            BEFORE UPDATE OR DELETE ON clinic_calendar_irancalendarholiday
            FOR EACH ROW EXECUTE FUNCTION clinic_calendar_reject_mutation();
            """,
            """
            DROP TRIGGER IF EXISTS clinic_calendar_holiday_immutable
            ON clinic_calendar_irancalendarholiday;
            """,
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
