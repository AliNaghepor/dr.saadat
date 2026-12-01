"""Add insurer-owned insurance service catalog and permissions."""

import uuid
from typing import Any

from django.conf import settings
from django.db import migrations, models
from django.db.models import F
from django.db.models.functions import Lower

PERMISSIONS = (
    ("insurance.services.read", "Can read insurer service catalog"),
    ("insurance.services.create", "Can create insurer services"),
    ("insurance.services.update", "Can update insurer services"),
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
        ("insurance", "0002_tariffs"),
        ("identity", "0003_organization_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="InsuranceService",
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
                ("code", models.CharField(max_length=64)),
                ("title", models.CharField(max_length=250)),
                ("description", models.TextField(blank=True, default="")),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="created_insurance_services",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "insurer",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="insurance_services",
                        to="insurance.insurer",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="updated_insurance_services",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("title", "code", "pk"),
                "indexes": [
                    models.Index(
                        fields=["insurer", "is_active", "title"],
                        name="ins_service_active_title_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        F("insurer_id"),
                        Lower("code"),
                        name="ins_service_insurer_code_ci_uniq",
                    ),
                ],
            },
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
