"""Transactional appointment commands and slot-conflict enforcement."""

from datetime import datetime, time, timedelta
from typing import Any
from uuid import UUID

from django.db import transaction

from dr_saadat.apps.appointments.application.schedule_rules import assert_within_doctor_schedule
from dr_saadat.apps.appointments.models import (
    Appointment,
    AppointmentHistory,
    AppointmentNumberSequence,
)
from dr_saadat.apps.patients.application.appointment_references import lock_patient
from dr_saadat.apps.workdays.application.commands import assert_workdays_open_or_future
from dr_saadat.apps.workforce.application.doctors import (
    is_active_doctor,
    lock_active_doctor,
    lock_doctor,
)


class AppointmentReferenceUnavailable(Exception):
    """A patient or doctor reference is missing, inactive, or inaccessible."""


class AppointmentStateConflict(Exception):
    """An appointment cannot undergo the requested state transition."""


class AppointmentTimeConflict(Exception):
    """The requested slot conflicts with an existing booking."""


def _appointment_interval(appointment: Appointment) -> tuple[datetime, datetime]:
    start = datetime.combine(appointment.appointment_date, appointment.start_time)
    return start, start + timedelta(minutes=appointment.duration_minutes)


def _assert_slot_available(
    *,
    doctor_id: UUID,
    appointment_date: Any,
    start_time: Any,
    duration_minutes: int,
    patient_id: UUID | None,
    exclude_appointment_id: UUID | None = None,
) -> None:
    start = datetime.combine(appointment_date, start_time)
    end = start + timedelta(minutes=duration_minutes)
    next_midnight = datetime.combine(appointment_date + timedelta(days=1), time.min)
    if end > next_midnight:
        raise AppointmentTimeConflict("An appointment cannot extend beyond the selected day.")
    existing = Appointment.objects.filter(
        doctor_id=doctor_id, appointment_date=appointment_date
    ).exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.RESCHEDULED])
    if exclude_appointment_id is not None:
        existing = existing.exclude(pk=exclude_appointment_id)

    for appointment in existing.only("id", "start_time", "duration_minutes", "appointment_date"):
        existing_start, existing_end = _appointment_interval(appointment)
        if start < existing_end and existing_start < end:
            raise AppointmentTimeConflict(
                "The selected doctor already has an appointment in this time range."
            )

    if patient_id is not None:
        duplicate = Appointment.objects.filter(
            patient_id=patient_id, appointment_date=appointment_date, start_time=start_time
        ).exclude(status__in=[Appointment.Status.CANCELLED, Appointment.Status.RESCHEDULED])
        if exclude_appointment_id is not None:
            duplicate = duplicate.exclude(pk=exclude_appointment_id)
        if duplicate.exists():
            raise AppointmentTimeConflict(
                "This patient already has an appointment at the selected date and time."
            )


@transaction.atomic
def create_appointment(
    *,
    actor: Any,
    values: dict[str, Any],
    exclude_appointment_id: UUID | None = None,
    idempotency_key: str = "",
    idempotency_request_hash: str = "",
) -> Appointment:
    assert_workdays_open_or_future([values["appointment_date"]])
    doctor_id = values["doctor_id"]
    patient_id = values.get("patient_id")
    # Lock order is doctor -> patient -> sequence. Every booking for a doctor
    # serializes here, preventing concurrent requests from taking the same slot.
    if not lock_active_doctor(doctor_id):
        raise AppointmentReferenceUnavailable("Select an existing active doctor.")
    if patient_id is not None and not lock_patient(patient_id):
        raise AppointmentReferenceUnavailable("Select an existing patient.")

    _assert_slot_available(
        doctor_id=doctor_id,
        appointment_date=values["appointment_date"],
        start_time=values["start_time"],
        duration_minutes=values["duration_minutes"],
        patient_id=patient_id,
        exclude_appointment_id=exclude_appointment_id,
    )
    assert_within_doctor_schedule(
        doctor_id=doctor_id,
        appointment_date=values["appointment_date"],
        start_time=values["start_time"],
        duration_minutes=values["duration_minutes"],
    )
    AppointmentNumberSequence.objects.get_or_create(pk=1, defaults={"next_value": 1})
    sequence = AppointmentNumberSequence.objects.select_for_update().get(pk=1)
    number = sequence.next_value
    sequence.next_value = number + 1
    sequence.save(update_fields=["next_value"])
    appointment = Appointment.objects.create(
        appointment_number=f"{number:010d}",
        created_by=actor,
        updated_by=actor,
        idempotency_key=idempotency_key,
        idempotency_request_hash=idempotency_request_hash,
        **values,
    )
    AppointmentHistory.objects.bulk_create(
        [
            AppointmentHistory(
                appointment=appointment,
                change_type=AppointmentHistory.ChangeType.STATUS,
                old_value="",
                new_value=appointment.status,
                changed_by=actor,
            ),
            AppointmentHistory(
                appointment=appointment,
                change_type=AppointmentHistory.ChangeType.FOLLOWUP,
                old_value="",
                new_value=appointment.followup_status,
                changed_by=actor,
            ),
        ]
    )
    return appointment


