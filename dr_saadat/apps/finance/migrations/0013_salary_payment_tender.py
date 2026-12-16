"""Persist salary deductions as a distinct non-cash tender."""

from django.apps.registry import Apps
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.models import Q

UPGRADE_SQL = """
CREATE OR REPLACE FUNCTION finance_validate_patient_payment_tender()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    ledger_type varchar(16);
    ledger_amount bigint;
    selected_channel_type varchar(20);
    channel_active boolean;
BEGIN
    SELECT entry_type, amount_rial
      INTO ledger_type, ledger_amount
      FROM finance_patientledgerentry
     WHERE id = NEW.ledger_entry_id
     FOR UPDATE;
    IF NOT FOUND OR ledger_type <> 'receipt'
       OR ledger_amount <> (
           NEW.cash_amount_rial + NEW.card_amount_rial + NEW.transfer_amount_rial
           + NEW.salary_amount_rial
       ) THEN
        RAISE EXCEPTION 'Patient tender must exactly match a patient receipt ledger entry';
    END IF;

    IF NEW.card_amount_rial > 0 THEN
        IF char_length(btrim(NEW.tracking_number)) NOT BETWEEN 1 AND 120 THEN
            RAISE EXCEPTION 'Card tracking number length is invalid';
        END IF;
        SELECT channel.channel_type, channel.is_active
          INTO selected_channel_type, channel_active
          FROM finance_paymentchannel AS channel
         WHERE channel.id = NEW.payment_channel_id
         FOR SHARE;
        IF NOT FOUND OR selected_channel_type <> 'card_terminal'
           OR channel_active IS NOT TRUE
           OR char_length(btrim(NEW.tracking_number)) = 0 THEN
            RAISE EXCEPTION 'Card tender requires an active card terminal and tracking number';
        END IF;
    ELSIF NEW.payment_channel_id IS NOT NULL OR NEW.tracking_number <> '' THEN
        RAISE EXCEPTION 'Tender without a card amount cannot contain card channel metadata';
    END IF;

    IF NEW.transfer_amount_rial > 0 THEN
        SELECT channel.channel_type, channel.is_active
          INTO selected_channel_type, channel_active
          FROM finance_paymentchannel AS channel
         WHERE channel.id = NEW.bank_account_id
         FOR SHARE;
        IF NOT FOUND OR selected_channel_type <> 'bank_account'
           OR channel_active IS NOT TRUE
           OR char_length(btrim(NEW.payment_reference)) NOT BETWEEN 1 AND 120 THEN
            RAISE EXCEPTION 'Bank transfer tender requires an active bank account and reference';
        END IF;
    ELSIF NEW.bank_account_id IS NOT NULL OR NEW.payment_reference <> '' THEN
        RAISE EXCEPTION 'Tender without a transfer amount cannot contain bank metadata';
    END IF;

    RETURN NEW;
END;
$$;
"""
DOWNGRADE_SQL = UPGRADE_SQL.replace("\n           + NEW.salary_amount_rial", "")


def refuse_salary_data_loss(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    tender = apps.get_model("finance", "PatientPaymentTender")
    if (
        tender.objects.using(schema_editor.connection.alias)
        .filter(salary_amount_rial__gt=0)
        .exists()
    ):
        raise ValueError("Reconcile salary payments before reversing this migration.")


class Migration(migrations.Migration):
    dependencies = [("finance", "0012_patient_tender_tracking_serial")]

    operations = [
        migrations.AddField(
            model_name="patientpaymenttender",
            name="salary_amount_rial",
            field=models.PositiveBigIntegerField(default=0),
        ),
        migrations.RemoveConstraint(
            model_name="patientpaymenttender", name="fin_patient_tender_positive"
        ),
        migrations.AddConstraint(
            model_name="patientpaymenttender",
            constraint=models.CheckConstraint(
                condition=(
                    Q(cash_amount_rial__gt=0)
                    | Q(card_amount_rial__gt=0)
                    | Q(transfer_amount_rial__gt=0)
                    | Q(salary_amount_rial__gt=0)
                ),
                name="fin_patient_tender_positive",
            ),
        ),
        migrations.RunSQL(UPGRADE_SQL, DOWNGRADE_SQL),
        migrations.RunPython(migrations.RunPython.noop, refuse_salary_data_loss),
    ]
