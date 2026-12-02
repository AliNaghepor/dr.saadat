"""Add reasoned discounts and immutable zero-value receipts."""

import uuid

from django.apps.registry import Apps
from django.conf import settings
import django.db.models.deletion
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.models import Q


FINANCIAL_GUARD_SQL = """
CREATE OR REPLACE FUNCTION finance_validate_discount_entry()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    current_balance bigint;
BEGIN
    IF NEW.entry_type = 'discount' THEN
        IF NEW.reason IS NULL OR char_length(btrim(NEW.reason)) = 0 THEN
            RAISE EXCEPTION 'A patient discount requires a non-empty reason';
        END IF;
        SELECT balance_rial INTO current_balance
          FROM finance_patientaccount
         WHERE id = NEW.account_id
         FOR UPDATE;
        IF current_balance IS NULL OR current_balance <= 0
           OR NEW.amount_rial > current_balance THEN
            RAISE EXCEPTION 'A discount cannot exceed positive outstanding patient debt';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER finance_discount_entry_validate
BEFORE INSERT ON finance_patientledgerentry
FOR EACH ROW EXECUTE FUNCTION finance_validate_discount_entry();

CREATE OR REPLACE FUNCTION finance_validate_zero_receipt()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF NEW.reason IS NULL OR char_length(btrim(NEW.reason)) = 0 THEN
        RAISE EXCEPTION 'A zero receipt requires a non-empty reason';
    END IF;
    IF NEW.cash_amount_rial <> 0 OR NEW.card_amount_rial <> 0
       OR NEW.net_amount_rial <> 0 THEN
        RAISE EXCEPTION 'All zero receipt payment amounts must be zero';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER finance_zero_receipt_validate
BEFORE INSERT ON finance_patientzeroreceipt
FOR EACH ROW EXECUTE FUNCTION finance_validate_zero_receipt();

CREATE TRIGGER finance_zero_receipt_immutable
BEFORE UPDATE OR DELETE ON finance_patientzeroreceipt
FOR EACH ROW EXECUTE FUNCTION finance_reject_ledger_mutation();
"""

REVERSE_FINANCIAL_GUARD_SQL = """
DROP TRIGGER IF EXISTS finance_zero_receipt_immutable ON finance_patientzeroreceipt;
DROP TRIGGER IF EXISTS finance_zero_receipt_validate ON finance_patientzeroreceipt;
DROP FUNCTION IF EXISTS finance_validate_zero_receipt();
DROP TRIGGER IF EXISTS finance_discount_entry_validate ON finance_patientledgerentry;
DROP FUNCTION IF EXISTS finance_validate_discount_entry();
"""


def add_permissions(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    manager = PermissionCode.objects.using(schema_editor.connection.alias)
    for code, description in (
        ("finance.apply_patient_discount", "Can apply reasoned patient discounts"),
        ("finance.create_zero_receipt", "Can create zero-value patient receipts"),
        ("finance.view_zero_receipt", "Can read zero-value patient receipts"),
    ):
        manager.get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )


def remove_permissions(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    PermissionCode.objects.using(schema_editor.connection.alias).filter(
        code__in=(
            "finance.apply_patient_discount",
            "finance.create_zero_receipt",
            "finance.view_zero_receipt",
        )
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0002_installment_plans"),
    ]

    operations = [
        migrations.AddField(
            model_name="patientledgerentry",
            name="reason",
            field=models.CharField(blank=True, default="", max_length=500),
        ),
        migrations.AddConstraint(
            model_name="patientledgerentry",
            constraint=models.CheckConstraint(
                condition=~Q(entry_type="discount") | ~Q(reason=""),
                name="fin_ledger_discount_reason_required",
            ),
        ),
        migrations.AlterModelOptions(
            name="patientledgerentry",
            options={
                "ordering": ("created_at", "pk"),
                "permissions": [("apply_patient_discount", "Can apply patient discounts")],
            },
        ),
        migrations.CreateModel(
            name="PatientZeroReceipt",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("cash_amount_rial", models.PositiveBigIntegerField(default=0)),
                ("card_amount_rial", models.PositiveBigIntegerField(default=0)),
                ("net_amount_rial", models.PositiveBigIntegerField(default=0)),
                ("reason", models.CharField(max_length=500)),
                ("source_key", models.CharField(blank=True, default="", max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "account",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="zero_receipts",
                        to="finance.patientaccount",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_zero_receipts",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "ordering": ("created_at", "pk"),
                "permissions": [
                    ("create_zero_receipt", "Can create patient zero receipts"),
                    ("view_zero_receipt", "Can view patient zero receipts"),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="patientzeroreceipt",
            constraint=models.CheckConstraint(
                condition=Q(cash_amount_rial=0, card_amount_rial=0, net_amount_rial=0),
                name="fin_zero_receipt_amounts_zero",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientzeroreceipt",
            constraint=models.CheckConstraint(
                condition=Q(reason__gt=""),
                name="fin_zero_receipt_reason_required",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientzeroreceipt",
            constraint=models.UniqueConstraint(
                fields=("source_key",),
                condition=~Q(source_key=""),
                name="fin_zero_receipt_source_key_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="patientzeroreceipt",
            index=models.Index(
                fields=("account", "created_at"),
                name="fin_zero_receipt_account_idx",
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
        migrations.RunSQL(FINANCIAL_GUARD_SQL, REVERSE_FINANCIAL_GUARD_SQL),
    ]
