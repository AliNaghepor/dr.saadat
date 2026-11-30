import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def create_patient_sequence(apps: Any, schema_editor: Any) -> None:
    sequence_model = apps.get_model("patients", "PatientNumberSequence")
    sequence_model.objects.using(schema_editor.connection.alias).create(pk=1, next_value=1)


def delete_patient_sequence(apps: Any, schema_editor: Any) -> None:
    sequence_model = apps.get_model("patients", "PatientNumberSequence")
    sequence_model.objects.using(schema_editor.connection.alias).filter(pk=1).delete()


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("audit", "0001_initial"),
        ("identity", "0002_login_throttle"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PatientNumberSequence",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("next_value", models.PositiveBigIntegerField(default=1)),
            ],
            options={"verbose_name": "patient number sequence"},
        ),
        migrations.AddConstraint(
            model_name="patientnumbersequence",
            constraint=models.CheckConstraint(
                condition=models.Q(id=1),
                name="patients_sequence_singleton",
            ),
        ),
        migrations.RunPython(create_patient_sequence, delete_patient_sequence),
        migrations.CreateModel(
            name="Patient",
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
                ("file_number", models.CharField(editable=False, max_length=8, unique=True)),
                ("national_id", models.CharField(blank=True, default="", max_length=10)),
                (
                    "alternate_identifier",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("first_name", models.CharField(max_length=100)),
                ("last_name", models.CharField(max_length=100)),
                (
                    "gender",
                    models.CharField(
                        choices=[
                            ("female", "Female"),
                            ("male", "Male"),
                            ("unspecified", "Unspecified"),
                        ],
                        default="unspecified",
                        max_length=16,
                    ),
                ),
                ("birth_date", models.DateField(blank=True, null=True)),
                ("birth_date_jalali", models.CharField(blank=True, default="", max_length=10)),
                ("father_name", models.CharField(blank=True, max_length=100)),
                ("address", models.TextField(blank=True)),
                ("landline", models.CharField(blank=True, max_length=20)),
                ("mobile", models.CharField(blank=True, max_length=20)),
                ("occupation", models.CharField(blank=True, max_length=100)),
                ("education", models.CharField(blank=True, max_length=100)),
                ("marital_status", models.CharField(blank=True, max_length=32)),
                ("referral_source", models.CharField(blank=True, max_length=100)),
                ("organization_name", models.CharField(blank=True, max_length=200)),
                ("has_opg", models.BooleanField(default=False)),
                ("is_archived", models.BooleanField(default=False)),
                ("search_document", models.TextField(blank=True, editable=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_patients",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_patients",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("file_number", "pk")},
        ),
        migrations.AddConstraint(
            model_name="patient",
            constraint=models.UniqueConstraint(
                condition=~models.Q(national_id=""),
                fields=("national_id",),
                name="patients_national_id_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="patient",
            constraint=models.UniqueConstraint(
                condition=~models.Q(alternate_identifier=""),
                fields=("alternate_identifier",),
                name="patients_alternate_id_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="patient",
            constraint=models.CheckConstraint(
                condition=(
                    (models.Q(national_id="") & ~models.Q(alternate_identifier=""))
                    | (~models.Q(national_id="") & models.Q(alternate_identifier=""))
                ),
                name="patients_exactly_one_identity_key",
            ),
        ),
        migrations.AddIndex(
            model_name="patient",
            index=models.Index(fields=["last_name", "first_name"], name="patients_name_idx"),
        ),
        migrations.CreateModel(
            name="PatientOption",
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
                (
                    "category",
                    models.CharField(
                        choices=[
                            ("occupation", "Occupation"),
                            ("education", "Education"),
                            ("marital_status", "Marital status"),
                            ("referral_source", "Referral source"),
                        ],
                        max_length=32,
                    ),
                ),
                ("value", models.CharField(max_length=100)),
                ("label", models.CharField(max_length=150)),
                ("is_active", models.BooleanField(default=True)),
                ("sort_order", models.PositiveSmallIntegerField(default=0)),
            ],
            options={"ordering": ("category", "sort_order", "label", "pk")},
        ),
        migrations.AddConstraint(
            model_name="patientoption",
            constraint=models.UniqueConstraint(
                fields=("category", "value"),
                name="patients_option_category_value_uniq",
            ),
        ),
        migrations.CreateModel(
            name="PatientAllergy",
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
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("substance", models.CharField(max_length=150)),
                ("reaction", models.CharField(blank=True, max_length=250)),
                (
                    "severity",
                    models.CharField(
                        choices=[
                            ("mild", "Mild"),
                            ("moderate", "Moderate"),
                            ("severe", "Severe"),
                            ("unknown", "Unknown"),
                        ],
                        default="unknown",
                        max_length=16,
                    ),
                ),
                ("notes", models.TextField(blank=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "patient",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to="patients.patient",
                    ),
                ),
            ],
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.CreateModel(
            name="PatientCondition",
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
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=150)),
                ("description", models.TextField(blank=True)),
                ("diagnosed_on", models.DateField(blank=True, null=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "patient",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to="patients.patient",
                    ),
                ),
            ],
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.CreateModel(
            name="PatientMedication",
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
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("name", models.CharField(max_length=150)),
                ("dose", models.CharField(blank=True, max_length=100)),
                ("frequency", models.CharField(blank=True, max_length=100)),
                ("notes", models.TextField(blank=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "patient",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to="patients.patient",
                    ),
                ),
            ],
            options={"ordering": ("-created_at", "-pk")},
        ),
    ]
