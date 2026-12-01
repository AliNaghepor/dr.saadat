"""Persist insurer tariff item references on treatment snapshots."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0008_insurer_tariff_versions_and_referral_expiry"),
        ("treatments", "0007_treatment_insurer_tariff_snapshot"),
    ]

    operations = [
        migrations.AddField(
            model_name="treatmentitem",
            name="insurance_alternative_tariff_item",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="treatment_items",
                to="insurance.insurancetariffitem",
            ),
        ),
    ]
