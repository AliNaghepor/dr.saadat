"""Database-backed request idempotency for sensitive API commands."""

from django.conf import settings
from django.db import models


class IdempotencyRecord(models.Model):
    """Stores a completed command response under an authenticated, scoped key."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="idempotency_records",
    )
    method = models.CharField(max_length=8)
    command = models.CharField(max_length=160)
    key = models.CharField(max_length=128)
    request_digest = models.CharField(max_length=64)
    response_status = models.PositiveSmallIntegerField(null=True, blank=True)
    response_body = models.JSONField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("user", "method", "command", "key"),
                name="core_idem_scope_uniq",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(
                        response_status__isnull=True,
                        response_body__isnull=True,
                        completed_at__isnull=True,
                    )
                    | models.Q(
                        response_status__isnull=False,
                        response_body__isnull=False,
                        completed_at__isnull=False,
                    )
                ),
                name="core_idem_complete_ck",
            ),
        ]
        indexes = [
            models.Index(fields=("created_at",), name="core_idempotency_created_idx")
        ]

    def __str__(self) -> str:
        return f"{self.command}:{self.user_id}:{self.key}"
