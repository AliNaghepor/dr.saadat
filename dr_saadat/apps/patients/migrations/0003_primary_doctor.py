"""Primary doctor reference and effective-dated patient assignment history."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("patients", "0002_patient_organization"),
        ("workforce", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]
    operations = [
        migrations.AddField(
            model_name="patient",
            name="primary_doctor_id",
            field=models.UUIDField(blank=True, db_index=True, null=True),
        ),
        migrations.CreateModel(
            name="PatientDoctorHistory",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("doctor_id", models.UUIDField()),
                ("assigned_at", models.DateTimeField()),
                ("ended_at", models.DateTimeField(blank=True, null=True)),
                (
                    "patient",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="primary_doctor_history",
                        to="patients.patient",
                    ),
                ),
                (
                    "changed_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_doctor_changes",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("-assigned_at", "-pk")},
        ),
        migrations.AddConstraint(
            model_name="patientdoctorhistory",
            constraint=models.UniqueConstraint(
                fields=("patient",),
                condition=models.Q(ended_at__isnull=True),
                name="patients_doctor_current_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientdoctorhistory",
            constraint=models.CheckConstraint(
                condition=models.Q(ended_at__isnull=True)
                | models.Q(ended_at__gte=models.F("assigned_at")),
                name="patients_doctor_valid_period",
            ),
        ),
        migrations.AddIndex(
            model_name="patientdoctorhistory",
            index=models.Index(
                fields=["patient", "-assigned_at"], name="patients_doc_hist_idx"
            ),
        ),
    ]
