from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def grant_history(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    db = schema_editor.connection.alias
    permission, _ = (
        apps.get_model("identity", "PermissionCode")
        .objects.using(db)
        .get_or_create(
            code="finance.patient_payment.history",
            defaults={
                "description": "View patient payments beyond today's register",
                "is_active": True,
            },
        )
    )
    extra = [
        apps.get_model("identity", "PermissionCode")
        .objects.using(db)
        .get_or_create(code=code, defaults={"description": description, "is_active": True})[0]
        for code, description in (
            ("insurance.referrals.update", "Edit unsent referral terms"),
            ("insurance.referrals.print", "Print insurance referral"),
            ("patients.print", "Print patient demographics"),
            ("appointments.print", "Print a patient appointment"),
            ("finance.patient_payment.print", "Print a patient payment receipt"),
        )
    ]
    for role in apps.get_model("identity", "Role").objects.using(db).filter(code="manager"):
        role.permissions.add(permission, *extra)


class Migration(migrations.Migration):
    dependencies = [("finance", "0006_fin15_reversal_authorization_and_transfer_reference")]
    operations = [migrations.RunPython(grant_history, migrations.RunPython.noop)]
