"""Add a protected FK from treatment items to insurance referrals."""

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0006_insurance_referrals"),
        ("treatments", "0005_treatment_tariff_insurance_references"),
    ]

    operations = [
        migrations.AddField(
            model_name="treatmentitem",
            name="insurance_referral",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="treatment_items",
                to="insurance.insurancereferral",
            ),
        ),
    ]
