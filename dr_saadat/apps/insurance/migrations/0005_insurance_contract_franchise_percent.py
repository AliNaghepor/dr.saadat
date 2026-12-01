"""Add the approved franchise percentage to insurance contracts."""

from decimal import Decimal

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [
        ("insurance", "0004_tariff_insurance_service_mappings"),
    ]

    operations = [
        migrations.AddField(
            model_name="insurancecontract",
            name="franchise_percent",
            field=models.DecimalField(
                decimal_places=2,
                default=Decimal("0.00"),
                max_digits=5,
            ),
        ),
        migrations.AddConstraint(
            model_name="insurancecontract",
            constraint=models.CheckConstraint(
                condition=Q(franchise_percent__gte=0) & Q(franchise_percent__lte=100),
                name="ins_contract_franchise_pct_valid",
            ),
        ),
    ]
