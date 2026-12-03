"""Persist Mode D insurance-only treatment allocation."""

from decimal import Decimal

from django.db import migrations, models
from django.db.models import F, Q


class Migration(migrations.Migration):
    dependencies = [
        ("treatments", "0008_treatment_insurer_tariff_item"),
    ]

    operations = [
        migrations.AddField(
            model_name="treatmentitem",
            name="insurance_only",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="treatmentitem",
            name="insurance_only_waiver_amount",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("0"),
                max_digits=14,
            ),
        ),
        migrations.RemoveConstraint(
            model_name="treatmentitem",
            name="trm_item_shares_within_net_price",
        ),
        migrations.AddConstraint(
            model_name="treatmentitem",
            constraint=models.CheckConstraint(
                condition=(
                    Q(insurance_share__gte=0)
                    & Q(patient_share__gte=0)
                    & Q(insurance_only_waiver_amount__gte=0)
                    & Q(
                        insurance_share=F("treatment_price_snapshot")
                        - F("discount_amount")
                        - F("patient_share")
                        - F("insurance_only_waiver_amount")
                    )
                ),
                name="trm_item_shares_within_net_price",
            ),
        ),
        migrations.AddConstraint(
            model_name="treatmentitem",
            constraint=models.CheckConstraint(
                condition=Q(
                    insurance_only=True,
                    patient_share=0,
                    insurance_referral__isnull=False,
                )
                | Q(insurance_only=False, insurance_only_waiver_amount=0),
                name="trm_item_ins_only_allocation",
            ),
        ),
    ]
