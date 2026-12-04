"""Add controlled stock adjustments to the immutable inventory ledger."""

from typing import Any

from django.db import migrations, models
from django.db.models import F, Q


def add_adjustment_permission(apps: Any, schema_editor: Any) -> None:
    permission = apps.get_model("identity", "PermissionCode")
    permission.objects.using(schema_editor.connection.alias).get_or_create(
        code="inventory.stock.adjust",
        defaults={
            "description": "Can record positive or negative stock adjustments",
            "is_active": True,
        },
    )


def remove_adjustment_permission(apps: Any, schema_editor: Any) -> None:
    permission = apps.get_model("identity", "PermissionCode")
    permission.objects.using(schema_editor.connection.alias).filter(
        code="inventory.stock.adjust"
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0001_initial"),
    ]

    operations = [
        migrations.AlterField(
            model_name="inventorymovement",
            name="kind",
            field=models.CharField(
                choices=[
                    ("opening", "Opening balance"),
                    ("inbound", "Inbound"),
                    ("outbound", "Outbound"),
                    ("adjustment", "Stock adjustment"),
                    ("consumption", "Treatment consumption"),
                    ("transfer_out", "Transfer out"),
                    ("transfer_in", "Transfer in"),
                ],
                max_length=16,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="inventorymovement",
            name="inv_movement_signed_quantity_matches_kind",
        ),
        migrations.AddConstraint(
            model_name="inventorymovement",
            constraint=models.CheckConstraint(
                condition=(
                    Q(
                        kind__in=["opening", "inbound", "transfer_in"],
                        signed_quantity=F("quantity"),
                    )
                    | Q(
                        kind__in=["outbound", "consumption", "transfer_out"],
                        signed_quantity=-F("quantity"),
                    )
                    | Q(kind="adjustment", signed_quantity=F("quantity"))
                    | Q(kind="adjustment", signed_quantity=-F("quantity"))
                ),
                name="inv_movement_signed_quantity_matches_kind",
            ),
        ),
        migrations.RunPython(add_adjustment_permission, remove_adjustment_permission),
    ]
