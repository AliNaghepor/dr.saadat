"""Add optional clinic-level commitment metadata to insurers."""

from django.db import migrations, models
from django.db.models import Q


class Migration(migrations.Migration):
    dependencies = [("insurance", "0014_tariff_version_status_permission")]

    operations = [
        migrations.AddField(
            model_name="insurer",
            name="clinic_commitment_cap_rial",
            field=models.PositiveBigIntegerField(blank=True, null=True),
        ),
        migrations.AddConstraint(
            model_name="insurer",
            constraint=models.CheckConstraint(
                condition=Q(clinic_commitment_cap_rial__isnull=True)
                | Q(
                    clinic_commitment_cap_rial__gte=1,
                    clinic_commitment_cap_rial__lte=999_999_999_999_999,
                ),
                name="insurer_clinic_cap_range",
            ),
        ),
    ]
