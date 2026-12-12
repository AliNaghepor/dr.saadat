from django.db import models

from dr_saadat.apps.clinic.validators import validate_clinic_timezone


class ClinicProfile(models.Model):
    """Human-readable clinic identity for the owning installation."""

    installation = models.OneToOneField(
        "clinic.Installation",
        on_delete=models.PROTECT,
        related_name="clinic_profile",
    )
    logo = models.BinaryField(default=bytes, blank=True)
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
