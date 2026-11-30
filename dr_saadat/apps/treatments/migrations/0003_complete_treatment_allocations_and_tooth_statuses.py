"""Complete treatment share allocation and clinical tooth statuses."""

from typing import Any

from django.db import migrations, models
from django.db.models import F


def backfill_patient_share(apps: Any, schema_editor: Any) -> None:
    TreatmentItem = apps.get_model("treatments", "TreatmentItem")
    TreatmentItem.objects.using(schema_editor.connection.alias).update(
        patient_share=(
            F("treatment_price_snapshot") - F("discount_amount") - F("insurance_share")
        )
    )


class Migration(migrations.Migration):
    dependencies = [
        ("treatments", "0002_treatmentitem_insurance_letter_snapshot"),
    ]

    operations = [
        migrations.RunPython(backfill_patient_share, migrations.RunPython.noop),
        migrations.RemoveConstraint(
            model_name="treatmentitem",
            name="trm_item_shares_within_net_price",
        ),
        migrations.AddConstraint(
            model_name="treatmentitem",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(insurance_share__gte=0)
                    & models.Q(patient_share__gte=0)
                    & models.Q(
                        insurance_share=(
                            F("treatment_price_snapshot")
                            - F("discount_amount")
                            - F("patient_share")
                        )
                    )
                ),
                name="trm_item_shares_within_net_price",
            ),
        ),
        migrations.AlterField(
            model_name="treatmentitem",
            name="patient_share",
            field=models.DecimalField(decimal_places=2, max_digits=14),
        ),
        migrations.AlterField(
            model_name="patienttoothstatus",
            name="status",
            field=models.CharField(
                choices=[
                    ("healthy", "Healthy"),
                    ("caries", "Caries"),
                    ("restored", "Restored"),
                    ("crowned", "Crowned"),
                    ("root_canal_treated", "Root canal treated"),
                    ("missing", "Missing"),
                    ("extracted", "Extracted"),
                    ("implant", "Implant"),
                    ("fractured", "Fractured"),
                    ("under_observation", "Under observation"),
                    ("untreated", "Untreated"),
                    ("needs_evaluation", "Needs evaluation"),
                ],
                max_length=24,
            ),
        ),
    ]
