"""Patient-owned primary-doctor assignment history using workforce contracts."""

from typing import Any
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from dr_saadat.apps.patients.models import PatientDoctorHistory


@transaction.atomic
def synchronize_primary_doctor(
    *, patient: Any, actor: Any, previous_doctor_id: UUID | None
) -> None:
    current_id = patient.primary_doctor_id
    if current_id == previous_doctor_id:
        return
    now = timezone.now()
    PatientDoctorHistory.objects.filter(
        patient_id=patient.pk, ended_at__isnull=True
    ).update(ended_at=now)
    if current_id is not None:
        PatientDoctorHistory.objects.create(
            patient_id=patient.pk, doctor_id=current_id, assigned_at=now, changed_by=actor
        )


def get_primary_doctor_history(patient_id: UUID) -> list[dict[str, Any]]:
    from dr_saadat.apps.workforce.application.doctors import get_doctor_summaries

    rows = list(PatientDoctorHistory.objects.filter(patient_id=patient_id))
    summaries = get_doctor_summaries(row.doctor_id for row in rows)
    result = []
    for row in rows:
        summary = summaries.get(str(row.doctor_id))
        result.append({
            "doctor_id": str(row.doctor_id),
            "doctor_name": summary["full_name"] if summary else "",
            "assigned_at": row.assigned_at,
            "ended_at": row.ended_at,
            "changed_by_id": row.changed_by_id,
        })
    return result
