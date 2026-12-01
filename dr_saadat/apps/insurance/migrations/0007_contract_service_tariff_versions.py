"""Add immutable contract-scoped insurer service tariff versions."""

import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q

PERMISSIONS = (
    ("insurance.contract_service_tariffs.read", "Can read contract service tariffs"),
    ("insurance.contract_service_tariffs.create", "Can create contract service tariff versions"),
)


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    manager = permission_model.objects.using(schema_editor.connection.alias)
    for code, description in PERMISSIONS:
        manager.get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code__in=[code for code, _ in PERMISSIONS]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0006_insurance_referrals"),
        ("identity", "0003_organization_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="InsuranceContractServiceTariffVersion",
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
                ("version_number", models.PositiveIntegerField()),
                ("price_rial", models.PositiveBigIntegerField()),
                ("valid_from", models.DateField()),
                ("valid_to", models.DateField(blank=True, null=True)),
                ("notes", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "contract",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="service_tariff_versions",
                        to="insurance.insurancecontract",
                    ),
                ),
                (
                    "insurance_service",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="contract_tariff_versions",
                        to="insurance.insuranceservice",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_insurance_contract_service_tariffs",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("-version_number",),
                "indexes": [
                    models.Index(
                        fields=["contract", "insurance_service", "valid_from", "valid_to"],
                        name="ins_contract_svc_tariff_dates_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("contract", "insurance_service", "version_number"),
                        name="ins_contract_svc_tariff_ver_uniq",
                    ),
                    models.UniqueConstraint(
                        fields=("contract", "insurance_service", "valid_from"),
                        name="ins_contract_svc_tariff_start_uniq",
                    ),
                    models.CheckConstraint(
                        condition=Q(version_number__gte=1),
                        name="ins_contract_svc_tariff_ver_positive",
                    ),
                    models.CheckConstraint(
                        condition=Q(valid_to__isnull=True) | Q(valid_to__gte=F("valid_from")),
                        name="ins_contract_svc_tariff_dates_valid",
                    ),
                ],
            },
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
