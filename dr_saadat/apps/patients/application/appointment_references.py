"""Patient-reference operations exposed to the appointments bounded context."""

from uuid import UUID

from dr_saadat.apps.patients.models import Patient


def is_active_patient(patient_id: UUID) -> bool:
    """Return whether the referenced patient exists and is not archived."""
    return Patient.objects.filter(pk=patient_id, is_archived=False).exists()


def lock_active_patient(patient_id: UUID) -> bool:
    """Lock an active patient row while an appointment is committed."""
    return (
        Patient.objects.select_for_update()
        .filter(pk=patient_id, is_archived=False)
        .only("pk")
        .first()
        is not None
    )
