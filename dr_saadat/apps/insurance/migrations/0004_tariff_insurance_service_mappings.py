"""Add clinic tariff to insurer service mappings and permissions."""

import uuid
from typing import Any

from django.conf import settings
from django.db import migrations, models
from django.db.models import Q

PERMISSIONS = (
    ("insurance.tariff_mappings.read", "Can read tariff insurance mappings"),
    ("insurance.tariff_mappings.create", "Can create tariff insurance mappings"),
    ("insurance.tariff_mappings.update", "Can update tariff insurance mappings"),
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
        ("insurance", "0003_insurance_services"),
        ("identity", "0003_organization_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="TariffInsuranceServiceMapping",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="created_tariff_insurance_mappings",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "insurance_service",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="tariff_mappings",
                        to="insurance.insuranceservice",
                    ),
                ),
                (
                    "tariff",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="insurance_service_mappings",
                        to="insurance.tariff",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="updated_tariff_insurance_mappings",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": (
                    "tariff__code",
                    "insurance_service__insurer__code",
                    "insurance_service__code",
                ),
                "indexes": [
                    models.Index(fields=["tariff", "is_active"], name="ins_tariff_map_tariff_idx"),
                    models.Index(
                        fields=["insurance_service", "is_active"],
                        name="ins_tariff_map_service_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tariff", "insurance_service"),
                        condition=Q(is_active=True),
                        name="ins_tariff_service_active_uniq",
                    ),
                ],
            },
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
