"""Create the append-only patient ledger foundation."""

import uuid

import django.db.models.deletion
from django.apps.registry import Apps
from django.conf import settings
from django.db import migrations, models
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.models import F, Q


def add_permissions(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    manager = PermissionCode.objects.using(schema_editor.connection.alias)
    permissions = (
        ("finance.accounts.read", "Can read patient financial accounts"),
        ("finance.ledger.read", "Can read patient ledger entries"),
        ("finance.ledger.post", "Can post patient ledger entries"),
        ("finance.ledger.allocate", "Can allocate patient credits to obligations"),
    )
    for code, description in permissions:
        manager.get_or_create(
            code=code,
            defaults={"description": description, "is_active": True},
        )


def remove_permissions(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    PermissionCode = apps.get_model("identity", "PermissionCode")
    PermissionCode.objects.using(schema_editor.connection.alias).filter(
        code__in=[
            "finance.accounts.read",
            "finance.ledger.read",
            "finance.ledger.post",
            "finance.ledger.allocate",
        ]
    ).delete()


APPEND_ONLY_SQL = """
CREATE OR REPLACE FUNCTION finance_reject_ledger_mutation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Patient financial ledger records are append-only';
END;
$$;

CREATE TRIGGER finance_ledger_entry_immutable
BEFORE UPDATE OR DELETE ON finance_patientledgerentry
FOR EACH ROW EXECUTE FUNCTION finance_reject_ledger_mutation();

CREATE TRIGGER finance_ledger_allocation_immutable
BEFORE UPDATE OR DELETE ON finance_patientledgerallocation
FOR EACH ROW EXECUTE FUNCTION finance_reject_ledger_mutation();

CREATE OR REPLACE FUNCTION finance_validate_ledger_allocation()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    credit_account uuid;
    credit_type varchar(16);
    credit_amount bigint;
    obligation_account uuid;
    obligation_type varchar(16);
    obligation_amount bigint;
    allocated_credit bigint;
    allocated_obligation bigint;
BEGIN
    SELECT account_id
      INTO credit_account
      FROM finance_patientledgerentry
     WHERE id = NEW.credit_entry_id;

    SELECT account_id
      INTO obligation_account
      FROM finance_patientledgerentry
     WHERE id = NEW.obligation_entry_id;

    IF credit_account IS NULL OR obligation_account IS NULL THEN
        RAISE EXCEPTION 'Ledger allocation references an unavailable entry';
    END IF;
    IF credit_account <> obligation_account THEN
        RAISE EXCEPTION 'Ledger allocation entries must belong to the same patient account';
    END IF;

    -- Keep the lock order consistent with application services: account, then entries.
    PERFORM id
      FROM finance_patientaccount
     WHERE id = credit_account
     FOR UPDATE;

    SELECT entry_type, amount_rial
      INTO credit_type, credit_amount
      FROM finance_patientledgerentry
     WHERE id = NEW.credit_entry_id
     FOR UPDATE;

    SELECT entry_type, amount_rial
      INTO obligation_type, obligation_amount
      FROM finance_patientledgerentry
     WHERE id = NEW.obligation_entry_id
     FOR UPDATE;

    IF credit_type NOT IN ('receipt', 'credit') OR obligation_type <> 'obligation' THEN
        RAISE EXCEPTION 'Ledger allocation requires a receipt/credit and an obligation';
    END IF;

    SELECT COALESCE(SUM(amount_rial), 0)
      INTO allocated_credit
      FROM finance_patientledgerallocation
     WHERE credit_entry_id = NEW.credit_entry_id;

    SELECT COALESCE(SUM(amount_rial), 0)
      INTO allocated_obligation
      FROM finance_patientledgerallocation
     WHERE obligation_entry_id = NEW.obligation_entry_id;

    IF NEW.amount_rial <= 0
       OR NEW.amount_rial > credit_amount - allocated_credit
       OR NEW.amount_rial > obligation_amount - allocated_obligation THEN
        RAISE EXCEPTION 'Ledger allocation exceeds available credit or obligation';
    END IF;
    RETURN NEW;
END;
$$;

CREATE TRIGGER finance_ledger_allocation_validate
BEFORE INSERT ON finance_patientledgerallocation
FOR EACH ROW EXECUTE FUNCTION finance_validate_ledger_allocation();
"""

REVERSE_APPEND_ONLY_SQL = """
DROP TRIGGER IF EXISTS finance_ledger_allocation_validate ON finance_patientledgerallocation;
DROP TRIGGER IF EXISTS finance_ledger_allocation_immutable ON finance_patientledgerallocation;
DROP TRIGGER IF EXISTS finance_ledger_entry_immutable ON finance_patientledgerentry;
DROP FUNCTION IF EXISTS finance_validate_ledger_allocation();
DROP FUNCTION IF EXISTS finance_reject_ledger_mutation();
"""


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("identity", "0003_organization_permissions"),
        ("patients", "0004_remove_patient_archiving"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PatientAccount",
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
                ("balance_rial", models.BigIntegerField(default=0)),
                ("last_posted_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "patient",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="financial_account",
                        to="patients.patient",
                    ),
                ),
            ],
            options={"ordering": ("patient__file_number", "pk")},
        ),
        migrations.CreateModel(
            name="PatientLedgerEntry",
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
                    "entry_type",
                    models.CharField(
                        choices=[
                            ("obligation", "Patient obligation"),
                            ("receipt", "Payment receipt"),
                            ("discount", "Discount / write-off"),
                            ("credit", "Patient credit"),
                        ],
                        max_length=16,
                    ),
                ),
                ("amount_rial", models.PositiveBigIntegerField()),
                ("balance_delta_rial", models.BigIntegerField()),
                ("source_key", models.CharField(blank=True, default="", max_length=128)),
                ("description", models.CharField(blank=True, default="", max_length=250)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "account",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="entries",
                        to="finance.patientaccount",
                    ),
                ),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_ledger_entries",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.AddConstraint(
            model_name="patientledgerentry",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_ledger_amount_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientledgerentry",
            constraint=models.CheckConstraint(
                condition=(
                    Q(entry_type="obligation", balance_delta_rial=F("amount_rial"))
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
            constraint=models.UniqueConstraint(
                fields=("source_key",),
                condition=~Q(source_key=""),
                name="fin_ledger_source_key_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="patientledgerentry",
            index=models.Index(
                fields=["account", "created_at"],
                name="fin_ledger_account_time_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="patientledgerentry",
            index=models.Index(
                fields=["entry_type", "created_at"],
                name="fin_ledger_type_time_idx",
            ),
        ),
        migrations.CreateModel(
            name="PatientLedgerAllocation",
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
                ("amount_rial", models.PositiveBigIntegerField()),
                ("source_key", models.CharField(blank=True, default="", max_length=128)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "allocated_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="patient_ledger_allocations",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "credit_entry",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="allocations_as_credit",
                        to="finance.patientledgerentry",
                    ),
                ),
                (
                    "obligation_entry",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="allocations_as_obligation",
                        to="finance.patientledgerentry",
                    ),
                ),
            ],
            options={"ordering": ("created_at", "pk")},
        ),
        migrations.AddConstraint(
            model_name="patientledgerallocation",
            constraint=models.CheckConstraint(
                condition=Q(amount_rial__gt=0),
                name="fin_ledger_alloc_amount_positive",
            ),
        ),
        migrations.AddConstraint(
            model_name="patientledgerallocation",
            constraint=models.UniqueConstraint(
                fields=("source_key",),
                condition=~Q(source_key=""),
                name="fin_ledger_alloc_source_key_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="patientledgerallocation",
            index=models.Index(
                fields=["credit_entry", "created_at"],
                name="fin_ledger_alloc_credit_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="patientledgerallocation",
            index=models.Index(
                fields=["obligation_entry", "created_at"],
                name="fin_ledger_alloc_oblig_idx",
            ),
        ),
        migrations.RunPython(add_permissions, remove_permissions),
        migrations.RunSQL(APPEND_ONLY_SQL, REVERSE_APPEND_ONLY_SQL),
    ]
