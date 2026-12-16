from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("clinic", "0003_license_state")]

    operations = [
        migrations.AddField(
            model_name="installation",
            name="setup_state",
            field=models.CharField(default="disabled", editable=False, max_length=16),
        ),
        migrations.AddConstraint(
            model_name="installation",
            constraint=models.CheckConstraint(
                condition=models.Q(setup_state__in=("disabled", "pending", "complete")),
                name="clinic_installation_setup_state_valid",
            ),
        ),
    ]
