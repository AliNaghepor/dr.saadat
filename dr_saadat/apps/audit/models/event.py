import uuid

from django.conf import settings
from django.db import models
from django.utils import timezone


class AuditEvent(models.Model):
    """Append-only record of a security or business operation."""

    class Outcome(models.TextChoices):
        SUCCESS = "success", "Success"
        FAILURE = "failure", "Failure"

    event_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    # Most audit events do not need a unique tracking code; NULL allows multiple untracked events.
    tracking_code = models.CharField(max_length=24, unique=True, null=True, editable=False)  # noqa: DJ001
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="audit_events",
    )
    action = models.CharField(max_length=80)
    module = models.CharField(max_length=64)
    object_type = models.CharField(max_length=100, blank=True)
    object_id = models.CharField(max_length=128, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, editable=False)
    before_data = models.JSONField(null=True, blank=True)
    after_data = models.JSONField(null=True, blank=True)
    description = models.TextField(blank=True)
    outcome = models.CharField(max_length=16, choices=Outcome.choices, default=Outcome.SUCCESS)
    request_id = models.CharField(max_length=64, blank=True)

    class Meta:
        ordering = ("-occurred_at", "-pk")
        indexes = [
            models.Index(fields=["-occurred_at"], name="audit_event_time_idx"),
            models.Index(fields=["actor", "-occurred_at"], name="audit_event_actor_time_idx"),
            models.Index(
                fields=["module", "action", "-occurred_at"], name="audit_event_action_idx"
            ),
            models.Index(fields=["object_type", "object_id"], name="audit_event_object_idx"),
        ]

    def __str__(self) -> str:
        return f"{self.action} ({self.event_id})"


class AuditTrackingSequence(models.Model):
    prefix = models.CharField(max_length=3, primary_key=True)
    last_number = models.PositiveBigIntegerField(default=0)

    def __str__(self) -> str:
        return f"{self.prefix}: {self.last_number}"
