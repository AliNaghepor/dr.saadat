"""Create revisioned patient installment schedules."""

import uuid

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q

INSTALLMENT_SQL = """
CREATE OR REPLACE FUNCTION finance_reject_installment_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Patient installment history is append-only';
END;
$$;

CREATE TRIGGER finance_installment_plan_immutable
BEFORE UPDATE OR DELETE ON finance_patientinstallmentplan
FOR EACH ROW EXECUTE FUNCTION finance_reject_installment_mutation();

CREATE TRIGGER finance_installment_revision_immutable
BEFORE UPDATE OR DELETE ON finance_patientinstallmentplanrevision
FOR EACH ROW EXECUTE FUNCTION finance_reject_installment_mutation();

CREATE TRIGGER finance_installment_row_immutable
BEFORE UPDATE OR DELETE ON finance_patientinstallment
FOR EACH ROW EXECUTE FUNCTION finance_reject_installment_mutation();

CREATE TRIGGER finance_installment_payment_immutable
BEFORE UPDATE OR DELETE ON finance_patientinstallmentpayment
FOR EACH ROW EXECUTE FUNCTION finance_reject_installment_mutation();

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

CREATE TRIGGER finance_installment_plan_validate
BEFORE INSERT ON finance_patientinstallmentplan
FOR EACH ROW EXECUTE FUNCTION finance_validate_installment_plan();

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

CREATE TRIGGER finance_installment_revision_validate
BEFORE INSERT ON finance_patientinstallmentplanrevision
FOR EACH ROW EXECUTE FUNCTION finance_validate_installment_revision();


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

CREATE CONSTRAINT TRIGGER finance_installment_schedule_validate
AFTER INSERT ON finance_patientinstallmentplanrevision
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION finance_validate_installment_schedule();

CREATE CONSTRAINT TRIGGER finance_installment_schedule_row_validate
AFTER INSERT ON finance_patientinstallment
DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION finance_validate_installment_schedule();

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

CREATE TRIGGER finance_installment_payment_validate
BEFORE INSERT ON finance_patientinstallmentpayment
FOR EACH ROW EXECUTE FUNCTION finance_validate_installment_payment();
"""

