from typing import Any

from django.db import migrations


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).get_or_create(
        code="finance.reports.view",
        defaults={"description": "Can view aggregated clinic finance reports"},
    )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code="finance.reports.view"
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0006_fin15_reversal_authorization_and_transfer_reference"),
    ]

    operations = [
        migrations.RunPython(add_permissions, remove_permissions),
    ]
