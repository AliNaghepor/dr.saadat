"""Doctor profiles owned by the workforce bounded context."""

import uuid

from django.conf import settings
from django.db import models


class Doctor(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    license_number = models.CharField(max_length=64, blank=True, default="")
    specialty = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=20, blank=True)
    email = models.EmailField(blank=True)
    notes = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="created_doctors"
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="updated_doctors"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("last_name", "first_name", "pk")
        constraints = [
            models.UniqueConstraint(
                fields=("license_number",),
                condition=~models.Q(license_number=""),
                name="workforce_doctor_license_uniq",
            ),
        ]
        indexes = [
            models.Index(fields=("is_active", "last_name"), name="workforce_doc_active_idx")
        ]

    def __str__(self) -> str:
        return f"Dr. {self.first_name} {self.last_name}".strip()
