from typing import Any

from django.db import migrations


PERMISSIONS = [
    ("appointments.read", "Can read appointments"),
    ("appointments.create", "Can create appointments"),
    ("appointments.update", "Can update appointments"),
    ("appointments.cancel", "Can cancel appointments"),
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
        ("appointments", "0001_initial"),
        ("identity", "0003_organization_permissions"),
    ]

    operations = [migrations.RunPython(add_permissions, remove_permissions)]
