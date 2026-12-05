import uuid

from django.db import models


class LicenseState(models.Model):
    """The locally installed, vendor-signed license for one clinic installation."""

    class Status(models.TextChoices):
        UNLICENSED = "unlicensed", "Unlicensed"
        ACTIVE = "active", "Active"
        SUSPENDED = "suspended", "Suspended"
        REVOKED = "revoked", "Revoked"

    installation = models.OneToOneField(
        "clinic.Installation",
        on_delete=models.PROTECT,
        related_name="license_state",
    )
    license_id = models.UUIDField(null=True, blank=True, unique=True)
    device_fingerprint = models.CharField(max_length=64, blank=True)
    revision = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.UNLICENSED,
    )
    license_token = models.JSONField(null=True, blank=True)
    control_token = models.JSONField(null=True, blank=True)
    control_revision = models.PositiveIntegerField(default=0)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("installation_id", "pk")
        constraints = [
            models.CheckConstraint(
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
        ]

    def __str__(self) -> str:
        return f"License state for installation {self.installation_id}"


class SupportChallenge(models.Model):
    """One-time, short-lived authorization challenge for a device transfer."""

    challenge_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    installation = models.ForeignKey(
        "clinic.Installation",
        on_delete=models.PROTECT,
        related_name="license_support_challenges",
    )
    license_id = models.UUIDField()
    source_device_fingerprint = models.CharField(max_length=64)
    target_device_fingerprint = models.CharField(max_length=64)
    nonce = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    response_verified_at = models.DateTimeField(null=True, blank=True)
    authorization_consumed_at = models.DateTimeField(null=True, blank=True)
    response_token = models.JSONField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-pk")
        indexes = [
            models.Index(
                fields=["installation", "expires_at"],
                name="lic_support_expiry_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(
                    source_device_fingerprint=models.F("target_device_fingerprint")
                ),
                name="lic_support_source_target_diff",
            ),
        ]

    def __str__(self) -> str:
        return f"License support challenge {self.challenge_id}"
