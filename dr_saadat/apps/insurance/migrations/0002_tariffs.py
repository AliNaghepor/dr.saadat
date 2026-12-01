"""Add manageable tariff catalog and immutable effective-dated price versions."""

import uuid
from typing import Any

from django.conf import settings
from django.db import migrations, models
from django.db.models import F, Q
from django.db.models.functions import Lower


PERMISSIONS = (
    ("insurance.tariff_categories.read", "Can read tariff categories"),
    ("insurance.tariff_categories.create", "Can create tariff categories"),
    ("insurance.tariff_categories.update", "Can update tariff categories"),
    ("insurance.tariffs.read", "Can read tariffs"),
    ("insurance.tariffs.create", "Can create tariffs"),
    ("insurance.tariffs.update", "Can update tariffs"),
    ("insurance.tariff_versions.read", "Can read tariff price versions"),
    ("insurance.tariff_versions.create", "Can create tariff price versions"),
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
        ("insurance", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="TariffCategory",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("code", models.CharField(max_length=32, unique=True)),
                ("name", models.CharField(max_length=150)),
                ("description", models.TextField(blank=True, default="")),
                ("sort_order", models.PositiveSmallIntegerField(default=0)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="created_tariff_categories",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="updated_tariff_categories",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("sort_order", "name", "pk"),
                "indexes": [
                    models.Index(
                        fields=["is_active", "sort_order"],
                        name="ins_tariff_cat_active_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        Lower("name"),
                        name="ins_tariff_cat_name_ci_uniq",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="Tariff",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("code", models.CharField(max_length=64, unique=True)),
                ("name", models.CharField(max_length=250)),
                ("description", models.TextField(blank=True, default="")),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "category",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="tariffs",
                        to="insurance.tariffcategory",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="created_tariffs",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="updated_tariffs",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("category__sort_order", "name", "pk"),
                "indexes": [
                    models.Index(
                        fields=["category", "is_active"],
                        name="ins_tariff_category_active_idx",
                    ),
                    models.Index(
                        fields=["is_active", "code"],
                        name="ins_tariff_active_code_idx",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="TariffVersion",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("version_number", models.PositiveIntegerField()),
                ("price_rial", models.PositiveBigIntegerField()),
                ("valid_from", models.DateField()),
                ("valid_to", models.DateField(blank=True, null=True)),
                ("notes", models.TextField(blank=True, default="")),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="created_tariff_versions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "tariff",
                    models.ForeignKey(
                        on_delete=models.PROTECT,
                        related_name="versions",
                        to="insurance.tariff",
                    ),
                ),
            ],
            options={
                "ordering": ("-version_number",),
                "indexes": [
                    models.Index(
                        fields=["tariff", "valid_from", "valid_to"],
                        name="ins_tariff_version_dates_idx",
                    ),
                ],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("tariff", "version_number"),
                        name="ins_tariff_version_number_uniq",
                    ),
                    models.UniqueConstraint(
                        fields=("tariff", "valid_from"),
                        name="ins_tariff_version_start_uniq",
                    ),
                    models.CheckConstraint(
                        condition=Q(version_number__gte=1),
                        name="ins_tariff_ver_num_positive",
                    ),
                    models.CheckConstraint(
                        condition=Q(valid_to__isnull=True) | Q(valid_to__gte=F("valid_from")),
                        name="ins_tariff_version_dates_valid",
                    ),
                ],
            },
        ),
        migrations.RunPython(add_permissions, remove_permissions),
    ]
