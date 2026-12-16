from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("identity", "0004_identityprofile_must_change_password")]
    operations = [
        migrations.AddField(
            model_name="identityprofile",
            name="theme",
            field=models.CharField(default="royal-navy", max_length=24),
        ),
    ]
