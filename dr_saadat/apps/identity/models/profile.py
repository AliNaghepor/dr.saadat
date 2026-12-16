from collections.abc import Iterable
from typing import Any

from django.conf import settings
from django.db import models
from django.db.models.base import ModelBase
from django.utils import timezone


class IdentityProfile(models.Model):
    """Clinic-specific identity and access data for a standard Django user."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="identity_profile",
    )
    theme = models.CharField(max_length=24, default="royal-navy")
    is_locked = models.BooleanField(default=False)
    locked_at = models.DateTimeField(null=True, blank=True)
    must_change_password = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    roles = models.ManyToManyField(
        "identity.Role",
        blank=True,
        related_name="profiles",
    )

    class Meta:
        ordering = ("user_id", "pk")
        constraints = [
            models.CheckConstraint(
                condition=models.Q(is_locked=False) | models.Q(locked_at__isnull=False),
                name="identity_locked_profile_has_timestamp",
            ),
        ]

    def __str__(self) -> str:
        return f"Identity profile for user {self.user_id}"

    def save(
        self,
        *args: Any,
        force_insert: bool | tuple[ModelBase, ...] = False,
        force_update: bool = False,
        using: str | None = None,
        update_fields: Iterable[str] | None = None,
    ) -> None:
        fields = None if update_fields is None else set(update_fields)
        if self.is_locked and self.locked_at is None:
            self.locked_at = timezone.now()
            if fields is not None:
                fields.add("locked_at")
        elif not self.is_locked and self.locked_at is not None:
            self.locked_at = None
            if fields is not None:
                fields.add("locked_at")

        super().save(
            *args,
            force_insert=force_insert,
            force_update=force_update,
            using=using,
            update_fields=fields,
        )

    @property
    def account_status(self) -> str:
        if self.is_locked:
            return "locked"
        if not self.user.is_active:
            return "inactive"
        return "active"

    def lock_account(self) -> None:
        self.is_locked = True
        self.save(update_fields=["is_locked", "locked_at"])

    def deactivate_account(self) -> None:
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.is_locked = False
        self.save(update_fields=["is_locked", "locked_at"])

    def activate_account(self) -> None:
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        self.is_locked = False
        self.save(update_fields=["is_locked", "locked_at"])
