"""Grant existing zero-receipt permissions to the intended clinic roles."""

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def grant_zero_receipts(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    alias = schema_editor.connection.alias
    permissions = apps.get_model("identity", "PermissionCode").objects.using(alias)
    roles = apps.get_model("identity", "Role").objects.using(alias)
    zero_receipts = list(
        permissions.filter(
            code__in=("finance.create_zero_receipt", "finance.view_zero_receipt"),
            is_active=True,
        )
    )
    for role in roles.filter(code__in=("manager", "receptionist", "reception", "secretary")):
        role.permissions.add(*zero_receipts)
    discount = permissions.filter(code="finance.apply_patient_discount", is_active=True).first()
    if discount is not None:
        for role in roles.filter(code="manager"):
            role.permissions.add(discount)


class Migration(migrations.Migration):
    dependencies = [("finance", "0010_installment_write_permissions")]
    operations = [migrations.RunPython(grant_zero_receipts, migrations.RunPython.noop)]
