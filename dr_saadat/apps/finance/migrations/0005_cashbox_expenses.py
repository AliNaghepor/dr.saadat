"""Add clinic payment channels, patient tender details and cash/expense ledgers."""

import uuid
from typing import Any

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models import Q
from django.db.models.functions import Lower

CASHBOX_GUARD_SQL = """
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

CREATE TRIGGER finance_patient_tender_validate
BEFORE INSERT ON finance_patientpaymenttender
FOR EACH ROW EXECUTE FUNCTION finance_validate_patient_payment_tender();

CREATE OR REPLACE FUNCTION finance_validate_clinic_expense()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    selected_channel_type varchar(20);
    channel_active boolean;
BEGIN
    IF char_length(btrim(NEW.category_label)) NOT BETWEEN 2 AND 100
       OR char_length(btrim(NEW.description)) NOT BETWEEN 2 AND 500
       OR char_length(btrim(NEW.source_key)) NOT BETWEEN 1 AND 128 THEN
        RAISE EXCEPTION 'Clinic expense text fields are invalid';
    END IF;
    IF NEW.payee_label <> ''
       AND char_length(btrim(NEW.payee_label)) NOT BETWEEN 1 AND 160 THEN
        RAISE EXCEPTION 'Clinic expense payee is invalid';
    END IF;
    IF NEW.payment_reference <> ''
       AND char_length(btrim(NEW.payment_reference)) NOT BETWEEN 1 AND 120 THEN
        RAISE EXCEPTION 'Clinic expense payment reference is invalid';
    END IF;
    IF NEW.payment_method = 'transfer'
       AND char_length(btrim(NEW.payment_reference)) NOT BETWEEN 1 AND 120 THEN
        RAISE EXCEPTION 'Bank transfer expense requires a payment reference';
    END IF;
    IF NEW.payment_method IN ('card', 'transfer') THEN
        SELECT channel.channel_type, channel.is_active
          INTO selected_channel_type, channel_active
          FROM finance_paymentchannel AS channel
         WHERE channel.id = NEW.payment_channel_id
         FOR SHARE;
        IF NOT FOUND OR channel_active IS NOT TRUE THEN
            RAISE EXCEPTION 'Clinic expense requires an active payment channel';
        END IF;
        IF NEW.payment_method = 'card' AND selected_channel_type <> 'card_terminal' THEN
            RAISE EXCEPTION 'Card expense requires a card terminal';
        END IF;
        IF NEW.payment_method = 'transfer' AND selected_channel_type <> 'bank_account' THEN
            RAISE EXCEPTION 'Bank transfer expense requires a bank account';
        END IF;
    ELSIF NEW.payment_channel_id IS NOT NULL THEN
        RAISE EXCEPTION 'Cash and other expenses cannot reference a payment channel';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER finance_clinic_expense_validate
BEFORE INSERT ON finance_clinicexpense
FOR EACH ROW EXECUTE FUNCTION finance_validate_clinic_expense();

CREATE OR REPLACE FUNCTION finance_validate_clinic_expense_reversal()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    original_amount bigint;
    original_date date;
    already_reversed bigint;
BEGIN
    SELECT amount_rial, expense_date
      INTO original_amount, original_date
      FROM finance_clinicexpense
     WHERE id = NEW.expense_id
     FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Clinic expense to reverse does not exist';
    END IF;
    IF char_length(btrim(NEW.reason)) NOT BETWEEN 3 AND 500
       OR char_length(btrim(NEW.source_key)) NOT BETWEEN 1 AND 128 THEN
        RAISE EXCEPTION 'Clinic expense reversal text fields are invalid';
    END IF;
    IF NEW.reversal_date < original_date THEN
        RAISE EXCEPTION 'Expense reversal date cannot precede the original expense';
    END IF;
    SELECT COALESCE(SUM(amount_rial), 0)
      INTO already_reversed
      FROM finance_clinicexpensereversal
     WHERE expense_id = NEW.expense_id;
    IF already_reversed + NEW.amount_rial > original_amount THEN
        RAISE EXCEPTION 'Expense reversals cannot exceed the original amount';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER finance_clinic_expense_reversal_validate
BEFORE INSERT ON finance_clinicexpensereversal
FOR EACH ROW EXECUTE FUNCTION finance_validate_clinic_expense_reversal();

CREATE OR REPLACE FUNCTION finance_validate_cashbox_movement()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    source_amount bigint;
    source_method varchar(12);
BEGIN
    IF NEW.movement_type = 'patient_receipt' THEN
        SELECT cash_amount_rial
          INTO source_amount
          FROM finance_patientpaymenttender
         WHERE id = NEW.patient_payment_id
         FOR SHARE;
        IF NOT FOUND OR source_amount <> NEW.amount_rial OR source_amount <= 0 THEN
            RAISE EXCEPTION 'Cashbox patient receipt must match its cash tender';
        END IF;
    ELSIF NEW.movement_type = 'clinic_expense' THEN
        SELECT amount_rial, payment_method
          INTO source_amount, source_method
          FROM finance_clinicexpense
         WHERE id = NEW.expense_id
         FOR SHARE;
        IF NOT FOUND OR source_method <> 'cash' OR source_amount <> NEW.amount_rial THEN
            RAISE EXCEPTION 'Cashbox expense must match a cash-paid clinic expense';
        END IF;
    ELSIF NEW.movement_type = 'expense_reversal' THEN
        SELECT reversal.amount_rial, expense.payment_method
          INTO source_amount, source_method
          FROM finance_clinicexpensereversal reversal
          JOIN finance_clinicexpense expense ON expense.id = reversal.expense_id
         WHERE reversal.id = NEW.expense_reversal_id
         FOR SHARE OF reversal, expense;
        IF NOT FOUND OR source_method <> 'cash' OR source_amount <> NEW.amount_rial THEN
            RAISE EXCEPTION 'Cashbox reversal must match a reversal of a cash expense';
        END IF;
    ELSIF NEW.movement_type IN ('opening_balance', 'adjustment') THEN
        IF NEW.reason IS NULL OR char_length(btrim(NEW.reason)) < 3 THEN
            RAISE EXCEPTION 'Manual cashbox movements require a reason';
        END IF;
    ELSE
        RAISE EXCEPTION 'Unsupported cashbox movement type';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER finance_cashbox_movement_validate
BEFORE INSERT ON finance_cashboxmovement
FOR EACH ROW EXECUTE FUNCTION finance_validate_cashbox_movement();

CREATE OR REPLACE FUNCTION finance_reject_cashbox_record_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Cashbox and expense records are append-only'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER finance_patient_tender_immutable
BEFORE UPDATE OR DELETE ON finance_patientpaymenttender
FOR EACH ROW EXECUTE FUNCTION finance_reject_cashbox_record_mutation();

CREATE TRIGGER finance_clinic_expense_immutable
BEFORE UPDATE OR DELETE ON finance_clinicexpense
FOR EACH ROW EXECUTE FUNCTION finance_reject_cashbox_record_mutation();

CREATE TRIGGER finance_clinic_expense_reversal_immutable
BEFORE UPDATE OR DELETE ON finance_clinicexpensereversal
FOR EACH ROW EXECUTE FUNCTION finance_reject_cashbox_record_mutation();

CREATE TRIGGER finance_cashbox_movement_immutable
BEFORE UPDATE OR DELETE ON finance_cashboxmovement
FOR EACH ROW EXECUTE FUNCTION finance_reject_cashbox_record_mutation();

CREATE OR REPLACE FUNCTION finance_guard_payment_channel_update()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    IF (
        NEW.name IS DISTINCT FROM OLD.name
        OR NEW.channel_type IS DISTINCT FROM OLD.channel_type
        OR NEW.terminal_identifier IS DISTINCT FROM OLD.terminal_identifier
        OR NEW.bank_name IS DISTINCT FROM OLD.bank_name
    ) AND (
        EXISTS (
            SELECT 1 FROM finance_patientpaymenttender
             WHERE payment_channel_id = OLD.id
        )
        OR EXISTS (
            SELECT 1 FROM finance_patientpaymenttender
             WHERE bank_account_id = OLD.id
        )
        OR EXISTS (
            SELECT 1 FROM finance_clinicexpense
             WHERE payment_channel_id = OLD.id
        )
    ) THEN
        RAISE EXCEPTION 'A referenced payment channel identity is immutable; deactivate it instead';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER finance_payment_channel_identity_guard
BEFORE UPDATE ON finance_paymentchannel
FOR EACH ROW EXECUTE FUNCTION finance_guard_payment_channel_update();

CREATE OR REPLACE FUNCTION finance_prevent_payment_channel_delete()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Payment channels must be deactivated, not deleted'
        USING ERRCODE = '55000';
END;
$$;

CREATE TRIGGER finance_payment_channel_no_delete
BEFORE DELETE ON finance_paymentchannel
FOR EACH ROW EXECUTE FUNCTION finance_prevent_payment_channel_delete();
"""

