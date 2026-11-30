from django.db import migrations, models
import django.db.models.deletion


def add_permissions(apps, schema_editor):
    permission_model = apps.get_model("identity", "PermissionCode")
    database = schema_editor.connection.alias
    for code, description in [
        ("appointments.calendar.read", "Can read the official Iranian calendar"),
        ("appointments.calendar.manage", "Can import official Iranian calendar packages"),
    ]:
        permission_model.objects.using(database).get_or_create(
            code=code, defaults={"description": description}
        )


def remove_permissions(apps, schema_editor):
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code__in=["appointments.calendar.read", "appointments.calendar.manage"]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("appointments", "0002_doctor_schedules"),
        ("identity", "0003_organization_permissions"),
    ]

    operations = [
        migrations.CreateModel(
            name="IranianCalendarPackage",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("jalali_year", models.PositiveSmallIntegerField()),
                ("version", models.CharField(max_length=50)),
                ("source_name", models.CharField(max_length=160)),
                ("source_url", models.URLField(max_length=500)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
                ("received_at", models.DateTimeField(auto_now_add=True)),
                ("validated_at", models.DateTimeField()),
                ("payload_sha256", models.CharField(max_length=64)),
                ("day_count", models.PositiveSmallIntegerField()),
                ("occasion_count", models.PositiveSmallIntegerField(default=0)),
                (
                    "validation_status",
                    models.CharField(
                        choices=[("validated", "Validated")],
                        default="validated",
                        max_length=16,
                    ),
                ),
                ("is_active", models.BooleanField(default=True)),
            ],
            options={"ordering": ("-jalali_year", "-received_at")},
        ),
        migrations.AddConstraint(
            model_name="iraniancalendarpackage",
            constraint=models.UniqueConstraint(
                fields=("jalali_year", "version"), name="appt_calendar_year_version_uniq"
            ),
        ),
        migrations.AddConstraint(
            model_name="iraniancalendarpackage",
            constraint=models.UniqueConstraint(
                condition=models.Q(is_active=True),
                fields=("jalali_year",),
                name="appt_calendar_active_year_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="iraniancalendarpackage",
            constraint=models.CheckConstraint(
                condition=models.Q(jalali_year__gte=1206, jalali_year__lte=1498),
                name="appt_calendar_year_range",
            ),
        ),
        migrations.AddConstraint(
            model_name="iraniancalendarpackage",
            constraint=models.CheckConstraint(
                condition=models.Q(day_count__gt=0),
                name="appt_calendar_day_count_positive",
            ),
        ),
        migrations.CreateModel(
            name="IranianCalendarDay",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("gregorian_date", models.DateField()),
                ("jalali_date", models.CharField(max_length=10)),
                ("is_official_holiday", models.BooleanField(default=False)),
                ("occasions", models.JSONField(blank=True, default=list)),
                (
                    "package",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="days",
                        to="appointments.iraniancalendarpackage",
                    ),
                ),
            ],
            options={"ordering": ("gregorian_date",)},
        ),
        migrations.AddConstraint(
            model_name="iraniancalendarday",
            constraint=models.UniqueConstraint(
                fields=("package", "gregorian_date"),
                name="appt_calendar_pkg_greg_date_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="iraniancalendarday",
            constraint=models.UniqueConstraint(
                fields=("package", "jalali_date"),
                name="appt_calendar_pkg_jal_date_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="iraniancalendarday",
            index=models.Index(
                fields=["package", "gregorian_date"], name="appt_cal_pkg_greg_idx"
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
