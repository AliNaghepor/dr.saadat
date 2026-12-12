"""Expose the existing installment-view permission in clinic role administration."""

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def register_installment_read(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    alias = schema_editor.connection.alias
    permission, _ = (
        apps.get_model("identity", "PermissionCode")
        .objects.using(alias)
        .get_or_create(
            code="finance.view_installment_plan",
            defaults={
                "description": "View the current installment schedule of one patient",
                "is_active": True,
            },
        )
    )
    for role in (
        apps.get_model("identity", "Role")
        .objects.using(alias)
        .filter(code__in=("manager", "receptionist", "reception", "secretary"))
    ):
        role.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [("finance", "0008_patient_summary_read")]
    operations = [migrations.RunPython(register_installment_read, migrations.RunPython.noop)]