REVERSE_CASHBOX_GUARD_SQL = """
DROP TRIGGER IF EXISTS finance_payment_channel_no_delete ON finance_paymentchannel;
DROP FUNCTION IF EXISTS finance_prevent_payment_channel_delete();
DROP TRIGGER IF EXISTS finance_payment_channel_identity_guard ON finance_paymentchannel;
DROP FUNCTION IF EXISTS finance_guard_payment_channel_update();
DROP TRIGGER IF EXISTS finance_cashbox_movement_immutable ON finance_cashboxmovement;
DROP TRIGGER IF EXISTS finance_clinic_expense_reversal_immutable ON finance_clinicexpensereversal;
DROP TRIGGER IF EXISTS finance_clinic_expense_immutable ON finance_clinicexpense;
DROP TRIGGER IF EXISTS finance_patient_tender_immutable ON finance_patientpaymenttender;
DROP FUNCTION IF EXISTS finance_reject_cashbox_record_mutation();
DROP TRIGGER IF EXISTS finance_cashbox_movement_validate ON finance_cashboxmovement;
DROP FUNCTION IF EXISTS finance_validate_cashbox_movement();
DROP TRIGGER IF EXISTS finance_clinic_expense_reversal_validate ON finance_clinicexpensereversal;
DROP FUNCTION IF EXISTS finance_validate_clinic_expense_reversal();
DROP TRIGGER IF EXISTS finance_clinic_expense_validate ON finance_clinicexpense;
DROP FUNCTION IF EXISTS finance_validate_clinic_expense();
DROP TRIGGER IF EXISTS finance_patient_tender_validate ON finance_patientpaymenttender;
DROP FUNCTION IF EXISTS finance_validate_patient_payment_tender();
"""


