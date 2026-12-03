"""Enforce manager authorization and unique patient bank-transfer references."""

import django.apps.registry
import django.db.backends.base.schema

from django.db import migrations, models


ENFORCE_REVERSAL_AUTHORIZATION_SQL = """
CREATE OR REPLACE FUNCTION finance_validate_clinic_expense_reversal()
RETURNS trigger
LANGUAGE plpgsql
AS $$
DECLARE
    original_amount bigint;
    original_date date;
    already_reversed bigint;
BEGIN
    IF NOT (
        EXISTS (
            SELECT 1
              FROM auth_user AS actor
              JOIN identity_identityprofile AS profile
                ON profile.user_id = actor.id
              JOIN identity_identityprofile_roles AS profile_role
                ON profile_role.identityprofile_id = profile.id
              JOIN identity_role AS role
                ON role.id = profile_role.role_id
              JOIN identity_role_permissions AS role_permission
                ON role_permission.role_id = role.id
              JOIN identity_permissioncode AS permission
                ON permission.id = role_permission.permissioncode_id
             WHERE actor.id = NEW.created_by_id
               AND actor.is_active IS TRUE
               AND profile.is_locked IS FALSE
               AND role.code = 'manager'
               AND role.is_active IS TRUE
               AND permission.code = 'finance.expense.reverse'
               AND permission.is_active IS TRUE
        )
        OR EXISTS (
            SELECT 1
              FROM auth_user AS actor
             WHERE actor.id = NEW.created_by_id
               AND actor.is_active IS TRUE
               AND actor.is_superuser IS TRUE
               AND NOT EXISTS (
                   SELECT 1
                     FROM identity_identityprofile AS profile
                    WHERE profile.user_id = actor.id
                      AND profile.is_locked IS TRUE
               )
        )
    ) THEN
        RAISE EXCEPTION 'Expense reversal requires an authorized manager'
            USING ERRCODE = '42501';
    END IF;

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
"""

RESTORE_REVERSAL_VALIDATION_SQL = """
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
"""


def assert_no_duplicate_patient_transfer_references(
    apps: django.apps.registry.Apps,
    schema_editor: django.db.backends.base.schema.BaseDatabaseSchemaEditor
) -> None:
    """Fail with a clear message before adding uniqueness over existing tender data."""
    patient_payment_tender = apps.get_model("finance", "PatientPaymentTender")
    database_alias = schema_editor.connection.alias
    duplicates = (
        patient_payment_tender._default_manager.using(database_alias)
        .filter(bank_account__isnull=False, payment_reference__gt="")
        .values("bank_account_id", "payment_reference")
        .annotate(reference_count=models.Count("pk"))
        .filter(reference_count__gt=1)
    )
    duplicate_groups = duplicates.count()
    if duplicate_groups:
        raise RuntimeError(
            "Cannot enforce unique patient bank-transfer references: "
            f"{duplicate_groups} duplicate bank-account/reference groups already exist. "
            "Reconcile the existing tender records before retrying this migration."
        )


class Migration(migrations.Migration):
    dependencies = [
        ("finance", "0005_cashbox_expenses"),
    ]

    operations = [
        migrations.RunPython(
            assert_no_duplicate_patient_transfer_references,
            migrations.RunPython.noop,
        ),
        migrations.AddConstraint(
            model_name="patientpaymenttender",
            constraint=models.UniqueConstraint(
                fields=("bank_account", "payment_reference"),
                condition=~models.Q(payment_reference=""),
                name="fin_patient_tender_bank_ref_uniq",
            ),
        ),
        migrations.RunSQL(
            sql=ENFORCE_REVERSAL_AUTHORIZATION_SQL,
            reverse_sql=RESTORE_REVERSAL_VALIDATION_SQL,
        ),
    ]
