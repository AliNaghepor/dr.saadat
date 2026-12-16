"""Persist patient-specific clinical status for each anatomical tooth surface."""

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import dr_saadat.apps.clinic.application.timezone

SURFACE_CHOICES = [
    ("M", "Mesial"),
    ("D", "Distal"),
    ("O", "Occlusal"),
    ("B", "Buccal"),
    ("L", "Lingual"),
    ("P", "Palatal"),
    ("I", "Incisal"),
    ("F", "Facial"),
]
STATUS_CHOICES = [
    ("healthy", "Healthy"),
    ("caries", "Caries"),
    ("restored", "Restored"),
    ("crowned", "Crowned"),
    ("root_canal_treated", "Root canal treated"),
    ("missing", "Missing"),
    ("extracted", "Extracted"),
    ("implant", "Implant"),
    ("fractured", "Fractured"),
    ("under_observation", "Under observation"),
    ("untreated", "Untreated"),
    ("needs_evaluation", "Needs evaluation"),
]


class Migration(migrations.Migration):
    dependencies = [
        ("treatments", "0014_laboratory_order_selections"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PatientToothSurfaceStatus",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("patient_id", models.UUIDField(db_index=True)),
                ("surface_code", models.CharField(choices=SURFACE_CHOICES, max_length=1)),
                ("status", models.CharField(choices=STATUS_CHOICES, max_length=24)),
                (
                    "recorded_on",
                    models.DateField(
                        default=dr_saadat.apps.clinic.application.timezone.clinic_localdate
                    ),
                ),
                ("note", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_patient_tooth_surface_statuses",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "tooth",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_surface_statuses",
                        to="treatments.tooth",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_patient_tooth_surface_statuses",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "indexes": [
                    models.Index(fields=["patient_id", "tooth"], name="trm_pt_surface_idx")
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("patient_id", "tooth", "surface_code"),
                        name="trm_pt_surf_status_uniq",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="PatientToothSurfaceStatusHistory",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("patient_id", models.UUIDField(db_index=True)),
                ("surface_code", models.CharField(choices=SURFACE_CHOICES, max_length=1)),
                ("old_status", models.CharField(blank=True, default="", max_length=24)),
                ("new_status", models.CharField(choices=STATUS_CHOICES, max_length=24)),
                ("before_data", models.JSONField(blank=True, null=True)),
                ("after_data", models.JSONField(default=dict)),
                ("note", models.CharField(blank=True, default="", max_length=250)),
                ("changed_at", models.DateTimeField(auto_now_add=True)),
                (
                    "changed_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_tooth_surface_status_history",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "tooth",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="surface_status_history",
                        to="treatments.tooth",
                    ),
                ),
            ],
            options={
                "ordering": ("changed_at", "id"),
                "indexes": [
                    models.Index(
                        fields=["patient_id", "tooth", "surface_code", "changed_at"],
                        name="trm_pt_surface_hist_idx",
                    )
                ],
            },
        ),
    ]
