from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    database = schema_editor.connection.alias
    for code, description in [
        ("appointments.calendar.read", "Can read Persian appointment calendars"),
        ("appointments.calendar.manage", "Can import Persian calendar packages"),
    ]:
        permission_model.objects.using(database).get_or_create(
            code=code, defaults={"description": description}
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code__in=["appointments.calendar.read", "appointments.calendar.manage"]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("appointments", "0002_doctor_schedules"),
        ("identity", "0003_organization_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="CalendarPackage",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("calendar_year", models.PositiveSmallIntegerField()),
                ("package_version", models.CharField(max_length=40)),
                ("source_name", models.CharField(max_length=150)),
                ("source_url", models.URLField(max_length=500)),
                ("published_at", models.DateTimeField()),
                ("received_at", models.DateTimeField(auto_now_add=True)),
                ("day_count", models.PositiveSmallIntegerField()),
                ("event_count", models.PositiveIntegerField()),
                ("content_sha256", models.CharField(max_length=64)),
                ("signing_key_id", models.CharField(max_length=64)),
                ("is_active", models.BooleanField(default=True)),
                ("validated_at", models.DateTimeField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "imported_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="imported_calendar_packages",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("-calendar_year", "-received_at")},
        ),
        migrations.AddConstraint(
            model_name="calendarpackage",
            constraint=models.CheckConstraint(
                condition=models.Q(calendar_year__gte=1300, calendar_year__lte=1500),
                name="appt_calendar_year_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="calendarpackage",
            constraint=models.CheckConstraint(
                condition=models.Q(day_count__in=[365, 366]),
                name="appt_calendar_day_count_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="calendarpackage",
            constraint=models.UniqueConstraint(
                fields=("calendar_year", "package_version"),
                name="appt_calendar_year_version_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="calendarpackage",
            constraint=models.UniqueConstraint(
                fields=("calendar_year",),
                condition=models.Q(is_active=True),
                name="appt_calendar_one_active_year",
            ),
        ),
        migrations.CreateModel(
            name="CalendarDay",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("date", models.DateField()),
                ("jalali_year", models.PositiveSmallIntegerField()),
                ("jalali_month", models.PositiveSmallIntegerField()),
                ("jalali_day", models.PositiveSmallIntegerField()),
                ("is_official_holiday", models.BooleanField(default=False)),
                ("events", models.JSONField(default=list)),
                (
                    "calendar_package",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="days",
                        to="appointments.calendarpackage",
                    ),
                ),
            ],
            options={"ordering": ("date",)},
        ),
        migrations.AddConstraint(
            model_name="calendarday",
            constraint=models.UniqueConstraint(
                fields=("calendar_package", "date"),
                name="appt_calendar_package_date_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="calendarday",
            constraint=models.CheckConstraint(
                condition=models.Q(jalali_month__gte=1, jalali_month__lte=12),
                name="appt_calendar_month_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="calendarday",
            constraint=models.CheckConstraint(
                condition=models.Q(jalali_day__gte=1, jalali_day__lte=31),
                name="appt_calendar_day_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="calendarday",
            index=models.Index(
                fields=["jalali_year", "jalali_month", "jalali_day"],
                name="appt_calendar_jalali_idx",
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
