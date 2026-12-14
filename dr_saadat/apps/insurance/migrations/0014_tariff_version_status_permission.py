"""Allow a manager to explicitly change the availability of one insurer's tariff version."""

from typing import Any

from django.db import migrations

CODE = "insurance.tariff_versions.change_status"


def register_permission(apps: Any, schema_editor: Any) -> None:
    alias = schema_editor.connection.alias
    permission, _ = (
        apps.get_model("identity", "PermissionCode")
        .objects.using(alias)
        .get_or_create(
            code=CODE,
            defaults={"description": "Can activate or deactivate an insurer tariff version"},
        )
    )
    manager, _ = (
        apps.get_model("identity", "Role")
        .objects.using(alias)
        .get_or_create(code="manager", defaults={"name": "Manager"})
    )
    manager.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0013_claim_batch_operational_dates"),
    ]

    operations = [migrations.RunPython(register_permission, migrations.RunPython.noop)]
