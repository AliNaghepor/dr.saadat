"""Appointment lookup contracts for other bounded contexts."""

from uuid import UUID

from dr_saadat.apps.appointments.models import Appointment


def appointment_matches_patient(appointment_id: UUID, patient_id: UUID) -> bool:
    """Return whether an appointment belongs to this patient and is not superseded/cancelled."""
    return (
        Appointment.objects.select_for_update()
        .filter(
            pk=appointment_id,
            patient_id=patient_id,
        )
        .exclude(
            status__in=[
                Appointment.Status.CANCELLED,
                Appointment.Status.RESCHEDULED,
                Appointment.Status.NO_SHOW,
            ]
        )
        .exists()
    )
