"""Register independently assignable installment creation and payment permissions."""

from django.db import migrations


def register_installment_commands(apps, schema_editor):
    alias = schema_editor.connection.alias
    permissions = apps.get_model("identity", "PermissionCode").objects.using(alias)
    roles = apps.get_model("identity", "Role").objects.using(alias)
    for code, description in (
        ("finance.create_installment_plan", "Create a patient's installment schedule"),
        ("finance.allocate_installment_payment", "Record a patient's installment payment"),
    ):
        permission, _ = permissions.get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )
        for role in roles.filter(code__in=("manager", "receptionist", "reception", "secretary")):
            role.permissions.add(permission)


class Migration(migrations.Migration):
    dependencies = [("finance", "0009_installment_read_permission")]
    operations = [migrations.RunPython(register_installment_commands, migrations.RunPython.noop)]
