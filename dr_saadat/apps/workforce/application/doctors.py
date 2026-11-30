"""Stable read contracts for consumers of the workforce bounded context."""

from uuid import UUID

from dr_saadat.apps.workforce.models import Doctor


def get_active_doctor(doctor_id: UUID) -> Doctor | None:
    return Doctor.objects.filter(pk=doctor_id, is_active=True).first()


def get_doctor_summary(doctor_id: UUID | None) -> dict[str, str] | None:
    if doctor_id is None:
        return None
    doctor = Doctor.objects.filter(pk=doctor_id).only(
        "id", "first_name", "last_name", "specialty"
    ).first()
    if doctor is None:
        return None
    return {
        "id": str(doctor.pk),
        "full_name": f"{doctor.first_name} {doctor.last_name}".strip(),
        "specialty": doctor.specialty,
    }
