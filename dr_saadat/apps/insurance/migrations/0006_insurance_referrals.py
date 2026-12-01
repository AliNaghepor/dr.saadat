"""Add patient insurance referrals and immutable send-state history."""

import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    manager = permission_model.objects.using(schema_editor.connection.alias)
    for code, description in (
        ("insurance.referrals.read", "Can read insurance referrals"),
        ("insurance.referrals.create", "Can create insurance referrals"),
        ("insurance.referrals.submit", "Can submit insurance referrals"),
        ("insurance.referrals.revert", "Can revert insurance referral submission"),
    ):
        manager.get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code__in=[
            "insurance.referrals.read",
            "insurance.referrals.create",
            "insurance.referrals.submit",
            "insurance.referrals.revert",
        ]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0005_insurance_contract_franchise_percent"),
        ("identity", "0003_organization_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
        migrations.CreateModel(
            name="InsuranceReferral",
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
                ("patient_id", models.UUIDField(db_index=True)),
                ("referral_number", models.CharField(max_length=64)),
                ("policy_number", models.CharField(blank=True, default="", max_length=64)),
                ("cap_amount_rial", models.PositiveBigIntegerField()),
                ("franchise_percent", models.DecimalField(decimal_places=2, max_digits=5)),
                ("notes", models.TextField(blank=True, default="")),
                ("sent_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "contract",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="referrals",
                        to="insurance.insurancecontract",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_insurance_referrals",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "sent_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="sent_insurance_referrals",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.AddConstraint(
            model_name="insurancereferral",
            constraint=models.UniqueConstraint(
                fields=("contract", "referral_number"),
                name="ins_ref_contract_number_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="insurancereferral",
            constraint=models.CheckConstraint(
                condition=Q(cap_amount_rial__gte=0),
                name="ins_ref_cap_nonnegative",
            ),
        ),
        migrations.AddConstraint(
            model_name="insurancereferral",
            constraint=models.CheckConstraint(
                condition=Q(franchise_percent__gte=0) & Q(franchise_percent__lte=100),
                name="ins_ref_franchise_pct_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="insurancereferral",
            constraint=models.CheckConstraint(
                condition=Q(sent_at__isnull=True, sent_by__isnull=True)
                | Q(sent_at__isnull=False, sent_by__isnull=False),
                name="ins_ref_sent_actor_consistent",
            ),
        ),
        migrations.AddIndex(
            model_name="insurancereferral",
            index=models.Index(
                fields=["patient_id", "created_at"],
                name="ins_ref_patient_date_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="insurancereferral",
            index=models.Index(
                fields=["contract", "sent_at"],
                name="ins_ref_contract_sent_idx",
            ),
        ),
        migrations.CreateModel(
            name="InsuranceReferralStatusHistory",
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
                    "action",
                    models.CharField(
                        choices=[("sent", "Sent"), ("reverted", "Reverted")],
                        max_length=16,
                    ),
                ),
                ("changed_at", models.DateTimeField(auto_now_add=True)),
                ("note", models.CharField(blank=True, default="", max_length=250)),
                (
                    "changed_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="insurance_referral_events",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "referral",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="status_history",
                        to="insurance.insurancereferral",
                    ),
                ),
            ],
            options={"ordering": ("changed_at", "pk")},
        ),
        migrations.AddIndex(
            model_name="insurancereferralstatushistory",
            index=models.Index(
                fields=["referral", "changed_at"],
                name="ins_ref_hist_time_idx",
            ),
        ),
    ]
