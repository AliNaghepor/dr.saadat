from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("insurance", "0012_referral_issued_on")]

    operations = [
        migrations.AddField(
            model_name="insuranceclaimbatch",
            name="sent_on",
            field=models.DateField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="insuranceclaimbatch",
            name="documents_delivered_on",
            field=models.DateField(blank=True, null=True),
        ),
    ]
