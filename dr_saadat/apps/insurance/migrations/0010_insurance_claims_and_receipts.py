"""Create insurance claim and insurer receipt records."""

import uuid

import django.db.models.deletion
from django.apps.registry import Apps
from django.conf import settings
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.models import F, Q


def add_permissions(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    manager = PermissionCode.objects.using(schema_editor.connection.alias)
    permissions = (
        ("insurance.claims.read", "Can read insurance claims"),
        ("insurance.claims.create", "Can submit insurance claims"),
        ("insurance.claims.review", "Can review insurance claims"),
        ("insurance.receipts.read", "Can read insurer receipts"),
        ("insurance.receipts.create", "Can record insurer receipts"),
    )
    for code, description in permissions:
        manager.get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )


def remove_permissions(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    PermissionCode.objects.using(schema_editor.connection.alias).filter(
        code__in=[
            "insurance.claims.read",
            "insurance.claims.create",
            "insurance.claims.review",
            "insurance.receipts.read",
            "insurance.receipts.create",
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
            name="InsuranceClaimBatchSequence",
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
                ("next_number", models.PositiveBigIntegerField(default=1)),
            ],
        ),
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
                ("batch_number", models.CharField(max_length=32, unique=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("submitted", "Submitted"),
                            ("partially_reviewed", "Partially reviewed"),
                            ("reviewed", "Reviewed"),
                            ("partially_paid", "Partially paid"),
                            ("paid", "Paid"),
                        ],
                        default="submitted",
                        max_length=24,
                    ),
                ),
                ("submitted_at", models.DateTimeField()),
                ("note", models.TextField(blank=True, default="")),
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
                    "submitted_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="submitted_insurance_claim_batches",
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
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.AddIndex(
            model_name="insuranceclaimbatch",
            index=models.Index(
                fields=["insurer", "status", "created_at"],
                name="ins_claim_batch_state_idx",
            ),
        ),
        migrations.CreateModel(
            name="InsuranceClaimLine",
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
                ("patient_id", models.UUIDField(db_index=True)),
                ("treatment_date", models.DateField()),
                ("service_snapshot", models.JSONField(default=dict)),
                ("claimed_amount_rial", models.PositiveBigIntegerField()),
                ("approved_amount_rial", models.PositiveBigIntegerField(default=0)),
                ("rejected_amount_rial", models.PositiveBigIntegerField(default=0)),
                ("received_amount_rial", models.PositiveBigIntegerField(default=0)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("submitted", "Submitted"),
                            ("approved", "Approved"),
                            ("partially_approved", "Partially approved"),
                            ("rejected", "Rejected"),
                            ("partially_paid", "Partially paid"),
                            ("paid", "Paid"),
                        ],
                        default="submitted",
                        max_length=24,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "batch",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="lines",
                        to="insurance.insuranceclaimbatch",
                    ),
                ),
                (
                    "referral",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="claim_lines",
                        to="insurance.insurancereferral",
                    ),
                ),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimline",
            constraint=models.CheckConstraint(
                condition=Q(claimed_amount_rial__gt=0),
                name="ins_claim_line_claim_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimline",
            constraint=models.CheckConstraint(
                condition=Q(approved_amount_rial__lte=F("claimed_amount_rial")),
                name="ins_claim_line_approved_lte_claim",
            ),
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimline",
            constraint=models.CheckConstraint(
                condition=Q(rejected_amount_rial__lte=F("claimed_amount_rial")),
                name="ins_claim_line_rejected_lte_claim",
            ),
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimline",
            constraint=models.CheckConstraint(
                condition=Q(
                    approved_amount_rial__lte=F("claimed_amount_rial") - F("rejected_amount_rial")
                ),
                name="ins_claim_line_review_within_claim",
            ),
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimline",
            constraint=models.CheckConstraint(
                condition=Q(received_amount_rial__lte=F("approved_amount_rial")),
                name="ins_claim_line_received_lte_approved",
            ),
        ),
        migrations.AddIndex(
            model_name="insuranceclaimline",
            index=models.Index(
                fields=["patient_id", "treatment_date"],
                name="ins_claim_line_patient_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="insuranceclaimline",
            index=models.Index(
                fields=["batch", "status"],
                name="ins_claim_line_batch_state_idx",
            ),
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
                ("approved_amount_rial", models.PositiveBigIntegerField()),
                ("rejected_amount_rial", models.PositiveBigIntegerField()),
                ("rejection_reason", models.CharField(blank=True, default="", max_length=500)),
                ("reviewed_at", models.DateTimeField(auto_now_add=True)),
                ("note", models.CharField(blank=True, default="", max_length=500)),
                (
                    "claim_line",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reviews",
                        to="insurance.insuranceclaimline",
                    ),
                ),
                (
                    "reviewed_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reviewed_insurance_claim_lines",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("reviewed_at", "pk")},
        ),
        migrations.AddConstraint(
            model_name="insuranceclaimreview",
            constraint=models.CheckConstraint(
                condition=Q(approved_amount_rial__gte=0) & Q(rejected_amount_rial__gte=0),
                name="ins_claim_review_amounts_nonnegative",
            ),
        ),
        migrations.AddIndex(
            model_name="insuranceclaimreview",
            index=models.Index(
                fields=["claim_line", "reviewed_at"],
                name="ins_claim_review_time_idx",
            ),
        ),
        migrations.CreateModel(
            name="InsuranceReceipt",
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
                ("receipt_number", models.CharField(max_length=64)),
                ("received_date", models.DateField()),
                ("amount_rial", models.PositiveBigIntegerField()),
                ("reference", models.CharField(blank=True, default="", max_length=128)),
                ("note", models.CharField(blank=True, default="", max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "insurer",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="insurance_receipts",
                        to="insurance.insurer",
                    ),
                ),
                (
                    "recorded_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="recorded_insurance_receipts",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("-received_date", "-created_at")},
        ),
        migrations.AddConstraint(
            model_name="insurancereceipt",
            constraint=models.UniqueConstraint(
                fields=("insurer", "receipt_number"),
                name="ins_receipt_insurer_number_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="insurancereceipt",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="ins_receipt_amount_positive",
            ),
        ),
        migrations.AddIndex(
            model_name="insurancereceipt",
            index=models.Index(
                fields=["insurer", "received_date"],
                name="ins_receipt_insurer_date_idx",
            ),
        ),
        migrations.CreateModel(
            name="InsuranceReceiptAllocation",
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
                ("amount_rial", models.PositiveBigIntegerField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "allocated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="allocated_insurance_receipts",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "claim_line",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="receipt_allocations",
                        to="insurance.insuranceclaimline",
                    ),
                ),
                (
                    "receipt",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="allocations",
                        to="insurance.insurancereceipt",
                    ),
                ),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.AddConstraint(
            model_name="insurancereceiptallocation",
            constraint=models.UniqueConstraint(
                fields=("receipt", "claim_line"),
                name="ins_receipt_claim_line_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="insurancereceiptallocation",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="ins_receipt_allocation_positive",
            ),
        ),
        migrations.AddIndex(
            model_name="insurancereceiptallocation",
            index=models.Index(
                fields=["claim_line", "created_at"],
                name="ins_receipt_alloc_line_idx",
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
