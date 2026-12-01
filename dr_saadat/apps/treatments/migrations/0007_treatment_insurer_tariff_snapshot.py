"""Persist the effective insurer replacement tariff on treatment items."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0007_contract_service_tariff_versions"),
        ("treatments", "0006_treatment_insurance_referral"),
    ]

    operations = [
        migrations.AddField(
            model_name="treatmentitem",
            name="insurance_alternative_tariff_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="treatmentitem",
            name="insurance_alternative_tariff_version",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="treatment_items",
                to="insurance.insurancecontractservicetariffversion",
            ),
        ),
    ]
