"""Remove patient archiving from the product and permission catalog."""

from typing import Any

from django.db import migrations


def remove_patient_archive_permission(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).filter(
        code="patients.archive"
    ).delete()


def restore_patient_archive_permission(apps: Any, schema_editor: Any) -> None:
    permission_model = apps.get_model("identity", "PermissionCode")
    permission_model.objects.using(schema_editor.connection.alias).get_or_create(
        code="patients.archive",
        defaults={"description": "Can archive patients", "is_active": True},
    )


class Migration(migrations.Migration):
    dependencies = [
        ("identity", "0003_organization_permissions"),
        ("patients", "0003_primary_doctor"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="patient",
            name="is_archived",
        ),
        migrations.RunPython(
            remove_patient_archive_permission,
            restore_patient_archive_permission,
        ),
    ]
