"""Add guarded patient-credit refunds to the immutable ledger."""

from django.apps.registry import Apps
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.models import F, Q

REFUND_GUARD_SQL = """
CREATE OR REPLACE FUNCTION finance_validate_patient_credit_refund()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    current_balance bigint;
    ledger_balance numeric;
BEGIN
    IF NEW.entry_type = 'refund' THEN
        IF NEW.reason IS NULL OR char_length(btrim(NEW.reason)) = 0 THEN
            RAISE EXCEPTION 'A patient credit refund requires a non-empty reason';
        END IF;

        SELECT balance_rial
          INTO current_balance
          FROM finance_patientaccount
         WHERE id = NEW.account_id
         FOR UPDATE;

        SELECT COALESCE(SUM(balance_delta_rial), 0)::numeric
          INTO ledger_balance
          FROM finance_patientledgerentry
         WHERE account_id = NEW.account_id;

        IF current_balance IS NULL OR current_balance::numeric <> ledger_balance
           OR ledger_balance >= 0
           OR NEW.amount_rial::numeric > -ledger_balance THEN
            RAISE EXCEPTION 'A patient credit refund cannot exceed reconciled available patient credit';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER finance_patient_credit_refund_validate
BEFORE INSERT ON finance_patientledgerentry
FOR EACH ROW EXECUTE FUNCTION finance_validate_patient_credit_refund();
"""

REVERSE_REFUND_GUARD_SQL = """
DROP TRIGGER IF EXISTS finance_patient_credit_refund_validate ON finance_patientledgerentry;
DROP FUNCTION IF EXISTS finance_validate_patient_credit_refund();
"""


def add_refund_permission(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    PermissionCode.objects.using(schema_editor.connection.alias).get_or_create(
        code="payments.refund",
        defaults={
            "description": "Can refund patient payments and available patient credit",
            "is_active": True,
        },
    )


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0003_discounts_zero_receipts"),
    ]

    operations = [
        migrations.AlterField(
            model_name="patientledgerentry",
            name="entry_type",
            field=models.CharField(
                choices=[
                    ("obligation", "Patient obligation"),
                    ("receipt", "Payment receipt"),
                    ("discount", "Discount / write-off"),
                    ("credit", "Patient credit"),
                    ("refund", "Patient credit refund"),
                ],
                max_length=16,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="patientledgerentry",
            name="fin_ledger_delta_matches_type",
        ),
        migrations.AddConstraint(
            model_name="patientledgerentry",
            constraint=models.CheckConstraint(
                condition=(
                    Q(entry_type__in=("obligation", "refund"), balance_delta_rial=F("amount_rial"))
                    | Q(
                        entry_type__in=("receipt", "discount", "credit"),
                        balance_delta_rial=-F("amount_rial"),
                    )
                ),
                name="fin_ledger_delta_matches_type",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientledgerentry",
            constraint=models.CheckConstraint(
                condition=~Q(entry_type="refund") | ~Q(reason=""),
                name="fin_ledger_refund_reason_required",
            ),
        ),
        migrations.RunPython(add_refund_permission, migrations.RunPython.noop),
        migrations.RunSQL(REFUND_GUARD_SQL, REVERSE_REFUND_GUARD_SQL),
    ]
