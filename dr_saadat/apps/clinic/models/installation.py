import uuid

from django.db import models


class Installation(models.Model):
    """The single security and data boundary represented by this database."""

    installation_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    singleton_key = models.PositiveSmallIntegerField(default=1, editable=False, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    # Internal licensing state, not exposed by clinic API serializers.
    license_state = models.JSONField(null=True, blank=True, editable=False)
    license_ever_activated = models.BooleanField(default=False, editable=False)
    setup_state = models.CharField(max_length=16, default="disabled", editable=False)

    class Meta:
        ordering = ("pk",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(setup_state__in=("disabled", "pending", "complete")),
                name="clinic_installation_setup_state_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(singleton_key=1),
                name="clinic_installation_singleton_key",
            ),
        ]

    def __str__(self) -> str:
        return f"Installation {self.installation_id}"
