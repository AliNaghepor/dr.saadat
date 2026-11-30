from django.core.validators import RegexValidator
from django.db import models


class PermissionCode(models.Model):
    """Stable application permission independent of Django app labels."""

    code = models.CharField(
        max_length=100,
        unique=True,
        validators=[
            RegexValidator(
                regex=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$",
                message="Permission code must use lowercase dotted notation.",
            )
        ],
    )
    description = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("code",)
        verbose_name = "permission code"
        verbose_name_plural = "permission codes"

    def __str__(self) -> str:
        return self.code
