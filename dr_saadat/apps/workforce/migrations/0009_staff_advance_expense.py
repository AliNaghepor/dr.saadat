import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("workforce", "0008_commission_jalali_period_keys"),
        ("finance", "0011_zero_receipt_role_grants"),
    ]

    operations = [
        migrations.AddField(
            model_name="staffadvance",
            name="expense",
            field=models.OneToOneField(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="staff_advance",
                to="finance.clinicexpense",
            ),
        ),
    ]
