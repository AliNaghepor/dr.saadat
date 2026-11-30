import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def create_sequence(apps: Any, schema_editor: Any) -> None:
    sequence_model = apps.get_model("appointments", "AppointmentNumberSequence")
    sequence_model.objects.using(schema_editor.connection.alias).get_or_create(
        pk=1, defaults={"next_value": 1}
    )


def remove_sequence(apps: Any, schema_editor: Any) -> None:
    sequence_model = apps.get_model("appointments", "AppointmentNumberSequence")
    sequence_model.objects.using(schema_editor.connection.alias).filter(pk=1).delete()


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("audit", "0001_initial"),
        ("patients", "0003_primary_doctor"),
        ("workforce", "0002_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="AppointmentNumberSequence",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("next_value", models.PositiveBigIntegerField(default=1)),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(condition=models.Q(("id", 1)), name="appt_seq_singleton")
                ]
            },
        ),
        migrations.CreateModel(
            name="Appointment",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "appointment_number",
                    models.CharField(editable=False, max_length=10, unique=True),
                ),
                ("patient_id", models.UUIDField(blank=True, db_index=True, null=True)),
                ("temporary_patient_info", models.JSONField(blank=True, default=dict)),
                ("doctor_id", models.UUIDField(db_index=True)),
                ("appointment_date", models.DateField()),
                ("start_time", models.TimeField()),
                ("duration_minutes", models.PositiveSmallIntegerField(default=1)),
                ("reason", models.TextField(blank=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("scheduled", "Scheduled"),
                            ("confirmed", "Confirmed"),
                            ("attended", "Attended"),
                            ("no_show", "No show"),
                            ("cancelled", "Cancelled"),
                            ("rescheduled", "Rescheduled"),
                        ],
                        default="scheduled",
                        max_length=16,
                    ),
                ),
                (
                    "followup_status",
                    models.CharField(
                        choices=[
                            ("not_contacted", "Not contacted"),
                            ("contacted", "Contacted"),
                            ("no_answer", "No answer"),
                            ("waiting_patient", "Waiting for patient"),
                            ("confirmed", "Confirmed"),
                            ("needs_follow_up", "Needs follow-up"),
                        ],
                        default="not_contacted",
                        max_length=24,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_appointments",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_appointments",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("appointment_date", "start_time", "pk")},
        ),
        migrations.AddConstraint(
            model_name="appointment",
            constraint=models.CheckConstraint(
                condition=models.Q(("duration_minutes__gt", 0), ("duration_minutes__lte", 480)),
                name="appt_duration_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="appointment",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(("patient_id__isnull", False), ("temporary_patient_info", {}))
                    | (
                        models.Q(("patient_id__isnull", True))
                        & ~models.Q(("temporary_patient_info", {}))
                    )
                ),
                name="appt_exactly_one_patient_source",
            ),
        ),
        migrations.AddIndex(
            model_name="appointment",
            index=models.Index(
                fields=["doctor_id", "appointment_date", "start_time"],
                name="appt_doc_day_time_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="appointment",
            index=models.Index(
                fields=["patient_id", "appointment_date"], name="appt_patient_day_idx"
            ),
        ),
        migrations.CreateModel(
            name="AppointmentHistory",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "change_type",
                    models.CharField(
                        choices=[
                            ("status", "Appointment status"),
                            ("followup", "Follow-up status"),
                        ],
                        max_length=16,
                    ),
                ),
                ("old_value", models.CharField(blank=True, max_length=24)),
                ("new_value", models.CharField(max_length=24)),
                ("changed_at", models.DateTimeField(auto_now_add=True)),
                ("note", models.CharField(blank=True, max_length=250)),
                (
                    "appointment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="history",
                        to="appointments.appointment",
                    ),
                ),
                (
                    "changed_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="appointment_history_changes",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("-changed_at", "-pk")},
        ),
        migrations.AddIndex(
            model_name="appointmenthistory",
            index=models.Index(fields=["appointment", "-changed_at"], name="appt_history_idx"),
        ),
        migrations.RunPython(create_sequence, remove_sequence),
    ]
