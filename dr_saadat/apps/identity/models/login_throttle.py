from django.db import models
from django.utils import timezone


class LoginThrottle(models.Model):
    """Hashed rolling-window bucket for login abuse controls."""

    class BucketType(models.TextChoices):
        ACCOUNT_IP = "account_ip", "Account and IP"
        IP = "ip", "IP address"

    bucket_type = models.CharField(max_length=16, choices=BucketType.choices)
    bucket_hash = models.CharField(max_length=64)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    window_started_at = models.DateTimeField(default=timezone.now)
    locked_until = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"{self.bucket_type} ({self.failed_attempts} failures)"

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["bucket_type", "bucket_hash"],
                name="identity_login_throttle_bucket_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=["locked_until"], name="id_login_throttle_lock_idx"),
        ]
