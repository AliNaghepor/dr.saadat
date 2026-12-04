import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


PERMISSIONS = [
    ("documents.read", "Can view patient document metadata"),
    ("documents.download", "Can download patient documents"),
    ("documents.create", "Can upload patient documents"),
]


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    database = schema_editor.connection.alias
    for code, description in PERMISSIONS:
        permission_model.objects.using(database).get_or_create(
            code=code,
            defaults={"description": description},
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code__in=[code for code, _ in PERMISSIONS]
    ).delete()


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("identity", "0003_organization_permissions"),
        ("patients", "0004_remove_patient_archiving"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PatientDocument",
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
                (
                    "source_type",
                    models.CharField(
                        choices=[
                            ("patient", "Patient"),
                            ("treatment_session", "Treatment session"),
                            ("appointment", "Appointment"),
                            ("insurance_referral", "Insurance referral"),
                        ],
                        max_length=24,
                    ),
                ),
                ("source_id", models.UUIDField(blank=True, null=True)),
                (
                    "category",
                    models.CharField(
                        choices=[
                            ("clinical_photo", "Clinical photo"),
                            ("radiograph", "Radiograph"),
                            ("consent", "Consent"),
                            ("treatment_record", "Treatment record"),
                            ("referral", "Referral"),
                            ("insurance", "Insurance"),
                            ("other", "Other"),
                        ],
                        default="other",
                        max_length=32,
                    ),
                ),
                ("original_filename", models.CharField(max_length=255)),
                ("storage_key", models.CharField(editable=False, max_length=512, unique=True)),
                ("content_type", models.CharField(max_length=100)),
                ("size_bytes", models.PositiveBigIntegerField()),
                ("sha256", models.CharField(editable=False, max_length=64)),
                (
                    "scan_status",
                    models.CharField(
                        choices=[
                            ("clean", "Scanned clean"),
                            ("not_scanned", "Antivirus not configured"),
                        ],
                        max_length=16,
                    ),
                ),
                ("uploaded_at", models.DateTimeField(auto_now_add=True)),
                (
                    "patient",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="documents",
                        to="patients.patient",
                    ),
                ),
                (
                    "uploaded_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="uploaded_patient_documents",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("-uploaded_at", "-pk")},
        ),
        migrations.AddConstraint(
            model_name="patientdocument",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(source_type="patient", source_id__isnull=True)
                    | (
                        ~models.Q(source_type="patient")
                        & models.Q(source_id__isnull=False)
                    )
                ),
                name="documents_source_reference_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientdocument",
            constraint=models.CheckConstraint(
                condition=models.Q(size_bytes__gt=0),
                name="documents_size_positive",
            ),
        ),
        migrations.AddIndex(
            model_name="patientdocument",
            index=models.Index(
                fields=["patient", "-uploaded_at"],
                name="docs_patient_time_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="patientdocument",
            index=models.Index(
                fields=["source_type", "source_id"],
                name="docs_source_idx",
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
