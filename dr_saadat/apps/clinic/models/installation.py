import uuid

from django.db import models


class Installation(models.Model):
    """The single security and data boundary represented by this database."""

    installation_id = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    singleton_key = models.PositiveSmallIntegerField(default=1, editable=False, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("pk",)
        constraints = [
            models.CheckConstraint(
                condition=models.Q(singleton_key=1),
                name="clinic_installation_singleton_key",
            ),
        ]

    def __str__(self) -> str:
        return f"Installation {self.installation_id}"
