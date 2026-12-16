"""Support account-wide installment plans without rewriting historical ledger entries."""

import django.db.models.deletion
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
    account_balance bigint;
    reserved numeric;
BEGIN
    IF NEW.obligation_entry_id IS NULL THEN
        SELECT balance_rial INTO account_balance FROM finance_patientaccount
         WHERE id = NEW.account_id FOR UPDATE;
        SELECT COALESCE(SUM(i.amount_rial - i.carried_paid_amount_rial - COALESCE((
            SELECT SUM(m.amount_rial) FROM finance_patientinstallmentpayment m
             WHERE m.installment_id = i.id
        ), 0)), 0) INTO reserved
          FROM finance_patientinstallment i
          JOIN finance_patientinstallmentplanrevision r ON r.id = i.revision_id
          JOIN finance_patientinstallmentplan p ON p.id = r.plan_id
         WHERE p.account_id = NEW.account_id
           AND r.revision_number = (SELECT MAX(r2.revision_number)
               FROM finance_patientinstallmentplanrevision r2 WHERE r2.plan_id = p.id)
           AND NOT EXISTS (SELECT 1 FROM finance_patientinstallmentcancellation c
               WHERE c.installment_id = i.id);
        IF account_balance IS NULL OR NEW.principal_rial IS NULL
           OR NEW.principal_rial <= 0 OR btrim(NEW.creation_key) = ''
           OR NEW.principal_rial > GREATEST(0, account_balance - reserved) THEN
            RAISE EXCEPTION 'Account plan exceeds ordinary outstanding debt or lacks creation key';
        END IF;
        RETURN NEW;
    END IF;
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
    SELECT obligation_entry_id, principal_rial INTO plan_obligation, chosen_principal
      FROM finance_patientinstallmentplan WHERE id = NEW.plan_id FOR UPDATE;
    IF FOUND AND plan_obligation IS NULL THEN
        IF chosen_principal IS NULL OR NEW.down_payment_rial <> 0
           OR NEW.down_payment_allocation_id IS NOT NULL
           OR NEW.installment_count < 1 OR NEW.installment_count > 120
           OR (NEW.revision_number > 1 AND length(btrim(NEW.reason)) = 0) THEN
            RAISE EXCEPTION 'Invalid account installment revision';
        END IF;
        RETURN NEW;
    END IF;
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
      LEFT JOIN finance_patientledgerentry e ON e.id = p.obligation_entry_id
     WHERE p.id = revision_row.plan_id;

    SELECT COUNT(*), COALESCE(SUM(amount_rial), 0), MIN(sequence), MAX(sequence)
      INTO installment_rows, installment_total, first_sequence, last_sequence
      FROM finance_patientinstallment
     WHERE revision_id = revision_row.id;

    IF obligation_amount IS NULL OR installment_rows <> revision_row.installment_count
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

CREATE OR REPLACE FUNCTION finance_validate_installment_payment()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    installment_row finance_patientinstallment%ROWTYPE;
    v_plan_id uuid;
    latest_revision_id uuid;
    plan_obligation uuid;
    plan_account uuid;
    plan_created timestamptz;
    allocation_account uuid;
    credit_account uuid;
    credit_created timestamptz;
    allocation_obligation uuid;
    allocation_amount bigint;
    installment_paid bigint;
    allocation_mapped bigint;
BEGIN
    SELECT r.plan_id INTO v_plan_id
      FROM finance_patientinstallment i
      JOIN finance_patientinstallmentplanrevision r ON r.id = i.revision_id
     WHERE i.id = NEW.installment_id;
    IF v_plan_id IS NULL THEN
        RAISE EXCEPTION 'Installment does not exist';
    END IF;

    -- Match the service lock order so revisions and payments serialize safely.
    PERFORM 1
      FROM finance_patientinstallmentplan
     WHERE id = v_plan_id
     FOR UPDATE;
    SELECT * INTO installment_row
      FROM finance_patientinstallment
     WHERE id = NEW.installment_id
     FOR UPDATE;
    SELECT id INTO latest_revision_id
      FROM finance_patientinstallmentplanrevision
     WHERE plan_id = v_plan_id
     ORDER BY revision_number DESC
     LIMIT 1;
    SELECT p.obligation_entry_id, p.account_id, p.created_at
      INTO plan_obligation, plan_account, plan_created
      FROM finance_patientinstallmentplan p
     WHERE p.id = v_plan_id;
    SELECT obligation_entry_id, amount_rial
      INTO allocation_obligation, allocation_amount
      FROM finance_patientledgerallocation
     WHERE id = NEW.ledger_allocation_id
     FOR UPDATE;
    SELECT o.account_id, c.account_id, c.created_at
      INTO allocation_account, credit_account, credit_created
      FROM finance_patientledgerallocation a
      JOIN finance_patientledgerentry o ON o.id = a.obligation_entry_id
      JOIN finance_patientledgerentry c ON c.id = a.credit_entry_id
     WHERE a.id = NEW.ledger_allocation_id;
    IF installment_row.id IS NULL
       OR installment_row.revision_id IS DISTINCT FROM latest_revision_id
       OR (plan_obligation IS NOT NULL AND allocation_obligation IS DISTINCT FROM plan_obligation)
       OR (plan_obligation IS NULL AND (
           allocation_account IS DISTINCT FROM plan_account
           OR credit_account IS DISTINCT FROM plan_account
           OR credit_created IS NULL OR credit_created < plan_created
       ))
       OR NEW.amount_rial <= 0
       OR EXISTS (
            SELECT 1
              FROM finance_patientinstallmentplanrevision r
             WHERE r.id = installment_row.revision_id
               AND r.down_payment_allocation_id = NEW.ledger_allocation_id
       ) THEN
        RAISE EXCEPTION 'Installment payment must map an allocation for the same obligation';
    END IF;
    SELECT COALESCE(sum(amount_rial), 0) INTO installment_paid
      FROM finance_patientinstallmentpayment
     WHERE installment_id = NEW.installment_id;
    SELECT COALESCE(sum(amount_rial), 0) INTO allocation_mapped
      FROM finance_patientinstallmentpayment
     WHERE ledger_allocation_id = NEW.ledger_allocation_id;
    IF installment_row.carried_paid_amount_rial + installment_paid + NEW.amount_rial
          > installment_row.amount_rial
       OR allocation_mapped + NEW.amount_rial > allocation_amount THEN
        RAISE EXCEPTION 'Installment payment exceeds installment or allocation capacity';
    END IF;
    RETURN NEW;
