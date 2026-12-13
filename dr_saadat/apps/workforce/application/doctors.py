"""Stable read contracts for consumers of the workforce bounded context."""

from collections.abc import Iterable
from uuid import UUID

from django.db.models import QuerySet

from dr_saadat.apps.workforce.models import Doctor


def is_active_doctor(doctor_id: UUID) -> bool:
    return Doctor.objects.filter(pk=doctor_id, is_active=True).exists()


def lock_active_doctor(doctor_id: UUID) -> bool:
    """Lock an active doctor row while a patient assignment transaction commits."""
    return (
        Doctor.objects.select_for_update().filter(pk=doctor_id, is_active=True).only("pk").first()
        is not None
    )


def get_doctor_summary(doctor_id: UUID | None) -> dict[str, str] | None:
    if doctor_id is None:
        return None
    return get_doctor_summaries([doctor_id]).get(str(doctor_id))


def get_doctor_summaries(doctor_ids: Iterable[UUID]) -> dict[str, dict[str, str]]:
    doctors = Doctor.objects.filter(pk__in=doctor_ids).only(
        "id", "first_name", "last_name", "specialty"
    )
    return {
        str(doctor.pk): {
            "id": str(doctor.pk),
            "full_name": f"{doctor.first_name} {doctor.last_name}".strip(),
            "specialty": doctor.specialty,
        }
        for doctor in doctors
    }


def lock_doctor(doctor_id: UUID) -> bool:
    """Lock an existing doctor row regardless of active state.

    Appointment cancellation uses this lock to serialize slot release with
    concurrent booking, even after a doctor has been deactivated.
    """
    return Doctor.objects.select_for_update().filter(pk=doctor_id).only("pk").first() is not None


def active_doctors_for_patient_assignment() -> QuerySet[Doctor]:
    return Doctor.objects.filter(is_active=True).only("id", "first_name", "last_name")


def get_claim_doctor_labels(doctor_ids: Iterable[UUID]) -> dict[UUID, dict[str, str]]:
    """Snapshot the actual treating provider identifiers at claim creation."""
    return {
        doctor_id: {"doctor_name": f"{first} {last}".strip(), "medical_license": license_number}
        for doctor_id, first, last, license_number in Doctor.objects.filter(pk__in=doctor_ids)
        .order_by()
        .values_list("pk", "first_name", "last_name", "license_number")
    }
