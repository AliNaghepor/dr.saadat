"""Reserve an explicit portion of an unallocated patient obligation."""

from django.db import migrations, models
from django.db.models import Q

FORWARD = """
CREATE OR REPLACE FUNCTION finance_validate_installment_plan()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    obligation_account uuid;
    obligation_type varchar(16);
    obligation_amount bigint;
BEGIN
    SELECT account_id, entry_type, amount_rial
      INTO obligation_account, obligation_type, obligation_amount
      FROM finance_patientledgerentry
     WHERE id = NEW.obligation_entry_id
     FOR UPDATE;
    IF obligation_account IS NULL
       OR obligation_account <> NEW.account_id
       OR obligation_type <> 'obligation' THEN
        RAISE EXCEPTION 'Installment plan must reference an obligation in the same patient account';
    END IF;
    IF NEW.principal_rial IS NOT NULL AND (
        NEW.principal_rial <= 0 OR NEW.principal_rial > obligation_amount
        OR EXISTS (
            SELECT 1 FROM finance_patientledgerallocation
              WHERE obligation_entry_id = NEW.obligation_entry_id
        )
    ) THEN
        RAISE EXCEPTION 'Chosen principal must be covered by an unallocated obligation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION finance_validate_installment_revision()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    obligation_amount bigint;
    plan_obligation uuid;
    allocation_obligation uuid;
    allocation_amount bigint;
    chosen_principal bigint;
BEGIN
    SELECT p.obligation_entry_id, e.amount_rial, p.principal_rial
      INTO plan_obligation, obligation_amount, chosen_principal
      FROM finance_patientinstallmentplan p
      JOIN finance_patientledgerentry e ON e.id = p.obligation_entry_id
     WHERE p.id = NEW.plan_id
     FOR UPDATE OF p, e;
    IF plan_obligation IS NULL OR NEW.down_payment_rial >= obligation_amount THEN
        RAISE EXCEPTION 'Installment down payment must be smaller than the obligation';
    END IF;
    IF chosen_principal IS NOT NULL AND NEW.down_payment_rial <> 0 THEN
        RAISE EXCEPTION 'A chosen principal cannot include a down payment';
    END IF;
    IF NEW.installment_count < 1 OR NEW.installment_count > 120 THEN
        RAISE EXCEPTION 'An installment plan must contain between 1 and 120 installments';
    END IF;
    IF NEW.revision_number > 1 AND length(btrim(NEW.reason)) = 0 THEN
        RAISE EXCEPTION 'An installment revision requires a reason';
    END IF;
    IF NEW.down_payment_rial = 0 AND NEW.down_payment_allocation_id IS NOT NULL THEN
        RAISE EXCEPTION 'Zero down payment cannot reference a ledger allocation';
    END IF;
    IF NEW.down_payment_rial > 0 THEN
        SELECT obligation_entry_id, amount_rial
          INTO allocation_obligation, allocation_amount
          FROM finance_patientledgerallocation
         WHERE id = NEW.down_payment_allocation_id
         FOR UPDATE;
        IF allocation_obligation IS DISTINCT FROM plan_obligation
           OR allocation_amount IS DISTINCT FROM NEW.down_payment_rial THEN
            RAISE EXCEPTION 'Down-payment allocation must exactly match the plan obligation and amount';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION finance_validate_installment_schedule()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    revision_row finance_patientinstallmentplanrevision%ROWTYPE;
    schedule_revision_id uuid;
    obligation_amount bigint;
    installment_total bigint;
    installment_rows bigint;
    first_sequence smallint;
    last_sequence smallint;
    invalid_sequence boolean;
BEGIN
    IF TG_TABLE_NAME = 'finance_patientinstallmentplanrevision' THEN
        schedule_revision_id := NEW.id;
    ELSE
        schedule_revision_id := NEW.revision_id;
    END IF;

    SELECT * INTO revision_row
      FROM finance_patientinstallmentplanrevision
     WHERE id = schedule_revision_id;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    SELECT COALESCE(p.principal_rial, e.amount_rial) INTO obligation_amount
      FROM finance_patientinstallmentplan p
      JOIN finance_patientledgerentry e ON e.id = p.obligation_entry_id
     WHERE p.id = revision_row.plan_id;

    SELECT COUNT(*), COALESCE(SUM(amount_rial), 0), MIN(sequence), MAX(sequence)
      INTO installment_rows, installment_total, first_sequence, last_sequence
      FROM finance_patientinstallment
     WHERE revision_id = revision_row.id;

    IF installment_rows <> revision_row.installment_count
       OR first_sequence <> 1
       OR last_sequence <> revision_row.installment_count
       OR installment_total <> obligation_amount - revision_row.down_payment_rial THEN
        RAISE EXCEPTION 'Installment rows must exactly cover the revised principal and count';
    END IF;

    SELECT EXISTS (
        SELECT 1
          FROM (
              SELECT sequence, due_date,
                     LAG(sequence) OVER (ORDER BY sequence) AS previous_sequence,
                     LAG(due_date) OVER (ORDER BY sequence) AS previous_due_date
                FROM finance_patientinstallment
               WHERE revision_id = revision_row.id
          ) ordered_rows
         WHERE (previous_sequence IS NOT NULL AND sequence <> previous_sequence + 1)
            OR (previous_due_date IS NOT NULL AND due_date <= previous_due_date)
    ) INTO invalid_sequence;

    IF invalid_sequence THEN
        RAISE EXCEPTION 'Installment sequence must be contiguous and due dates strictly increasing';
    END IF;
    RETURN NULL;
END;
$$;
"""

