# Generated manually for the treatments bounded context.

import uuid
from typing import Any

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q


def seed_reference_data(apps: Any, schema_editor: Any) -> None:
    database = schema_editor.connection.alias
    Tooth = apps.get_model("treatments", "Tooth")
    Sequence = apps.get_model("treatments", "TreatmentSessionSequence")

    quadrant_map = {
        1: "upper_right",
        2: "upper_left",
        3: "lower_left",
        4: "lower_right",
    }
    for fdi_quadrant in range(1, 9):
        dentition = "permanent" if fdi_quadrant <= 4 else "deciduous"
        quadrant = quadrant_map[((fdi_quadrant - 1) % 4) + 1]
        last_position = 8 if dentition == "permanent" else 5
        for position in range(1, last_position + 1):
            code = f"{fdi_quadrant}{position}"
            Tooth.objects.using(database).update_or_create(
                fdi_code=code,
                defaults={
                    "id": uuid.uuid5(uuid.NAMESPACE_URL, f"dr-saadat:tooth:{code}"),
                    "dentition": dentition,
                    "quadrant": quadrant,
                    "position": position,
                },
            )

    Sequence.objects.using(database).get_or_create(
        pk=1,
        defaults={"next_number": 1},
    )

    PermissionCode = apps.get_model("identity", "PermissionCode")
    permissions = [
        ("treatments.history.read", "Can read treatment history"),
        ("treatments.tooth_chart.read", "Can read patient tooth charts"),
        ("treatments.tooth_chart.manage", "Can update patient tooth status"),
    ]
    for code, description in permissions:
        PermissionCode.objects.using(database).get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )


def remove_reference_data(apps: Any, schema_editor: Any) -> None:
    database = schema_editor.connection.alias
    Tooth = apps.get_model("treatments", "Tooth")
    Sequence = apps.get_model("treatments", "TreatmentSessionSequence")
    PermissionCode = apps.get_model("identity", "PermissionCode")
    Tooth.objects.using(database).all().delete()
    Sequence.objects.using(database).filter(pk=1).delete()
    PermissionCode.objects.using(database).filter(
        code__in=[
            "treatments.history.read",
            "treatments.tooth_chart.read",
            "treatments.tooth_chart.manage",
        ]
    ).delete()


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("identity", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="Tooth",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("fdi_code", models.CharField(max_length=2, unique=True)),
                (
                    "dentition",
                    models.CharField(
                        choices=[("permanent", "Permanent"), ("deciduous", "Deciduous")],
                        max_length=12,
                    ),
                ),
                (
                    "quadrant",
                    models.CharField(
                        choices=[
                            ("upper_right", "Upper right"),
                            ("upper_left", "Upper left"),
                            ("lower_left", "Lower left"),
                            ("lower_right", "Lower right"),
                        ],
                        max_length=12,
                    ),
                ),
                ("position", models.PositiveSmallIntegerField()),
            ],
            options={
                "ordering": ("fdi_code",),
                "constraints": [
                    models.UniqueConstraint(
                        fields=("dentition", "quadrant", "position"),
                        name="trm_tooth_dentition_quadrant_position_uniq",
                    ),
                    models.CheckConstraint(
                        condition=(
                            Q(dentition="permanent", position__gte=1, position__lte=8)
                            | Q(dentition="deciduous", position__gte=1, position__lte=5)
                        ),
                        name="trm_tooth_position_valid",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="TreatmentSessionSequence",
            fields=[
                (
                    "id",
                    models.PositiveSmallIntegerField(
                        default=1, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("next_number", models.PositiveBigIntegerField(default=1)),
            ],
            options={
                "constraints": [
                    models.CheckConstraint(
                        condition=Q(id=1), name="trm_session_sequence_singleton"
                    ),
                    models.CheckConstraint(
                        condition=Q(next_number__gte=1),
                        name="trm_session_sequence_positive",
                    ),
                ]
            },
        ),
        migrations.CreateModel(
            name="TreatmentSession",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("session_number", models.CharField(max_length=12, unique=True)),
                ("patient_id", models.UUIDField(db_index=True)),
                ("appointment_id", models.UUIDField(blank=True, db_index=True, null=True)),
                (
                    "session_date",
                    models.DateField(db_index=True, default=django.utils.timezone.localdate),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("open", "Open"),
                            ("in_progress", "In progress"),
                            ("completed", "Completed"),
                            ("cancelled", "Cancelled"),
                        ],
                        default="open",
                        max_length=16,
                    ),
                ),
                ("note", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_treatment_sessions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_treatment_sessions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("-session_date", "-created_at"),
                "indexes": [
                    models.Index(
                        fields=["patient_id", "-session_date"],
                        name="trm_session_patient_date_idx",
                    ),
                    models.Index(
                        fields=["status", "-session_date"],
                        name="trm_session_status_date_idx",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="TreatmentSessionHistory",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "change_type",
                    models.CharField(
                        choices=[
                            ("created", "Created"),
                            ("updated", "Updated"),
                            ("status", "Status changed"),
                        ],
                        max_length=12,
                    ),
                ),
                ("before_data", models.JSONField(blank=True, null=True)),
                ("after_data", models.JSONField(default=dict)),
                ("note", models.CharField(blank=True, default="", max_length=250)),
                ("changed_at", models.DateTimeField(auto_now_add=True)),
                (
                    "changed_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="treatment_session_history",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "session",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="history",
                        to="treatments.treatmentsession",
                    ),
                ),
            ],
            options={
                "ordering": ("changed_at", "id"),
                "indexes": [
                    models.Index(
                        fields=["session", "changed_at"], name="trm_sess_hist_time_idx"
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="TreatmentItem",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("tariff_id", models.UUIDField(blank=True, db_index=True, null=True)),
                ("treatment_name_snapshot", models.CharField(max_length=250)),
                (
                    "treatment_code_snapshot",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("treatment_price_snapshot", models.DecimalField(decimal_places=2, max_digits=14)),
                (
                    "insurance_alternative_id",
                    models.UUIDField(blank=True, db_index=True, null=True),
                ),
                ("insurance_alternative_snapshot", models.JSONField(blank=True, default=dict)),
                ("doctor_id", models.UUIDField(db_index=True)),
                (
                    "assistant_user_id",
                    models.PositiveBigIntegerField(blank=True, db_index=True, null=True),
                ),
                (
                    "discount_amount",
                    models.DecimalField(decimal_places=2, default=0, max_digits=14),
                ),
                ("discount_reason", models.CharField(blank=True, default="", max_length=250)),
                (
                    "insurance_share",
                    models.DecimalField(decimal_places=2, default=0, max_digits=14),
                ),
                ("patient_share", models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("planned", "Planned"),
                            ("in_progress", "In progress"),
                            ("completed", "Completed"),
                            ("needs_correction", "Needs correction"),
                            ("stopped", "Stopped"),
                            ("cancelled", "Cancelled"),
                        ],
                        default="planned",
                        max_length=20,
                    ),
                ),
                ("note", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_treatment_items",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "session",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="items",
                        to="treatments.treatmentsession",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_treatment_items",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("created_at", "id"),
                "indexes": [
                    models.Index(
                        fields=["session", "status"], name="trm_item_session_status_idx"
                    ),
                    models.Index(
                        fields=["doctor_id", "created_at"], name="trm_item_doctor_created_idx"
                    ),
                ],
                "constraints": [
                    models.CheckConstraint(
                        condition=Q(treatment_price_snapshot__gte=0),
                        name="trm_item_price_nonnegative",
                    ),
                    models.CheckConstraint(
                        condition=(
                            Q(discount_amount__gte=0)
                            & Q(discount_amount__lte=F("treatment_price_snapshot"))
                        ),
                        name="trm_item_discount_within_price",
                    ),
                    models.CheckConstraint(
                        condition=Q(discount_amount=0) | ~Q(discount_reason=""),
                        name="trm_item_discount_reason_required",
                    ),
                    models.CheckConstraint(
                        condition=(
                            Q(insurance_share__gte=0)
                            & Q(patient_share__gte=0)
                            & Q(
                                insurance_share__lte=F("treatment_price_snapshot")
                                - F("discount_amount")
                                - F("patient_share")
                            )
                        ),
                        name="trm_item_shares_within_net_price",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="TreatmentItemTooth",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "surface_code",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("M", "Mesial"),
                            ("D", "Distal"),
                            ("O", "Occlusal"),
                            ("B", "Buccal"),
                            ("L", "Lingual"),
                            ("P", "Palatal"),
                            ("I", "Incisal"),
                            ("F", "Facial"),
                        ],
                        default="",
                        max_length=1,
                    ),
                ),
                ("note", models.CharField(blank=True, default="", max_length=250)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_treatment_tooth_links",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "tooth",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="treatment_links",
                        to="treatments.tooth",
                    ),
                ),
                (
                    "treatment_item",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="tooth_links",
                        to="treatments.treatmentitem",
                    ),
                ),
            ],
            options={
                "ordering": ("tooth__fdi_code", "surface_code"),
                "constraints": [
                    models.UniqueConstraint(
                        fields=("treatment_item", "tooth", "surface_code"),
                        name="trm_item_tooth_surface_uniq",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="TreatmentItemHistory",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "change_type",
                    models.CharField(
                        choices=[
                            ("created", "Created"),
                            ("updated", "Updated"),
                            ("status", "Status changed"),
                        ],
                        max_length=12,
                    ),
                ),
                ("before_data", models.JSONField(blank=True, null=True)),
                ("after_data", models.JSONField(default=dict)),
                ("note", models.CharField(blank=True, default="", max_length=250)),
                ("changed_at", models.DateTimeField(auto_now_add=True)),
                (
                    "changed_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="treatment_item_history",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "treatment_item",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="history",
                        to="treatments.treatmentitem",
                    ),
                ),
            ],
            options={
                "ordering": ("changed_at", "id"),
                "indexes": [
                    models.Index(
                        fields=["treatment_item", "changed_at"],
                        name="trm_item_hist_time_idx",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="PatientToothStatus",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("patient_id", models.UUIDField(db_index=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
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
                        ],
                        max_length=24,
                    ),
                ),
                ("recorded_on", models.DateField(default=django.utils.timezone.localdate)),
                ("note", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_patient_tooth_statuses",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "tooth",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_statuses",
                        to="treatments.tooth",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_patient_tooth_statuses",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "constraints": [
                    models.UniqueConstraint(
                        fields=("patient_id", "tooth"),
                        name="trm_patient_tooth_status_uniq",
                    )
                ],
                "indexes": [
                    models.Index(
                        fields=["patient_id", "tooth"], name="trm_patient_tooth_idx"
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="PatientToothStatusHistory",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("patient_id", models.UUIDField(db_index=True)),
                ("old_status", models.CharField(blank=True, default="", max_length=24)),
                ("new_status", models.CharField(max_length=24)),
                ("before_data", models.JSONField(blank=True, null=True)),
                ("after_data", models.JSONField(default=dict)),
                ("note", models.CharField(blank=True, default="", max_length=250)),
                ("changed_at", models.DateTimeField(auto_now_add=True)),
                (
                    "changed_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_tooth_status_history",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "tooth",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="status_history",
                        to="treatments.tooth",
                    ),
                ),
            ],
            options={
                "ordering": ("changed_at", "id"),
                "indexes": [
                    models.Index(
                        fields=["patient_id", "tooth", "changed_at"],
                        name="trm_pt_status_hist_idx",
                    )
                ],
            },
        ),
        migrations.CreateModel(
            name="DentalNotationPreference",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                (
                    "notation",
                    models.CharField(
                        choices=[("fdi", "FDI"), ("palmer", "Palmer")],
                        default="fdi",
                        max_length=8,
                    ),
                ),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "user",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="dental_notation_preference",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
        ),
        migrations.RunPython(seed_reference_data, remove_reference_data),
    ]
