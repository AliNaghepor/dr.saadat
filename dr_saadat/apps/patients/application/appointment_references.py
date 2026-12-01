"""Patient-reference operations exposed to the appointments bounded context."""

from uuid import UUID

from dr_saadat.apps.patients.models import Patient


def patient_exists(patient_id: UUID) -> bool:
    """Return whether the referenced patient exists."""
    return Patient.objects.filter(pk=patient_id).exists()


def lock_patient(patient_id: UUID) -> bool:
    """Lock an existing patient row while an appointment is committed."""
    return (
        Patient.objects.select_for_update()
        .filter(pk=patient_id)
        .only("pk")
        .first()
        is not None
    )

