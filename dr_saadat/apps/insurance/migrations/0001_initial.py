"""Create insurer and dated insurance contract foundations."""

import uuid
from typing import Any

from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q
from django.db.models.functions import Lower

PERMISSIONS = (
    ("insurance.insurers.read", "Can read insurers"),
    ("insurance.insurers.create", "Can create insurers"),
    ("insurance.insurers.update", "Can update insurers"),
    ("insurance.contracts.read", "Can read insurance contracts"),
    ("insurance.contracts.create", "Can create insurance contracts"),
    ("insurance.contracts.update", "Can update draft insurance contracts"),
    ("insurance.contracts.activate", "Can activate insurance contracts"),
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
    initial = True

    dependencies = [
        ("identity", "0003_organization_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Insurer",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("code", models.CharField(max_length=32, unique=True)),
                ("name", models.CharField(max_length=200)),
                ("contact_person", models.CharField(blank=True, default="", max_length=150)),
                ("phone", models.CharField(blank=True, default="", max_length=32)),
                ("email", models.EmailField(blank=True, default="", max_length=254)),
                ("address", models.TextField(blank=True, default="")),
                ("notes", models.TextField(blank=True, default="")),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="created_insurers",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="updated_insurers",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("name", "pk"),
                "indexes": [
                    models.Index(fields=["is_active", "name"], name="insurance_insurer_active_idx"),
                ],
                "constraints": [
                    models.UniqueConstraint(Lower("name"), name="insurance_insurer_name_ci_uniq"),
                ],
            },
        ),
        migrations.CreateModel(
            name="InsuranceContract",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("contract_number", models.CharField(max_length=64)),
                ("name", models.CharField(max_length=200)),
                ("valid_from", models.DateField()),
                ("valid_to", models.DateField(blank=True, null=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("draft", "Draft"),
                            ("active", "Active"),
                            ("suspended", "Suspended"),
                            ("terminated", "Terminated"),
                        ],
                        default="draft",
                        max_length=12,
                    ),
                ),
                ("notes", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="created_insurance_contracts",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "insurer",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="contracts",
                        to="insurance.insurer",
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="updated_insurance_contracts",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("-valid_from", "insurer__name", "contract_number"),
                "indexes": [
                    models.Index(
                        fields=["insurer", "status", "valid_from"],
                        name="insurance_contract_state_idx",
                    ),
                    models.Index(
                        fields=["status", "valid_to"],
                        name="ins_contract_valid_to_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("insurer", "contract_number"),
                        name="ins_contract_number_uniq",
                    ),
                    models.CheckConstraint(
                        condition=Q(valid_to__isnull=True) | Q(valid_to__gte=F("valid_from")),
                        name="ins_contract_dates_valid",
                    ),
                ],
            },
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
