"""Ensure an upgraded built-in manager can use the existing assignment grant."""

from typing import Any

from django.db import migrations


def grant_to_builtin_manager(apps: Any, schema_editor: Any) -> None:
    alias = schema_editor.connection.alias
    roles = apps.get_model("identity", "Role").objects.using(alias)
    permission = apps.get_model("identity", "PermissionCode").objects.using(alias).get(
        code="patients.assign_primary_doctor"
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
