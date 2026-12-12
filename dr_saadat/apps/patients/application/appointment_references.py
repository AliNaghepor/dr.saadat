"""Patient-reference operations exposed to the appointments bounded context."""

from collections.abc import Iterable
from uuid import UUID

from dr_saadat.apps.patients.models import Patient


def patient_exists(patient_id: UUID) -> bool:
    """Return whether the referenced patient exists."""
    return Patient.objects.filter(pk=patient_id).exists()


def lock_patient(patient_id: UUID) -> bool:
    """Lock an existing patient row while an appointment is committed."""
    return Patient.objects.select_for_update().filter(pk=patient_id).only("pk").first() is not None


def get_appointment_patient_summaries(patient_ids: Iterable[UUID]) -> dict[str, dict[str, str]]:
    """Provide only the patient details needed at the appointment desk."""
    patients = Patient.objects.filter(pk__in=patient_ids).only(
        "id",
        "file_number",
        "first_name",
        "last_name",
        "mobile",
        "landline",
        "national_id",
        "alternate_identifier",
    )
    return {
        str(patient.pk): {
            "file_number": patient.file_number,
            "full_name": f"{patient.first_name} {patient.last_name}".strip(),
            "mobile": patient.mobile or "",
            "landline": patient.landline or "",
            "national_id": patient.national_id,
            "alternate_identifier": patient.alternate_identifier,
        }
        for patient in patients
    }
