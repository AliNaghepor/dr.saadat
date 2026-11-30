"""Patient-reference operations exposed to the appointments bounded context."""

from uuid import UUID

from django.db.models import QuerySet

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



def visible_appointment_patient_ids() -> QuerySet[UUID]:
    """Query active patient IDs for appointment visibility without exposing patient ORM models."""
    return Patient.objects.filter(is_archived=False).values_list("pk", flat=True)
