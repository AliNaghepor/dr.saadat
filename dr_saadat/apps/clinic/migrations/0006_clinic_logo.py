from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("clinic", "0005_manager_recovery_receipt")]
    operations = [
        migrations.AddField(
            model_name="clinicprofile",
            name="logo",
            field=models.BinaryField(default=bytes, blank=True),
        ),
    ]