END;
$$;
"""

REVERSE = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM finance_patientinstallmentplan WHERE obligation_entry_id IS NULL) THEN
        RAISE EXCEPTION 'Cannot remove account installment plans with existing financial history';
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

CREATE OR REPLACE FUNCTION finance_validate_installment_payment()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    installment_row finance_patientinstallment%ROWTYPE;
    v_plan_id uuid;
    latest_revision_id uuid;
    plan_obligation uuid;
    allocation_obligation uuid;
    allocation_amount bigint;
    installment_paid bigint;
    allocation_mapped bigint;
BEGIN
    SELECT r.plan_id INTO v_plan_id
      FROM finance_patientinstallment i
      JOIN finance_patientinstallmentplanrevision r ON r.id = i.revision_id
     WHERE i.id = NEW.installment_id;
    IF v_plan_id IS NULL THEN
        RAISE EXCEPTION 'Installment does not exist';
    END IF;

    -- Match the service lock order so revisions and payments serialize safely.
    PERFORM 1
      FROM finance_patientinstallmentplan
     WHERE id = v_plan_id
     FOR UPDATE;
    SELECT * INTO installment_row
      FROM finance_patientinstallment
     WHERE id = NEW.installment_id
     FOR UPDATE;
    SELECT id INTO latest_revision_id
      FROM finance_patientinstallmentplanrevision
     WHERE plan_id = v_plan_id
     ORDER BY revision_number DESC
     LIMIT 1;
    SELECT p.obligation_entry_id INTO plan_obligation
      FROM finance_patientinstallmentplan p
     WHERE p.id = v_plan_id;
    SELECT obligation_entry_id, amount_rial
      INTO allocation_obligation, allocation_amount
      FROM finance_patientledgerallocation
     WHERE id = NEW.ledger_allocation_id
     FOR UPDATE;
    IF installment_row.id IS NULL
       OR installment_row.revision_id IS DISTINCT FROM latest_revision_id
       OR allocation_obligation IS DISTINCT FROM plan_obligation
       OR NEW.amount_rial <= 0
       OR EXISTS (
            SELECT 1
              FROM finance_patientinstallmentplanrevision r
             WHERE r.id = installment_row.revision_id
               AND r.down_payment_allocation_id = NEW.ledger_allocation_id
       ) THEN
        RAISE EXCEPTION 'Installment payment must map an allocation for the same obligation';
    END IF;
    SELECT COALESCE(sum(amount_rial), 0) INTO installment_paid
      FROM finance_patientinstallmentpayment
     WHERE installment_id = NEW.installment_id;
    SELECT COALESCE(sum(amount_rial), 0) INTO allocation_mapped
      FROM finance_patientinstallmentpayment
     WHERE ledger_allocation_id = NEW.ledger_allocation_id;
    IF installment_row.carried_paid_amount_rial + installment_paid + NEW.amount_rial
          > installment_row.amount_rial
       OR allocation_mapped + NEW.amount_rial > allocation_amount THEN
        RAISE EXCEPTION 'Installment payment exceeds installment or allocation capacity';
    END IF;
    RETURN NEW;
END;
$$;
"""


class Migration(migrations.Migration):
    dependencies = [("finance", "0015_installment_cancellation")]

    operations = [
        migrations.AlterField(
            model_name="patientinstallmentplan",
            name="obligation_entry",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="installment_plans",
                to="finance.patientledgerentry",
            ),
        ),
        migrations.AddField(
            model_name="patientinstallmentplan",
            name="creation_key",
            field=models.CharField(blank=True, default="", max_length=128),
        ),
        migrations.AddConstraint(
            model_name="patientinstallmentplan",
            constraint=models.CheckConstraint(
                condition=Q(obligation_entry__isnull=False)
                | (Q(principal_rial__isnull=False) & ~Q(creation_key="")),
                name="fin_account_plan_has_principal_key",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientinstallmentplan",
            constraint=models.UniqueConstraint(
                fields=("account", "creation_key"),
                condition=~Q(creation_key=""),
                name="fin_account_plan_creation_key_uniq",
            ),
        ),
        migrations.RunSQL(FORWARD, REVERSE),
    ]
