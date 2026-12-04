from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("identity", "0003_organization_permissions"),
    ]

    operations = [
        migrations.AddField(
            model_name="identityprofile",
            name="must_change_password",
            field=models.BooleanField(default=False),
        ),
    ]
