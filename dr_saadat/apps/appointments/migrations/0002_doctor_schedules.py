from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    database = schema_editor.connection.alias
    for code, description in [
        ("appointments.schedule.read", "Can read doctor appointment schedules"),
        ("appointments.schedule.manage", "Can manage doctor appointment schedules"),
    ]:
        permission_model.objects.using(database).get_or_create(
            code=code, defaults={"description": description}
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code__in=["appointments.schedule.read", "appointments.schedule.manage"]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("appointments", "0002_permissions"),
        ("identity", "0003_organization_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="DoctorWeeklySchedule",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("doctor_id", models.UUIDField(db_index=True)),
                (
                    "weekday",
                    models.PositiveSmallIntegerField(
                        choices=[
                            (0, "Monday"),
                            (1, "Tuesday"),
                            (2, "Wednesday"),
                            (3, "Thursday"),
                            (4, "Friday"),
                            (5, "Saturday"),
                            (6, "Sunday"),
                        ]
                    ),
                ),
                ("is_working", models.BooleanField(default=True)),
                ("start_time", models.TimeField(blank=True, null=True)),
                ("end_time", models.TimeField(blank=True, null=True)),
                ("break_start", models.TimeField(blank=True, null=True)),
                ("break_end", models.TimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_doctor_schedules",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("doctor_id", "weekday")},
        ),
        migrations.AddConstraint(
            model_name="doctorweeklyschedule",
            constraint=models.UniqueConstraint(
                fields=("doctor_id", "weekday"), name="appt_doc_weekday_uniq"
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorweeklyschedule",
            constraint=models.CheckConstraint(
                condition=models.Q(weekday__gte=0, weekday__lte=6),
                name="appt_weekday_range_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorweeklyschedule",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        is_working=False,
                        start_time__isnull=True,
                        end_time__isnull=True,
                        break_start__isnull=True,
                        break_end__isnull=True,
                    )
                    | (
                        models.Q(is_working=True)
                        & models.Q(start_time__isnull=False, end_time__isnull=False)
                        & models.Q(start_time__lt=models.F("end_time"))
                        & (
                            models.Q(break_start__isnull=True, break_end__isnull=True)
                            | (
                                models.Q(break_start__isnull=False, break_end__isnull=False)
                                & models.Q(break_start__lt=models.F("break_end"))
                                & models.Q(break_start__gte=models.F("start_time"))
                                & models.Q(break_end__lte=models.F("end_time"))
                            )
                        )
                    )
                ),
                name="appt_weekly_hours_valid",
            ),
        ),
        migrations.CreateModel(
            name="DoctorScheduleException",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("doctor_id", models.UUIDField(db_index=True)),
                ("exception_date", models.DateField()),
                ("is_working", models.BooleanField(default=False)),
                ("start_time", models.TimeField(blank=True, null=True)),
                ("end_time", models.TimeField(blank=True, null=True)),
                ("break_start", models.TimeField(blank=True, null=True)),
                ("break_end", models.TimeField(blank=True, null=True)),
                ("reason", models.CharField(blank=True, max_length=250)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_schedule_exceptions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_schedule_exceptions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("exception_date", "doctor_id")},
        ),
        migrations.AddConstraint(
            model_name="doctorscheduleexception",
            constraint=models.UniqueConstraint(
                fields=("doctor_id", "exception_date"), name="appt_doc_exception_date_uniq"
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorscheduleexception",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        is_working=False,
                        start_time__isnull=True,
                        end_time__isnull=True,
                        break_start__isnull=True,
                        break_end__isnull=True,
                    )
                    | (
                        models.Q(is_working=True)
                        & models.Q(start_time__isnull=False, end_time__isnull=False)
                        & models.Q(start_time__lt=models.F("end_time"))
                        & (
                            models.Q(break_start__isnull=True, break_end__isnull=True)
                            | (
                                models.Q(break_start__isnull=False, break_end__isnull=False)
                                & models.Q(break_start__lt=models.F("break_end"))
                                & models.Q(break_start__gte=models.F("start_time"))
                                & models.Q(break_end__lte=models.F("end_time"))
                            )
                        )
                    )
                ),
                name="appt_exception_hours_valid",
            ),
        ),
        migrations.CreateModel(
            name="AppointmentSchedulingPolicy",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("allow_outside_working_hours", models.BooleanField(default=False)),
                ("allow_on_non_working_days", models.BooleanField(default=False)),
                ("default_duration_minutes", models.PositiveSmallIntegerField(default=1)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_appointment_policy",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.AddConstraint(
            model_name="appointmentschedulingpolicy",
            constraint=models.CheckConstraint(
                condition=models.Q(id=1), name="appt_policy_singleton"
            ),
        ),
        migrations.AddConstraint(
            model_name="appointmentschedulingpolicy",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    default_duration_minutes__gt=0, default_duration_minutes__lte=480
                ),
                name="appt_policy_duration_valid",
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
