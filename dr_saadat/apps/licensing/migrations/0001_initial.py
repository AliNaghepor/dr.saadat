import uuid

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("clinic", "0001_initial"),
    ]

    operations = [
        migrations.CreateModel(
            name="LicenseState",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("license_id", models.UUIDField(blank=True, null=True, unique=True)),
                ("device_fingerprint", models.CharField(blank=True, max_length=64)),
                ("revision", models.PositiveIntegerField(default=0)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("unlicensed", "Unlicensed"),
                            ("active", "Active"),
                            ("suspended", "Suspended"),
                            ("revoked", "Revoked"),
                        ],
                        default="unlicensed",
                        max_length=16,
                    ),
                ),
                ("license_token", models.JSONField(blank=True, null=True)),
                ("control_token", models.JSONField(blank=True, null=True)),
                ("control_revision", models.PositiveIntegerField(default=0)),
                ("last_seen_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "installation",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="license_state",
                        to="clinic.installation",
                    ),
                ),
            ],
            options={"ordering": ("installation_id", "pk")},
        ),
        migrations.AddConstraint(
            model_name="licensestate",
            constraint=models.CheckConstraint(
                condition=(
                    models.Q(status="unlicensed", license_id__isnull=True)
                    | models.Q(
                        status__in=("active", "suspended", "revoked"),
                        license_id__isnull=False,
                        device_fingerprint__regex=r"^[a-f0-9]{64}$",
                        revision__gte=1,
                    )
                ),
                name="licensing_state_consistent",
            ),
        ),
        migrations.CreateModel(
            name="SupportChallenge",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "challenge_id",
                    models.UUIDField(default=uuid.uuid4, editable=False, unique=True),
                ),
                ("license_id", models.UUIDField()),
                ("source_device_fingerprint", models.CharField(max_length=64)),
                ("target_device_fingerprint", models.CharField(max_length=64)),
                ("nonce", models.CharField(max_length=64)),
                ("expires_at", models.DateTimeField()),
                ("response_verified_at", models.DateTimeField(blank=True, null=True)),
                ("authorization_consumed_at", models.DateTimeField(blank=True, null=True)),
                ("response_token", models.JSONField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "installation",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="license_support_challenges",
                        to="clinic.installation",
                    ),
                ),
            ],
            options={"ordering": ("-created_at", "-pk")},
        ),
        migrations.AddIndex(
            model_name="supportchallenge",
            index=models.Index(
                fields=["installation", "expires_at"],
                name="lic_support_expiry_idx",
            ),
        ),
        migrations.AddConstraint(
            model_name="supportchallenge",
            constraint=models.CheckConstraint(
                condition=~models.Q(
                    source_device_fingerprint=models.F("target_device_fingerprint")
                ),
                name="lic_support_source_target_diff",
            ),
        ),
    ]
