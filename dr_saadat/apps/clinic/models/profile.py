from zoneinfo import available_timezones

from django.core.exceptions import ValidationError
from django.db import models


def validate_clinic_timezone(value: str) -> None:
    """Accept only known IANA timezone identifiers."""
    if value not in available_timezones():
        raise ValidationError("Enter a valid IANA timezone identifier.")


class ClinicProfile(models.Model):
    """Human-readable clinic identity for the owning installation."""

    installation = models.OneToOneField(
        "clinic.Installation",
        on_delete=models.PROTECT,
        related_name="clinic_profile",
    )
    name = models.CharField(max_length=200)
    responsible_doctor_name = models.CharField(max_length=200, blank=True)
    address = models.TextField(blank=True)
    phone_number = models.CharField(max_length=32, blank=True)
    timezone = models.CharField(
        max_length=64,
        default="Asia/Tehran",
        validators=[validate_clinic_timezone],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("pk",)

    def __str__(self) -> str:
        return self.name
