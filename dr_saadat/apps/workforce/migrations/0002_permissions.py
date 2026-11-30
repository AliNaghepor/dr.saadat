from typing import Any

from django.db import migrations


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    database = schema_editor.connection.alias
    for code, description in [
        ("doctors.read", "Can read doctor profiles"),
        ("workforce.manage", "Can manage doctor profiles"),
        ("patients.assign_primary_doctor", "Can assign a patient's primary doctor"),
    ]:
        permission_model.objects.using(database).get_or_create(
            code=code, defaults={"description": description}
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code__in=["doctors.read", "workforce.manage", "patients.assign_primary_doctor"]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("identity", "0003_organization_permissions"),
        ("workforce", "0001_initial"),
    ]
    operations = [migrations.RunPython(add_permissions, remove_permissions)]
