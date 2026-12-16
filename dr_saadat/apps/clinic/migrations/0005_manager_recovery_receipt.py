import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("clinic", "0004_initial_setup_state")]

    operations = [
        migrations.CreateModel(
            name="ManagerRecoveryReceipt",
            fields=[
                ("nonce", models.UUIDField(editable=False, primary_key=True, serialize=False)),
                ("target_user_id", models.PositiveBigIntegerField()),
                ("artifact_digest", models.CharField(max_length=64)),
                ("support_case", models.CharField(max_length=128)),
                ("consumed_at", models.DateTimeField(auto_now_add=True)),
                (
                    "installation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to="clinic.installation",
                    ),
                ),
            ],
        ),
    ]