def add_permissions(apps: Any, schema_editor: Any) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    permission_manager = PermissionCode.objects.using(schema_editor.connection.alias)
    permissions = (
        ("finance.payment_channel.manage", "Can manage clinic payment channels"),
        ("finance.payment_channel.view", "Can view clinic payment channels"),
        (
            "finance.patient_payment.record",
            "Can record patient cash, card and bank-transfer payments",
        ),
        ("finance.patient_payment.view", "Can view patient payment methods and destinations"),
        ("finance.cashbox.view", "Can view the clinic cashbox balance"),
        ("finance.cashbox.adjust", "Can record reasoned cashbox opening balances and adjustments"),
        ("finance.expense.create", "Can record clinic operating expenses"),
        ("finance.expense.view", "Can view the clinic expense register"),
        ("finance.expense.reverse", "Can reverse clinic expenses; manager authorization required"),
    )
    for code, description in permissions:
        permission_manager.get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )

    Role = apps.get_model("identity", "Role")
    manager_role, _ = Role.objects.using(schema_editor.connection.alias).get_or_create(
        code="manager",
        defaults={"name": "Manager"},
    )
    reversal_permission = permission_manager.get(code="finance.expense.reverse")
    manager_role.permissions.add(reversal_permission)


def remove_permissions(apps: Any, schema_editor: Any) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    PermissionCode.objects.using(schema_editor.connection.alias).filter(
        code__in=(
            "finance.payment_channel.manage",
            "finance.payment_channel.view",
            "finance.patient_payment.record",
            "finance.patient_payment.view",
            "finance.cashbox.view",
            "finance.cashbox.adjust",
            "finance.expense.create",
            "finance.expense.view",
            "finance.expense.reverse",
        )
    ).delete()


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0004_patient_credit_refunds"),
        ("identity", "0003_organization_permissions"),
    ]

    operations = [
        migrations.CreateModel(
            name="PaymentChannel",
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
                ("name", models.CharField(max_length=120)),
                (
                    "channel_type",
                    models.CharField(
                        choices=[
                            ("card_terminal", "Card terminal"),
                            ("bank_account", "Bank account"),
                        ],
                        max_length=20,
                    ),
                ),
                ("terminal_identifier", models.CharField(blank=True, default="", max_length=64)),
                ("bank_name", models.CharField(blank=True, default="", max_length=120)),
                ("is_active", models.BooleanField(default=True)),
                ("notes", models.CharField(blank=True, default="", max_length=250)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_finance_payment_channels",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "updated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="updated_finance_payment_channels",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("name", "pk")},
        ),
        migrations.CreateModel(
            name="ClinicExpense",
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
                ("expense_date", models.DateField()),
                ("category_label", models.CharField(max_length=100)),
                ("payee_label", models.CharField(blank=True, default="", max_length=160)),
                ("description", models.CharField(max_length=500)),
                ("amount_rial", models.PositiveBigIntegerField()),
                (
                    "payment_method",
                    models.CharField(
                        choices=[
                            ("cash", "Cash"),
                            ("card", "Card"),
                            ("transfer", "Bank transfer"),
                            ("other", "Other"),
                        ],
                        max_length=12,
                    ),
                ),
                ("payment_reference", models.CharField(blank=True, default="", max_length=120)),
                ("source_key", models.CharField(max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_clinic_expenses",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "payment_channel",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="clinic_expenses",
                        to="finance.paymentchannel",
                    ),
                ),
            ],
            options={"ordering": ("-expense_date", "-created_at", "-pk")},
        ),
        migrations.CreateModel(
            name="PatientPaymentTender",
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
                ("transfer_amount_rial", models.PositiveBigIntegerField(default=0)),
                ("tracking_number", models.CharField(blank=True, default="", max_length=120)),
                ("payment_reference", models.CharField(blank=True, default="", max_length=120)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="recorded_patient_payment_tenders",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "ledger_entry",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="payment_tender",
                        to="finance.patientledgerentry",
                    ),
                ),
                (
                    "payment_channel",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_tenders",
                        to="finance.paymentchannel",
                    ),
                ),
                (
                    "bank_account",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_bank_transfers",
                        to="finance.paymentchannel",
                    ),
                ),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.CreateModel(
            name="ClinicExpenseReversal",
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
                ("reversal_date", models.DateField()),
                ("amount_rial", models.PositiveBigIntegerField()),
                ("reason", models.CharField(max_length=500)),
                ("source_key", models.CharField(max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_clinic_expense_reversals",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "expense",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="reversals",
                        to="finance.clinicexpense",
                    ),
                ),
            ],
            options={"ordering": ("reversal_date", "created_at", "pk")},
        ),
        migrations.CreateModel(
            name="CashboxMovement",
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
                (
                    "direction",
                    models.CharField(
                        choices=[("in", "Cash in"), ("out", "Cash out")],
                        max_length=3,
                    ),
                ),
                (
                    "movement_type",
                    models.CharField(
                        choices=[
                            ("patient_receipt", "Patient cash receipt"),
                            ("clinic_expense", "Clinic cash expense"),
                            ("expense_reversal", "Cash expense reversal"),
                            ("opening_balance", "Opening cash balance"),
                            ("adjustment", "Manual cash adjustment"),
                        ],
                        max_length=20,
                    ),
                ),
                ("amount_rial", models.PositiveBigIntegerField()),
                ("source_key", models.CharField(max_length=160, unique=True)),
                ("reason", models.CharField(blank=True, default="", max_length=500)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="created_cashbox_movements",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "expense",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="cashbox_movement",
                        to="finance.clinicexpense",
                    ),
                ),
                (
                    "expense_reversal",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="cashbox_movement",
                        to="finance.clinicexpensereversal",
                    ),
                ),
                (
                    "patient_payment",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="cashbox_movement",
                        to="finance.patientpaymenttender",
                    ),
                ),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.AddConstraint(
            model_name="paymentchannel",
            constraint=models.UniqueConstraint(
                Lower("name"),
                name="fin_payment_channel_name_ci_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="paymentchannel",
            constraint=models.UniqueConstraint(
                condition=~Q(terminal_identifier=""),
                fields=("terminal_identifier",),
                name="fin_payment_channel_terminal_id_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="paymentchannel",
            constraint=models.CheckConstraint(
                condition=Q(name__gt=""),
                name="fin_payment_channel_name_required",
            ),
        ),
        migrations.AddConstraint(
            model_name="paymentchannel",
            constraint=models.CheckConstraint(
                condition=Q(channel_type="card_terminal", bank_name="")
                | Q(bank_name__gt="", channel_type="bank_account"),
                name="fin_payment_channel_bank_name_required",
            ),
        ),
        migrations.AddConstraint(
            model_name="paymentchannel",
            constraint=models.CheckConstraint(
                condition=Q(channel_type="card_terminal") | Q(terminal_identifier=""),
                name="fin_payment_channel_terminal_type",
            ),
        ),
        migrations.AddIndex(
            model_name="paymentchannel",
            index=models.Index(
                fields=["channel_type", "is_active"],
                name="fin_payment_channel_active_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientpaymenttender",
            constraint=models.CheckConstraint(
                condition=(
                    Q(cash_amount_rial__gt=0)
                    | Q(card_amount_rial__gt=0)
                    | Q(transfer_amount_rial__gt=0)
                ),
                name="fin_patient_tender_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientpaymenttender",
            constraint=models.CheckConstraint(
                condition=Q(
                    card_amount_rial=0,
                    payment_channel__isnull=True,
                    tracking_number="",
                )
                | Q(
                    card_amount_rial__gt=0,
                    payment_channel__isnull=False,
                    tracking_number__gt="",
                ),
                name="fin_patient_tender_card_metadata",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientpaymenttender",
            constraint=models.CheckConstraint(
                condition=Q(
                    transfer_amount_rial=0,
                    bank_account__isnull=True,
                    payment_reference="",
                )
                | Q(
                    transfer_amount_rial__gt=0,
                    bank_account__isnull=False,
                    payment_reference__gt="",
                ),
                name="fin_patient_tender_transfer_metadata",
            ),
        ),
        migrations.AddIndex(
            model_name="patientpaymenttender",
            index=models.Index(
                fields=["payment_channel", "created_at"],
                name="fin_tender_channel_time_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="patientpaymenttender",
            index=models.Index(
                fields=["bank_account", "created_at"],
                name="fin_tender_bank_time_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpense",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_expense_amount_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpense",
            constraint=models.CheckConstraint(
                condition=Q(category_label__gt=""),
                name="fin_expense_category_required",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpense",
            constraint=models.CheckConstraint(
                condition=Q(description__gt=""),
                name="fin_expense_description_required",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpense",
            constraint=models.CheckConstraint(
                condition=Q(source_key__gt=""),
                name="fin_expense_source_key_required",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpense",
            constraint=models.CheckConstraint(
                condition=(
                    Q(payment_method="card", payment_channel__isnull=False)
                    | Q(payment_method="transfer", payment_channel__isnull=False)
                    | Q(
                        payment_method__in=("cash", "other"),
                        payment_channel__isnull=True,
                    )
                ),
                name="fin_expense_channel_matches_method",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpense",
            constraint=models.UniqueConstraint(
                fields=("source_key",),
                name="fin_expense_source_key_uniq",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpense",
            constraint=models.UniqueConstraint(
                condition=~Q(payment_reference=""),
                fields=("payment_reference",),
                name="fin_expense_payment_ref_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="clinicexpense",
            index=models.Index(
                fields=["expense_date", "id"],
                name="fin_expense_date_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="clinicexpense",
            index=models.Index(
                fields=["category_label", "expense_date"],
                name="fin_expense_category_date_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="clinicexpense",
            index=models.Index(
                fields=["payment_method", "expense_date"],
                name="fin_expense_method_date_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpensereversal",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_expense_reversal_amount_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpensereversal",
            constraint=models.CheckConstraint(
                condition=Q(reason__gt=""),
                name="fin_expense_reversal_reason_required",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpensereversal",
            constraint=models.CheckConstraint(
                condition=Q(source_key__gt=""),
                name="fin_expense_reversal_source_required",
            ),
        ),
        migrations.AddConstraint(
            model_name="clinicexpensereversal",
            constraint=models.UniqueConstraint(
                fields=("source_key",),
                name="fin_expense_reversal_source_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="clinicexpensereversal",
            index=models.Index(
                fields=["expense", "reversal_date"],
                name="fin_exp_rev_expense_date_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="cashboxmovement",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_cashbox_amount_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="cashboxmovement",
            constraint=models.CheckConstraint(
                condition=Q(direction__in=("in", "out")),
                name="fin_cashbox_direction_valid",
            ),
        ),
        migrations.AddConstraint(
            model_name="cashboxmovement",
            constraint=models.CheckConstraint(
                condition=~Q(movement_type="opening_balance") | Q(direction="in"),
                name="fin_cashbox_opening_inflow",
            ),
        ),
        migrations.AddConstraint(
            model_name="cashboxmovement",
            constraint=models.CheckConstraint(
                condition=(
                    Q(
                        movement_type="patient_receipt",
                        direction="in",
                        patient_payment__isnull=False,
                        expense__isnull=True,
                        expense_reversal__isnull=True,
                    )
                    | Q(
                        movement_type="clinic_expense",
                        direction="out",
                        patient_payment__isnull=True,
                        expense__isnull=False,
                        expense_reversal__isnull=True,
                    )
                    | Q(
                        movement_type="expense_reversal",
                        direction="in",
                        patient_payment__isnull=True,
                        expense__isnull=True,
                        expense_reversal__isnull=False,
                    )
                    | Q(
                        movement_type__in=("opening_balance", "adjustment"),
                        patient_payment__isnull=True,
                        expense__isnull=True,
                        expense_reversal__isnull=True,
                        reason__gt="",
                    )
                ),
                name="fin_cashbox_source_matches_type",
            ),
        ),
        migrations.AddConstraint(
            model_name="cashboxmovement",
            constraint=models.CheckConstraint(
                condition=Q(source_key__gt=""),
                name="fin_cashbox_source_key_required",
            ),
        ),
        migrations.AddIndex(
            model_name="cashboxmovement",
            index=models.Index(
                fields=["direction", "created_at"],
                name="fin_cashbox_direction_time_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="cashboxmovement",
            index=models.Index(
                fields=["movement_type", "created_at"],
                name="fin_cashbox_type_time_idx",
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
        migrations.RunSQL(CASHBOX_GUARD_SQL, REVERSE_CASHBOX_GUARD_SQL),
    ]
