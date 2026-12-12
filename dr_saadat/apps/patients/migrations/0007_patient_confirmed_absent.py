from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("patients", "0006_unpadded_file_numbers")]
    operations = [
        migrations.AddField(
            model_name="patient",
            name="confirmed_absent",
            field=models.JSONField(default=list, blank=True),
        ),
    ]
