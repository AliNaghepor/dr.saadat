from django.db import migrations, models


def register_visibility_permission(apps, schema_editor):
    alias = schema_editor.connection.alias
    permission, _ = (
        apps.get_model("identity", "PermissionCode")
        .objects.using(alias)
        .get_or_create(
            code="treatments.hidden.manage",
            defaults={
                "description": "Manage treatment visibility for reception",
                "is_active": True,
            },
        )
    )
    for role in apps.get_model("identity", "Role").objects.using(alias).filter(code="manager"):
        role.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [("treatments", "0011_treatment_insurance_only_read_permission")]
    operations = [
        migrations.AddField(
            model_name="treatmentitem",
            name="hidden_from_reception",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(register_visibility_permission, migrations.RunPython.noop),
    ]
