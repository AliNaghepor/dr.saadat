"""Add protected tariff and insurance mapping references to treatment items."""

import django.db.models.deletion

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0004_tariff_insurance_service_mappings"),
        ("treatments", "0004_add_treatment_query_indexes"),
    ]

    operations = [
        migrations.AddField(
            model_name="treatmentitem",
            name="tariff_reference",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="treatment_items",
                to="insurance.tariff",
            ),
        ),
        migrations.AddField(
            model_name="treatmentitem",
            name="tariff_snapshot",
            field=models.JSONField(blank=True, default=dict),
        ),
        migrations.AddField(
            model_name="treatmentitem",
            name="insurance_alternative_mapping",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="treatment_items",
                to="insurance.tariffinsuranceservicemapping",
            ),
        ),
    ]
