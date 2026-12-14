from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("patients", "0007_patient_confirmed_absent")]

    operations = [
        migrations.AddField(
            model_name="patient",
            name="physical_pre_treatment_photo_received",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="patient",
            name="physical_post_treatment_photo_received",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="patient",
            name="physical_cbct_received",
            field=models.BooleanField(default=False),
        ),
    ]
