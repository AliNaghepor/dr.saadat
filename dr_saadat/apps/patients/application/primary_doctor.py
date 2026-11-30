"""Patient-owned primary-doctor assignment history using workforce contracts."""

from typing import Any
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from dr_saadat.apps.patients.models import PatientDoctorHistory
from dr_saadat.apps.workforce.application.doctors import (
    get_doctor_summaries,
    lock_active_doctor,
)


class PrimaryDoctorUnavailable(Exception):
    """Raised when a doctor became inactive before an assignment committed."""



@transaction.atomic
def synchronize_primary_doctor(
    *, patient: Any, actor: Any, previous_doctor_id: UUID | None
) -> None:
    """Close the old assignment period and append the new current assignment."""
    current_id = patient.primary_doctor_id
    if current_id == previous_doctor_id:
        return
    if current_id is not None and not lock_active_doctor(current_id):
        raise PrimaryDoctorUnavailable
    now = timezone.now()
    PatientDoctorHistory.objects.filter(
        patient_id=patient.pk, ended_at__isnull=True
    ).update(ended_at=now)
    if current_id is not None:
        PatientDoctorHistory.objects.create(
            patient_id=patient.pk,
            doctor_id=current_id,
            assigned_at=now,
            changed_by=actor,
        )


def get_primary_doctor_history(patient_id: UUID) -> list[dict[str, Any]]:
    """Return patient assignment history with doctor display data from the workforce contract."""
    rows = list(PatientDoctorHistory.objects.filter(patient_id=patient_id))
    summaries = get_doctor_summaries(row.doctor_id for row in rows)
    return [
        {
            "doctor_id": str(row.doctor_id),
            "doctor_name": summaries.get(str(row.doctor_id), {}).get("full_name", ""),
            "assigned_at": row.assigned_at,
            "ended_at": row.ended_at,
            "changed_by_id": row.changed_by_id,
        }
        for row in rows
    ]
