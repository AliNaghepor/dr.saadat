"""Create immutable insurer claim batches, claim snapshots, and review events."""

import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def add_permissions(apps: Any, schema_editor: Any) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    manager = PermissionCode.objects.using(schema_editor.connection.alias)
    for code, description in (
        ("insurance.claims.read", "Can read insurer claim batches and reviews"),
        ("insurance.claims.create", "Can create insurer claim batches"),
        ("insurance.claims.review", "Can record insurer claim reviews"),
    ):
        manager.get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    PermissionCode.objects.using(schema_editor.connection.alias).filter(
        code__in=[
            "insurance.claims.read",
            "insurance.claims.create",
            "insurance.claims.review",
        ]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0009_insurer_tariff_version_permissions"),
        ("identity", "0003_organization_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="InsuranceClaimBatch",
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
                ("batch_number", models.CharField(max_length=32)),
                ("submitted_on", models.DateField()),
                ("idempotency_key", models.UUIDField()),
                ("request_fingerprint", models.CharField(max_length=64)),
                ("notes", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_insurance_claim_batches",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "insurer",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="claim_batches",
                        to="insurance.insurer",
                    ),
                ),
            ],
            options={"ordering": ("-submitted_on", "-created_at", "-pk")},
        ),
        migrations.CreateModel(
            name="InsuranceClaim",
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
                ("treatment_item_id", models.UUIDField(unique=True)),
                ("treatment_session_id", models.UUIDField()),
                ("patient_id", models.UUIDField(db_index=True)),
                ("session_number", models.CharField(max_length=12)),
                ("session_date", models.DateField()),
                ("tooth_details_snapshot", models.JSONField(blank=True, default=list)),
                ("insurance_service_snapshot", models.JSONField(blank=True, default=dict)),
                ("referral_number_snapshot", models.CharField(max_length=64)),
                (
                    "treatment_code_snapshot",
                    models.CharField(blank=True, default="", max_length=64),
                ),
                ("treatment_name_snapshot", models.CharField(max_length=250)),
                ("treatment_price_snapshot", models.DecimalField(decimal_places=2, max_digits=14)),
                ("insurance_only", models.BooleanField(default=False)),
                ("claimed_amount_rial", models.DecimalField(decimal_places=2, max_digits=14)),
                (
                    "accepted_amount_rial",
                    models.DecimalField(decimal_places=2, default=0, max_digits=14),
                ),
                (
                    "rejected_amount_rial",
                    models.DecimalField(decimal_places=2, default=0, max_digits=14),
                ),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("pending", "Pending review"),
                            ("partial", "Partially reviewed"),
                            ("accepted", "Fully accepted"),
                            ("rejected", "Fully rejected"),
                        ],
                        default="pending",
                        max_length=12,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "batch",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="claims",
                        to="insurance.insuranceclaimbatch",
                    ),
                ),
                (
                    "referral",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="claims",
                        to="insurance.insurancereferral",
                    ),
                ),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.CreateModel(
            name="InsuranceClaimReview",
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
                ("review_number", models.PositiveIntegerField()),
                (
                    "accepted_amount_rial",
                    models.DecimalField(decimal_places=2, default=0, max_digits=14),
                ),
                (
                    "rejected_amount_rial",
                    models.DecimalField(decimal_places=2, default=0, max_digits=14),
                ),
                ("reason", models.TextField()),
                ("reviewed_at", models.DateTimeField(auto_now_add=True)),
                (
                    "claim",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reviews",
                        to="insurance.insuranceclaim",
                    ),
                ),
                (
                    "reviewed_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="insurance_claim_reviews",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("review_number", "pk")},
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimbatch",
            constraint=models.UniqueConstraint(
                fields=("insurer", "batch_number"),
                name="ins_claim_batch_num_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimbatch",
            constraint=models.UniqueConstraint(
                fields=("insurer", "idempotency_key"),
                name="ins_claim_batch_idem_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="insuranceclaimbatch",
            index=models.Index(
                fields=["insurer", "-submitted_on"],
                name="ins_claim_batch_date_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="insuranceclaim",
            constraint=models.CheckConstraint(
                condition=models.Q(("claimed_amount_rial__gt", 0)),
                name="ins_claim_amount_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="insuranceclaim",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("accepted_amount_rial__gte", 0),
                    ("rejected_amount_rial__gte", 0),
                    (
                        "accepted_amount_rial__lte",
                        models.F("claimed_amount_rial") - models.F("rejected_amount_rial"),
                    ),
                ),
                name="ins_claim_review_within_amount",
            ),
        ),
        migrations.AddIndex(
            model_name="insuranceclaim",
            index=models.Index(
                fields=["batch", "status"],
                name="ins_claim_batch_status_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="insuranceclaim",
            index=models.Index(
                fields=["referral", "created_at"],
                name="ins_claim_ref_date_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="insuranceclaim",
            index=models.Index(
                fields=["patient_id", "session_date"],
                name="ins_claim_patient_date_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimreview",
            constraint=models.UniqueConstraint(
                fields=("claim", "review_number"),
                name="ins_claim_review_num_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimreview",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(
                        ("accepted_amount_rial__gte", 0),
                        ("rejected_amount_rial__gte", 0),
                    )
                    & (
                        models.Q(("accepted_amount_rial__gt", 0))
                        | models.Q(("rejected_amount_rial__gt", 0))
                    )
                ),
                name="ins_claim_review_amount_valid",
            ),
        ),
        migrations.AddIndex(
            model_name="insuranceclaimreview",
            index=models.Index(
                fields=["claim", "reviewed_at"],
                name="ins_claim_review_date_idx",
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
