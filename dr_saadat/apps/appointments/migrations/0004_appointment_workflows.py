from typing import Any

import django.db.models.deletion
from django.db import migrations, models


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    database = schema_editor.connection.alias
    for code, description in [
        ("appointments.reschedule", "Can create replacement appointments"),
        ("appointments.patient.link", "Can link temporary appointments to patient records"),
    ]:
        permission_model.objects.using(database).get_or_create(
            code=code, defaults={"description": description}
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code__in=["appointments.reschedule", "appointments.patient.link"]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("appointments", "0003_calendar_packages"),
        ("identity", "0003_organization_permissions"),
    ]

    operations = [
        migrations.AddField(
            model_name="appointment",
            name="rescheduled_to",
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="rescheduled_from",
                to="appointments.appointment",
            ),
        ),
        migrations.AddField(
            model_name="appointmenthistory",
            name="temporary_patient_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AlterField(
            model_name="appointmenthistory",
            name="change_type",
            field=models.CharField(
                choices=[
                    ("status", "Appointment status"),
                    ("followup", "Follow-up status"),
                    ("patient_link", "Temporary patient linked to a patient record"),
                ],
                max_length=16,
            ),
        ),
        migrations.AlterField(
            model_name="appointmenthistory",
            name="old_value",
            field=models.CharField(blank=True, max_length=64),
        ),
        migrations.AlterField(
            model_name="appointmenthistory",
            name="new_value",
            field=models.CharField(max_length=64),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
