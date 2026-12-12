from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("finance", "0011_zero_receipt_role_grants")]
    operations = [
        migrations.RunSQL(
            "CREATE SEQUENCE finance_patient_tender_tracking_seq START WITH 1",
            "DROP SEQUENCE finance_patient_tender_tracking_seq",
        ),
        migrations.AddField(
            model_name="patientpaymenttender",
            name="tracking_serial",
            field=models.PositiveBigIntegerField(editable=False, null=True),
        ),
        migrations.RunSQL(
            """
            -- The exclusive migration transaction owns this metadata-only backfill.
            ALTER TABLE finance_patientpaymenttender DISABLE TRIGGER finance_patient_tender_immutable;
            WITH ordered AS (
                SELECT id, row_number() OVER (ORDER BY created_at, id) AS serial
                FROM finance_patientpaymenttender
            )
            UPDATE finance_patientpaymenttender AS tender
            SET tracking_serial = ordered.serial
            FROM ordered WHERE tender.id = ordered.id;
            ALTER TABLE finance_patientpaymenttender ENABLE TRIGGER finance_patient_tender_immutable;
            SELECT setval(
                'finance_patient_tender_tracking_seq',
                COALESCE(max(tracking_serial), 1),
                count(*) > 0
            ) FROM finance_patientpaymenttender;
            """,
            migrations.RunSQL.noop,
        ),
        migrations.AlterField(
            model_name="patientpaymenttender",
            name="tracking_serial",
            field=models.PositiveBigIntegerField(
                unique=True,
                editable=False,
                db_default=models.Func(
                    models.Value("finance_patient_tender_tracking_seq"), function="nextval"
                ),
            ),
        ),
    ]
