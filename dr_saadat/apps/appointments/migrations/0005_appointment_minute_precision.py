from typing import Any

from django.db import migrations, models

import dr_saadat.apps.appointments.constants


def ensure_existing_times_are_minute_aligned(apps: Any, schema_editor: Any) -> None:
    database = schema_editor.connection.alias
    model_fields = {
        "Appointment": ("start_time",),
        "DoctorWeeklySchedule": ("start_time", "end_time", "break_start", "break_end"),
        "DoctorScheduleException": ("start_time", "end_time", "break_start", "break_end"),
    }
    for model_name, fields in model_fields.items():
        model = apps.get_model("appointments", model_name)
        for field in fields:
            invalid_count = (
                model.objects.using(database)
                .filter(**{f"{field}__second__gt": 0})
                .count()
            )
            if invalid_count:
                raise RuntimeError(
                    f"Cannot enforce minute precision: {model_name}.{field} has "
                    f"{invalid_count} existing row(s) with seconds or fractional seconds. "
                    "Review and correct those schedule values before retrying migration."
                )


class Migration(migrations.Migration):
    dependencies = [
        ("appointments", "0004_appointment_workflows"),
    ]

    operations = [
        migrations.AlterField(
            model_name="appointment",
            name="start_time",
            field=models.TimeField(
                validators=[dr_saadat.apps.appointments.constants.validate_appointment_minute_precision]
            ),
        ),
        migrations.RunPython(
            ensure_existing_times_are_minute_aligned,
            migrations.RunPython.noop,
        ),
        migrations.AddConstraint(
            model_name="appointment",
            constraint=models.CheckConstraint(
                condition=models.Q(("start_time__second", 0)),
                name="appt_start_minute_precision",
            ),
        ),
        migrations.AlterField(
            model_name="doctorweeklyschedule",
            name="start_time",
            field=models.TimeField(
                blank=True,
                null=True,
                validators=[
                    dr_saadat.apps.appointments.constants.validate_appointment_minute_precision
                ],
            ),
        ),
        migrations.AlterField(
            model_name="doctorweeklyschedule",
            name="end_time",
            field=models.TimeField(
                blank=True,
                null=True,
                validators=[
                    dr_saadat.apps.appointments.constants.validate_appointment_minute_precision
                ],
            ),
        ),
        migrations.AlterField(
            model_name="doctorweeklyschedule",
            name="break_start",
            field=models.TimeField(
                blank=True,
                null=True,
                validators=[
                    dr_saadat.apps.appointments.constants.validate_appointment_minute_precision
                ],
            ),
        ),
        migrations.AlterField(
            model_name="doctorweeklyschedule",
            name="break_end",
            field=models.TimeField(
                blank=True,
                null=True,
                validators=[
                    dr_saadat.apps.appointments.constants.validate_appointment_minute_precision
                ],
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorweeklyschedule",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("start_time__isnull", True))
                    | models.Q(("start_time__second", 0))
                )
                & (
                    models.Q(("end_time__isnull", True))
                    | models.Q(("end_time__second", 0))
                )
                & (
                    models.Q(("break_start__isnull", True))
                    | models.Q(("break_start__second", 0))
                )
                & (
                    models.Q(("break_end__isnull", True))
                    | models.Q(("break_end__second", 0))
                ),
                name="appt_weekly_minute_precision",
            ),
        ),
        migrations.AlterField(
            model_name="doctorscheduleexception",
            name="start_time",
            field=models.TimeField(
                blank=True,
                null=True,
                validators=[
                    dr_saadat.apps.appointments.constants.validate_appointment_minute_precision
                ],
            ),
        ),
        migrations.AlterField(
            model_name="doctorscheduleexception",
            name="end_time",
            field=models.TimeField(
                blank=True,
                null=True,
                validators=[
                    dr_saadat.apps.appointments.constants.validate_appointment_minute_precision
                ],
            ),
        ),
        migrations.AlterField(
            model_name="doctorscheduleexception",
            name="break_start",
            field=models.TimeField(
                blank=True,
                null=True,
                validators=[
                    dr_saadat.apps.appointments.constants.validate_appointment_minute_precision
                ],
            ),
        ),
        migrations.AlterField(
            model_name="doctorscheduleexception",
            name="break_end",
            field=models.TimeField(
                blank=True,
                null=True,
                validators=[
                    dr_saadat.apps.appointments.constants.validate_appointment_minute_precision
                ],
            ),
        ),
        migrations.AddConstraint(
            model_name="doctorscheduleexception",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("start_time__isnull", True))
                    | models.Q(("start_time__second", 0))
                )
                & (
                    models.Q(("end_time__isnull", True))
                    | models.Q(("end_time__second", 0))
                )
                & (
                    models.Q(("break_start__isnull", True))
                    | models.Q(("break_start__second", 0))
                )
                & (
                    models.Q(("break_end__isnull", True))
                    | models.Q(("break_end__second", 0))
                ),
                name="appt_exception_minute_precision",
            ),
        ),
    ]