@transaction.atomic
def update_appointment(
    *, appointment_id: UUID, actor: Any, values: dict[str, Any]
) -> tuple[Appointment, dict[str, Any]] | None:
    snapshot = (
        Appointment.objects.filter(pk=appointment_id)
        .only("doctor_id", "patient_id", "updated_at", "appointment_date")
        .first()
    )
    if snapshot is None:
        return None
    assert_workdays_open_or_future(
        [snapshot.appointment_date, values.get("appointment_date", snapshot.appointment_date)]
    )
    target_doctor_id = values.get("doctor_id", snapshot.doctor_id)
    for doctor_id in sorted({snapshot.doctor_id, target_doctor_id}, key=str):
        if not lock_doctor(doctor_id):
            raise AppointmentReferenceUnavailable("The appointment doctor no longer exists.")
    schedule_fields = {"doctor_id", "appointment_date", "start_time", "duration_minutes"}
    if values.keys() & schedule_fields:
        if not is_active_doctor(target_doctor_id):
            raise AppointmentReferenceUnavailable("The selected doctor is no longer active.")
        if snapshot.patient_id is not None and not lock_patient(snapshot.patient_id):
            raise AppointmentReferenceUnavailable("The appointment patient no longer exists.")
    appointment = Appointment.objects.select_for_update().filter(pk=appointment_id).first()
    if appointment is None:
        return None
    if appointment.doctor_id != snapshot.doctor_id or appointment.updated_at != snapshot.updated_at:
        raise AppointmentStateConflict("The appointment changed concurrently. Reload and retry.")
    if appointment.status in {
        Appointment.Status.CANCELLED,
        Appointment.Status.RESCHEDULED,
        Appointment.Status.ATTENDED,
        Appointment.Status.NO_SHOW,
    } and set(values) - {"followup_status", "followup_note"}:
        raise AppointmentStateConflict("A closed appointment cannot be edited.")

    next_status = values.get("status", appointment.status)
    allowed_transitions: dict[str, set[str]] = {
        Appointment.Status.SCHEDULED: {
            Appointment.Status.CONFIRMED,
            Appointment.Status.ATTENDED,
            Appointment.Status.NO_SHOW,
        },
        Appointment.Status.CONFIRMED: {
            Appointment.Status.ATTENDED,
            Appointment.Status.NO_SHOW,
        },
    }
    if next_status != appointment.status and next_status not in allowed_transitions.get(
        appointment.status, set()
    ):
        raise AppointmentStateConflict(
            "The requested appointment status transition is not allowed."
        )

    appointment_date = values.get("appointment_date", appointment.appointment_date)
    start_time = values.get("start_time", appointment.start_time)
    duration = values.get("duration_minutes", appointment.duration_minutes)
    if any(
        field in values
        for field in ("doctor_id", "appointment_date", "start_time", "duration_minutes")
    ):
        _assert_slot_available(
            doctor_id=target_doctor_id,
            appointment_date=appointment_date,
            start_time=start_time,
            duration_minutes=duration,
            patient_id=appointment.patient_id,
            exclude_appointment_id=appointment.pk,
        )
        assert_within_doctor_schedule(
            doctor_id=target_doctor_id,
            appointment_date=appointment_date,
            start_time=start_time,
            duration_minutes=duration,
        )

    before = {
        "doctor_id": str(appointment.doctor_id),
        "appointment_date": appointment.appointment_date.isoformat(),
        "start_time": appointment.start_time.isoformat(),
        "duration_minutes": appointment.duration_minutes,
        "reason": appointment.reason,
        "status": appointment.status,
        "followup_status": appointment.followup_status,
    }
    old_status, old_followup = appointment.status, appointment.followup_status
    followup_note = values.get("followup_note", "")
    for field, value in values.items():
        if field != "followup_note":
            setattr(appointment, field, value)
    appointment.updated_by = actor
    appointment.save()
    history = []
    if appointment.status != old_status:
        history.append(
            AppointmentHistory(
                appointment=appointment,
                change_type=AppointmentHistory.ChangeType.STATUS,
                old_value=old_status,
                new_value=appointment.status,
                changed_by=actor,
            )
        )
    if appointment.followup_status != old_followup or followup_note:
        history.append(
            AppointmentHistory(
                appointment=appointment,
                change_type=AppointmentHistory.ChangeType.FOLLOWUP,
                old_value=old_followup,
                new_value=appointment.followup_status,
                changed_by=actor,
                note=followup_note,
            )
        )
    if history:
        AppointmentHistory.objects.bulk_create(history)
    return appointment, before


