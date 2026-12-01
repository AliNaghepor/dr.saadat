"""Add explicit permission to read insurance-only treatments."""

from typing import Any

from django.db import migrations


def add_permission(apps: Any, schema_editor: Any) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    PermissionCode.objects.using(schema_editor.connection.alias).get_or_create(
        code="treatments.insurance_only.read",
        defaults={
            "description": "Can read insurance-only treatments and their history",
            "is_active": True,
        },
    )


def remove_permission(apps: Any, schema_editor: Any) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    PermissionCode.objects.using(schema_editor.connection.alias).filter(
        code="treatments.insurance_only.read"
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("treatments", "0010_treatment_insurance_only_permission")]

    operations = [migrations.RunPython(add_permission, remove_permission)]
