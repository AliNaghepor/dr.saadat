"""Add permissions for insurer tariff catalogue versions."""

from typing import Any

from django.conf import settings

from django.db import migrations


def add_permissions(apps: Any, schema_editor: Any) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    manager = PermissionCode.objects.using(schema_editor.connection.alias)
    for code, description in (
        ("insurance.tariff_versions.read", "Can read insurer tariff versions"),
        ("insurance.tariff_versions.create", "Can create and activate insurer tariff versions"),
    ):
        manager.get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    PermissionCode.objects.using(schema_editor.connection.alias).filter(
        code__in=["insurance.tariff_versions.read", "insurance.tariff_versions.create"]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0008_insurer_tariff_versions_and_referral_expiry"),
        ("identity", "0003_organization_permissions"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]