@transaction.atomic
def link_temporary_patient(
    *, appointment_id: UUID, patient_id: UUID, actor: Any, note: str = ""
) -> Appointment | None:
    snapshot = (
        Appointment.objects.filter(pk=appointment_id).only("doctor_id", "appointment_date").first()
    )
    if snapshot is None:
        return None
    assert_workdays_open_or_future([snapshot.appointment_date])
    if not lock_doctor(snapshot.doctor_id):
        raise AppointmentReferenceUnavailable("The appointment doctor no longer exists.")
    if not lock_patient(patient_id):
        raise AppointmentReferenceUnavailable("Select an existing patient.")
    appointment = Appointment.objects.select_for_update().filter(pk=appointment_id).first()
    if appointment is None:
        return None
    if (
        appointment.patient_id is not None
        or not appointment.temporary_patient_info
        or appointment.status == Appointment.Status.RESCHEDULED
        or appointment.rescheduled_to_id is not None
    ):
        raise AppointmentStateConflict(
            "Only an unlinked temporary appointment without a replacement can be linked."
        )
    temporary_snapshot = dict(appointment.temporary_patient_info)
    _assert_slot_available(
        doctor_id=appointment.doctor_id,
        appointment_date=appointment.appointment_date,
        start_time=appointment.start_time,
        duration_minutes=appointment.duration_minutes,
        patient_id=patient_id,
        exclude_appointment_id=appointment.pk,
    )
    appointment.patient_id = patient_id
    appointment.temporary_patient_info = {}
    appointment.updated_by = actor
    appointment.save(
        update_fields=["patient_id", "temporary_patient_info", "updated_by", "updated_at"]
    )
    AppointmentHistory.objects.create(
        appointment=appointment,
        change_type=AppointmentHistory.ChangeType.PATIENT_LINK,
        old_value="temporary",
        new_value=str(patient_id),
        temporary_patient_snapshot=temporary_snapshot,
        changed_by=actor,
        note=note,
    )
    return appointment


