"""Add indexes required by treatment query patterns."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("treatments", "0003_complete_treatment_allocations_and_tooth_statuses"),
    ]

    operations = [
        migrations.AddIndex(
            model_name="patienttoothstatus",
            index=models.Index(
                fields=["patient_id", "tooth"],
                name="trm_patient_tooth_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="treatmentitem",
            index=models.Index(
                fields=["session", "status"],
                name="trm_item_session_status_idx",
            ),
        ),
        migrations.AddIndex(
            model_name="treatmentsessionhistory",
            index=models.Index(
                fields=["session", "changed_at"],
                name="trm_sess_hist_time_idx",
            ),
        ),
    ]
