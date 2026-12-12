from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("insurance", "0011_claim_sequence_integrity")]
    operations = [
        migrations.AddField(
            model_name="insurancereferral",
            name="issued_on",
            field=models.DateField(null=True, blank=True),
        ),
    ]
