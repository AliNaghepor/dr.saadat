from typing import Any

from django.db import migrations


def add_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).get_or_create(
        code="organizations.manage",
        defaults={"description": "Can manage clinic organizations"},
    )


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code="organizations.manage"
    ).delete()


class Migration(migrations.Migration):
    dependencies = [("identity", "0002_login_throttle")]

    operations = [migrations.RunPython(add_permissions, remove_permissions)]
