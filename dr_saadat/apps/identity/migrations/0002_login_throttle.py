import django.utils.timezone

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("identity", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="LoginThrottle",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "bucket_type",
                    models.CharField(
                        choices=[("account_ip", "Account and IP"), ("ip", "IP address")],
                        max_length=16,
                    ),
                ),
                ("bucket_hash", models.CharField(max_length=64)),
                ("failed_attempts", models.PositiveSmallIntegerField(default=0)),
                ("window_started_at", models.DateTimeField(default=django.utils.timezone.now)),
                ("locked_until", models.DateTimeField(blank=True, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
        ),
        migrations.AddConstraint(
            model_name="loginthrottle",
            constraint=models.UniqueConstraint(
                fields=("bucket_type", "bucket_hash"),
                name="identity_login_throttle_bucket_uniq",
            ),
        ),
        migrations.AddIndex(
            model_name="loginthrottle",
            index=models.Index(fields=["locked_until"], name="identity_login_throttle_lock_idx"),
        ),
    ]