REVERSE_INSTALLMENT_SQL = """
DROP TRIGGER IF EXISTS finance_installment_payment_validate ON finance_patientinstallmentpayment;
DROP TRIGGER IF EXISTS finance_installment_schedule_row_validate ON finance_patientinstallment;
DROP TRIGGER IF EXISTS finance_installment_schedule_validate ON finance_patientinstallmentplanrevision;
DROP TRIGGER IF EXISTS finance_installment_revision_validate ON finance_patientinstallmentplanrevision;
DROP TRIGGER IF EXISTS finance_installment_plan_validate ON finance_patientinstallmentplan;
DROP TRIGGER IF EXISTS finance_installment_plan_immutable ON finance_patientinstallmentplan;
DROP TRIGGER IF EXISTS finance_installment_payment_immutable ON finance_patientinstallmentpayment;
DROP TRIGGER IF EXISTS finance_installment_row_immutable ON finance_patientinstallment;
DROP TRIGGER IF EXISTS finance_installment_revision_immutable ON finance_patientinstallmentplanrevision;
DROP FUNCTION IF EXISTS finance_validate_installment_schedule();
DROP FUNCTION IF EXISTS finance_validate_installment_payment();
DROP FUNCTION IF EXISTS finance_validate_installment_revision();
DROP FUNCTION IF EXISTS finance_validate_installment_plan();
DROP FUNCTION IF EXISTS finance_reject_installment_mutation();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PatientInstallmentPlan",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "account",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="installment_plans",
                        to="finance.patientaccount",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_installment_plans",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "obligation_entry",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="installment_plans",
                        to="finance.patientledgerentry",
                    ),
                ),
            ],
            options={
                "ordering": ("created_at", "pk"),
                "permissions": [
                    ("create_installment_plan", "Can create patient installment plans"),
                    ("revise_installment_plan", "Can revise patient installment plans"),
                    ("allocate_installment_payment", "Can allocate receipts to installments"),
                    ("view_installment_plan", "Can view patient installment plans"),
                ],
            },
        ),
        migrations.AddConstraint(
            model_name="patientinstallmentplan",
            constraint=models.UniqueConstraint(
                fields=("obligation_entry",), name="fin_installment_plan_obligation_uniq"
            ),
        ),
        migrations.CreateModel(
            name="PatientInstallmentPlanRevision",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("revision_number", models.PositiveIntegerField()),
                ("down_payment_rial", models.PositiveBigIntegerField(default=0)),
                ("installment_count", models.PositiveSmallIntegerField()),
                ("reason", models.CharField(blank=True, default="", max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_installment_plan_revisions",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "down_payment_allocation",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="installment_plan_down_payments",
                        to="finance.patientledgerallocation",
                    ),
                ),
                (
                    "plan",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="revisions",
                        to="finance.patientinstallmentplan",
                    ),
                ),
            ],
            options={"ordering": ("plan", "revision_number")},
        ),
        migrations.AddConstraint(
            model_name="patientinstallmentplanrevision",
            constraint=models.UniqueConstraint(
                fields=("plan", "revision_number"), name="fin_installment_revision_number_uniq"
            ),
        ),
        migrations.AddConstraint(
            model_name="patientinstallmentplanrevision",
            constraint=models.CheckConstraint(
                condition=Q(installment_count__gt=0), name="fin_installment_revision_count_positive"
            ),
        ),
        migrations.CreateModel(
            name="PatientInstallment",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("sequence", models.PositiveSmallIntegerField()),
                ("amount_rial", models.PositiveBigIntegerField()),
                ("due_date", models.DateField()),
                ("carried_paid_amount_rial", models.PositiveBigIntegerField(default=0)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "revision",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="installments",
                        to="finance.patientinstallmentplanrevision",
                    ),
                ),
            ],
            options={"ordering": ("sequence", "pk")},
        ),
        migrations.AddConstraint(
            model_name="patientinstallment",
            constraint=models.UniqueConstraint(
                fields=("revision", "sequence"), name="fin_installment_sequence_uniq"
            ),
        ),
        migrations.AddConstraint(
            model_name="patientinstallment",
            constraint=models.CheckConstraint(
                condition=Q(sequence__gt=0), name="fin_installment_sequence_positive"
            ),
        ),
        migrations.AddConstraint(
            model_name="patientinstallment",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="fin_installment_amount_positive"
            ),
        ),
        migrations.AddConstraint(
            model_name="patientinstallment",
            constraint=models.CheckConstraint(
                condition=Q(carried_paid_amount_rial__lte=models.F("amount_rial")),
                name="fin_installment_carried_paid_lte_amount",
            ),
        ),
        migrations.CreateModel(
            name="PatientInstallmentPayment",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=uuid.uuid4, editable=False, primary_key=True, serialize=False
                    ),
                ),
                ("amount_rial", models.PositiveBigIntegerField()),
                ("source_key", models.CharField(blank=True, default="", max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "allocated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_installment_payments",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "installment",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="payments",
                        to="finance.patientinstallment",
                    ),
                ),
                (
                    "ledger_allocation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="installment_payments",
                        to="finance.patientledgerallocation",
                    ),
                ),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.AddConstraint(
            model_name="patientinstallmentpayment",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0), name="fin_installment_payment_amount_positive"
            ),
        ),
        migrations.AddConstraint(
            model_name="patientinstallmentpayment",
            constraint=models.UniqueConstraint(
                fields=("source_key",),
                condition=~Q(source_key=""),
                name="fin_installment_payment_source_uniq",
            ),
        ),
        migrations.RunSQL(INSTALLMENT_SQL, REVERSE_INSTALLMENT_SQL),
    ]
