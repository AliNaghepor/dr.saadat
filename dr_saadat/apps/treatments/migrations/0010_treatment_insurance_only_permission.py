"""Add explicit permission to create insurance-only treatments."""

from typing import Any

from django.conf import settings
from django.db import migrations


def add_permissions(apps: Any, schema_editor: Any) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    manager = PermissionCode.objects.using(schema_editor.connection.alias)
    manager.get_or_create(
        code="treatments.insurance_only.create",
        defaults={
            "description": "Can create or enable insurance-only treatments",
            "is_active": True,
        },
    )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    PermissionCode.objects.using(schema_editor.connection.alias).filter(
        code="treatments.insurance_only.create"
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("identity", "0003_organization_permissions"),
        ("treatments", "0009_treatment_insurance_only_mode"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]
