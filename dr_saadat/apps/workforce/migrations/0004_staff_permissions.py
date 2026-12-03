"""Register staff directory permissions."""

from typing import Any

from django.db import migrations


PERMISSIONS = [
    ("staff.directory.view", "Can view staff directory"),
    ("staff.directory.manage", "Can create and update staff directory profiles"),
]


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    database = schema_editor.connection.alias
    for code, description in PERMISSIONS:
        permission_model.objects.using(database).get_or_create(
            code=code, defaults={"description": description}
        )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code__in=[code for code, _ in PERMISSIONS]
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("identity", "0003_organization_permissions"),
        ("workforce", "0003_staff_member"),
    ]
    operations = [migrations.RunPython(add_permissions, remove_permissions)]