REVERSE = """
-- Do not remove the persisted principal when any existing schedule depends on it.
DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM finance_patientinstallmentplan p
        JOIN finance_patientledgerentry e ON e.id=p.obligation_entry_id
        WHERE p.principal_rial IS NOT NULL AND p.principal_rial <> e.amount_rial
    ) THEN
        RAISE EXCEPTION 'Cannot remove partial principal while partial installment plans exist';
    END IF;
END;
$$;

CREATE OR REPLACE FUNCTION finance_validate_installment_plan()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    obligation_account uuid;
    obligation_type varchar(16);
BEGIN
    SELECT account_id, entry_type
      INTO obligation_account, obligation_type
      FROM finance_patientledgerentry
     WHERE id = NEW.obligation_entry_id
     FOR UPDATE;
    IF obligation_account IS NULL
       OR obligation_account <> NEW.account_id
       OR obligation_type <> 'obligation' THEN
        RAISE EXCEPTION 'Installment plan must reference an obligation in the same patient account';
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION finance_validate_installment_revision()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    obligation_amount bigint;
    plan_obligation uuid;
    allocation_obligation uuid;
    allocation_amount bigint;
BEGIN
    SELECT p.obligation_entry_id, e.amount_rial
      INTO plan_obligation, obligation_amount
      FROM finance_patientinstallmentplan p
      JOIN finance_patientledgerentry e ON e.id = p.obligation_entry_id
     WHERE p.id = NEW.plan_id
     FOR UPDATE OF p, e;
    IF plan_obligation IS NULL OR NEW.down_payment_rial >= obligation_amount THEN
        RAISE EXCEPTION 'Installment down payment must be smaller than the obligation';
    END IF;
    IF NEW.installment_count < 1 OR NEW.installment_count > 120 THEN
        RAISE EXCEPTION 'An installment plan must contain between 1 and 120 installments';
    END IF;
    IF NEW.revision_number > 1 AND length(btrim(NEW.reason)) = 0 THEN
        RAISE EXCEPTION 'An installment revision requires a reason';
    END IF;
    IF NEW.down_payment_rial = 0 AND NEW.down_payment_allocation_id IS NOT NULL THEN
        RAISE EXCEPTION 'Zero down payment cannot reference a ledger allocation';
    END IF;
    IF NEW.down_payment_rial > 0 THEN
        SELECT obligation_entry_id, amount_rial
          INTO allocation_obligation, allocation_amount
          FROM finance_patientledgerallocation
         WHERE id = NEW.down_payment_allocation_id
         FOR UPDATE;
        IF allocation_obligation IS DISTINCT FROM plan_obligation
           OR allocation_amount IS DISTINCT FROM NEW.down_payment_rial THEN
            RAISE EXCEPTION 'Down-payment allocation must exactly match the plan obligation and amount';
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

CREATE OR REPLACE FUNCTION finance_validate_installment_schedule()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    revision_row finance_patientinstallmentplanrevision%ROWTYPE;
    schedule_revision_id uuid;
    obligation_amount bigint;
    installment_total bigint;
    installment_rows bigint;
    first_sequence smallint;
    last_sequence smallint;
    invalid_sequence boolean;
BEGIN
    IF TG_TABLE_NAME = 'finance_patientinstallmentplanrevision' THEN
        schedule_revision_id := NEW.id;
    ELSE
        schedule_revision_id := NEW.revision_id;
    END IF;

    SELECT * INTO revision_row
      FROM finance_patientinstallmentplanrevision
     WHERE id = schedule_revision_id;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;

    SELECT amount_rial INTO obligation_amount
      FROM finance_patientledgerentry
     WHERE id = (
         SELECT obligation_entry_id
           FROM finance_patientinstallmentplan
          WHERE id = revision_row.plan_id
     );

    SELECT COUNT(*), COALESCE(SUM(amount_rial), 0), MIN(sequence), MAX(sequence)
      INTO installment_rows, installment_total, first_sequence, last_sequence
      FROM finance_patientinstallment
     WHERE revision_id = revision_row.id;

    IF installment_rows <> revision_row.installment_count
       OR first_sequence <> 1
       OR last_sequence <> revision_row.installment_count
       OR installment_total <> obligation_amount - revision_row.down_payment_rial THEN
        RAISE EXCEPTION 'Installment rows must exactly cover the revised principal and count';
    END IF;

    SELECT EXISTS (
        SELECT 1
          FROM (
              SELECT sequence, due_date,
                     LAG(sequence) OVER (ORDER BY sequence) AS previous_sequence,
                     LAG(due_date) OVER (ORDER BY sequence) AS previous_due_date
                FROM finance_patientinstallment
               WHERE revision_id = revision_row.id
          ) ordered_rows
         WHERE (previous_sequence IS NOT NULL AND sequence <> previous_sequence + 1)
            OR (previous_due_date IS NOT NULL AND due_date <= previous_due_date)
    ) INTO invalid_sequence;

    IF invalid_sequence THEN
        RAISE EXCEPTION 'Installment sequence must be contiguous and due dates strictly increasing';
    END IF;
    RETURN NULL;
END;
$$;
"""


class Migration(migrations.Migration):
    dependencies = [("finance", "0013_salary_payment_tender")]
    operations = [
        migrations.AddField(
            model_name="patientinstallmentplan",
            name="principal_rial",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddConstraint(
            model_name="patientinstallmentplan",
            constraint=models.CheckConstraint(
                condition=Q(principal_rial__isnull=True) | Q(principal_rial__gt=0),
                name="fin_installment_plan_principal_positive",
            ),
        ),
        migrations.RunSQL(FORWARD, REVERSE),
    ]
