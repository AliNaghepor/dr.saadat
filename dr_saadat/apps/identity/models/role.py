from collections.abc import Iterable
from typing import Any

from django.core.validators import RegexValidator
from django.db import models
from django.db.models.base import ModelBase
from django.db.models.functions import Lower


class Role(models.Model):
    """A named, reusable collection of stable Django permission codes."""

    code = models.CharField(
        max_length=64,
        unique=True,
        validators=[
            RegexValidator(
                regex=r"^[a-z][a-z0-9_]*$",
                message="Role code must be lowercase ASCII letters, digits or underscores.",
            )
        ],
    )
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)
    permissions = models.ManyToManyField(
        "identity.PermissionCode",
        blank=True,
        related_name="roles",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("code", "pk")
        constraints = [
            models.UniqueConstraint(Lower("code"), name="identity_role_code_ci_uniq"),
        ]

    def __str__(self) -> str:
        return self.name

    def save(
        self,
        *args: Any,
        force_insert: bool | tuple[ModelBase, ...] = False,
        force_update: bool = False,
        using: str | None = None,
        update_fields: Iterable[str] | None = None,
    ) -> None:
        fields = None if update_fields is None else set(update_fields)

        if fields is None or "code" in fields:
            self.code = self.code.strip().lower()

        super().save(
            *args,
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=fields,
        )
