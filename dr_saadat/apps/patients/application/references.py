"""Patient visibility contracts for the treatments bounded context."""

from uuid import UUID

from dr_saadat.apps.patients.application.appointment_references import (
    patient_exists,
    lock_patient,
)
from dr_saadat.apps.patients.models import Patient


def is_visible_patient(patient_id: UUID) -> bool:
    """Return whether a patient record exists."""
    return Patient.objects.filter(pk=patient_id).exists()


__all__ = [
    "patient_exists",
    "is_visible_patient",
    "lock_patient",
]
