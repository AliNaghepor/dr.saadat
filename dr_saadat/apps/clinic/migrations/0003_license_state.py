from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("clinic", "0002_prevent_installation_delete")]

    operations = [
        migrations.AddField(
            model_name="installation",
            name="license_state",
            field=models.JSONField(blank=True, editable=False, null=True),
        ),
        migrations.AddField(
            model_name="installation",
            name="license_ever_activated",
            field=models.BooleanField(default=False, editable=False),
        ),
    ]
