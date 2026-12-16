"""Ensure an upgraded built-in manager can use the existing assignment grant."""

from typing import Any

from django.db import migrations


def grant_to_builtin_manager(apps: Any, schema_editor: Any) -> None:
    alias = schema_editor.connection.alias
    roles = apps.get_model("identity", "Role").objects.using(alias)
    # Permission data may be absent after a legacy schema round trip or flush.
    # Recreate only the known grant; do not reactivate an existing disabled grant.
    permission, _ = (
        apps.get_model("identity", "PermissionCode")
        .objects.using(alias)
        .get_or_create(
            code="patients.assign_primary_doctor",
            defaults={
                "description": "Assign or reassign the patient's primary doctor",
                "is_active": True,
            },
        )
    )
    for manager in roles.filter(code="manager"):
        manager.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [
        ("workforce", "0009_staff_advance_expense"),
        ("finance", "0012_patient_tender_tracking_serial"),
    ]
    # A manager could already have held the grant before this migration.
    operations = [migrations.RunPython(grant_to_builtin_manager, migrations.RunPython.noop)]
