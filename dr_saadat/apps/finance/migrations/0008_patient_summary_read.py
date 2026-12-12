from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def grant_patient_summary(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    alias = schema_editor.connection.alias
    permission, _ = (
        apps.get_model("identity", "PermissionCode")
        .objects.using(alias)
        .get_or_create(
            code="finance.patient_summary.read",
            defaults={
                "description": "View a single patient's debt, credit and remaining installments",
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
    dependencies = [("finance", "0007_payment_history")]
    operations = [migrations.RunPython(grant_patient_summary, migrations.RunPython.noop)]