@transaction.atomic
def reschedule_appointment(
    *, appointment_id: UUID, actor: Any, values: dict[str, Any]
) -> tuple[Appointment, Appointment, dict[str, Any]] | None:
    snapshot = (
        Appointment.objects.filter(pk=appointment_id)
        .only("doctor_id", "patient_id", "updated_at", "appointment_date")
        .first()
    )
    if snapshot is None:
        return None
    assert_workdays_open_or_future([snapshot.appointment_date, values["appointment_date"]])
    target_doctor_id = values.get("doctor_id", snapshot.doctor_id)
    for doctor_id in sorted({snapshot.doctor_id, target_doctor_id}, key=str):
        if not lock_doctor(doctor_id):
            raise AppointmentReferenceUnavailable("The selected doctor no longer exists.")
    if not is_active_doctor(target_doctor_id):
        raise AppointmentReferenceUnavailable("Select an existing active doctor.")
    if snapshot.patient_id is not None and not lock_patient(snapshot.patient_id):
        raise AppointmentReferenceUnavailable("The appointment patient no longer exists.")
    appointment = Appointment.objects.select_for_update().filter(pk=appointment_id).first()
    if appointment is None:
        return None
    if (
        appointment.doctor_id != snapshot.doctor_id
        or appointment.patient_id != snapshot.patient_id
        or appointment.updated_at != snapshot.updated_at
    ):
        raise AppointmentStateConflict("The appointment changed concurrently. Reload and retry.")
    if appointment.status not in {Appointment.Status.SCHEDULED, Appointment.Status.CONFIRMED}:
        raise AppointmentStateConflict(
            "Only scheduled or confirmed appointments can be rescheduled."
        )
    if appointment.rescheduled_to_id is not None:
        raise AppointmentStateConflict("This appointment already has a replacement.")

    appointment_date = values["appointment_date"]
    start_time = values["start_time"]
    duration = values.get("duration_minutes", appointment.duration_minutes)
    if (
        target_doctor_id == appointment.doctor_id
        and appointment_date == appointment.appointment_date
        and start_time == appointment.start_time
        and duration == appointment.duration_minutes
    ):
        raise AppointmentStateConflict(
            "The replacement must change the date, time, doctor, or duration."
        )

    before = {
        "doctor_id": str(appointment.doctor_id),
        "appointment_date": appointment.appointment_date.isoformat(),
        "start_time": appointment.start_time.isoformat(),
        "duration_minutes": appointment.duration_minutes,
        "reason": appointment.reason,
        "status": appointment.status,
    }
    replacement_values: dict[str, Any] = {
        "patient_id": appointment.patient_id,
        "temporary_patient_info": dict(appointment.temporary_patient_info),
        "doctor_id": target_doctor_id,
        "appointment_date": appointment_date,
        "start_time": start_time,
        "duration_minutes": duration,
        "reason": values.get("reason", appointment.reason),
    }
    replacement = create_appointment(
        actor=actor, values=replacement_values, exclude_appointment_id=appointment.pk
    )
    previous_status = appointment.status
    appointment.status = Appointment.Status.RESCHEDULED
    appointment.rescheduled_to = replacement
    appointment.updated_by = actor
    appointment.save(update_fields=["status", "rescheduled_to", "updated_by", "updated_at"])
    AppointmentHistory.objects.create(
        appointment=appointment,
        change_type=AppointmentHistory.ChangeType.STATUS,
        old_value=previous_status,
        new_value=Appointment.Status.RESCHEDULED,
        changed_by=actor,
        note=values.get("note", ""),
    )
    return appointment, replacement, before


@transaction.atomic
def cancel_appointment(*, appointment_id: UUID, actor: Any) -> tuple[Appointment, str] | None:
    snapshot = (
        Appointment.objects.filter(pk=appointment_id).only("doctor_id", "appointment_date").first()
    )
    if snapshot is None:
        return None
    assert_workdays_open_or_future([snapshot.appointment_date])
    if not lock_doctor(snapshot.doctor_id):
        return None
    appointment = Appointment.objects.select_for_update().filter(pk=appointment_id).first()
    if appointment is None:
        return None
    if appointment.status == Appointment.Status.CANCELLED:
        return appointment, Appointment.Status.CANCELLED
    if appointment.status not in {Appointment.Status.SCHEDULED, Appointment.Status.CONFIRMED}:
        raise AppointmentStateConflict("Only scheduled or confirmed appointments can be cancelled.")
    previous = appointment.status
    appointment.status = Appointment.Status.CANCELLED
    appointment.updated_by = actor
    appointment.save(update_fields=["status", "updated_by", "updated_at"])
    AppointmentHistory.objects.create(
        appointment=appointment,
        change_type=AppointmentHistory.ChangeType.STATUS,
        old_value=previous,
        new_value=appointment.status,
        changed_by=actor,
    )
    return appointment, previous
