"""Doctor schedule resolution and appointment-time validation."""

from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from persiantools.jdatetime import JalaliDate

from dr_saadat.apps.appointments.models import (
    AppointmentSchedulingPolicy,
    CalendarDay,
    CalendarPackage,
    DoctorScheduleException,
    DoctorWeeklySchedule,
)


class AppointmentScheduleConflict(Exception):
    """The requested appointment is outside the doctor's configured schedule."""


def assert_within_doctor_schedule(
    *,
    doctor_id: UUID,
    appointment_date: Any,
    start_time: Any,
    duration_minutes: int,
) -> None:
    policy = AppointmentSchedulingPolicy.objects.select_for_update().filter(pk=1).first()
    allow_outside = bool(policy and policy.allow_outside_working_hours)
    allow_closed_day = bool(policy and policy.allow_on_non_working_days)

    exception = DoctorScheduleException.objects.filter(
        doctor_id=doctor_id, exception_date=appointment_date
    ).first()
    jalali_year = JalaliDate.fromgregorian(date=appointment_date).year
    calendar_package = CalendarPackage.objects.select_for_update().filter(
        calendar_year=jalali_year, is_active=True
    ).first()
    if calendar_package is None:
        calendar_package = CalendarPackage.objects.filter(
            calendar_year=jalali_year, is_active=True
        ).first()
    is_official_holiday = bool(
        calendar_package
        and CalendarDay.objects.filter(
            calendar_package=calendar_package,
            date=appointment_date,
            is_official_holiday=True,
        ).exists()
    )
    if is_official_holiday and exception is None:
        if allow_closed_day:
            return
        raise AppointmentScheduleConflict("The selected date is an official holiday.")

    if exception is not None:
        is_working = exception.is_working
        start = exception.start_time
        end = exception.end_time
        break_start = exception.break_start
        break_end = exception.break_end
    else:
        weekly = DoctorWeeklySchedule.objects.filter(
            doctor_id=doctor_id, weekday=appointment_date.weekday()
        ).first()
        if weekly is None:
            raise AppointmentScheduleConflict(
                "The doctor's working hours are not configured for this weekday."
            )
        is_working = weekly.is_working
        start = weekly.start_time
        end = weekly.end_time
        break_start = weekly.break_start
        break_end = weekly.break_end

    if not is_working:
        if allow_closed_day:
            return
        raise AppointmentScheduleConflict("The doctor is not working on the selected date.")

    if start is None or end is None:
        raise AppointmentScheduleConflict("The doctor's working interval is incomplete.")

    appointment_start = datetime.combine(appointment_date, start_time)
    appointment_end = appointment_start + timedelta(minutes=duration_minutes)
    work_start = datetime.combine(appointment_date, start)
    work_end = datetime.combine(appointment_date, end)
    if appointment_start < work_start or appointment_end > work_end:
        if not allow_outside:
            raise AppointmentScheduleConflict(
                "The appointment must fit entirely within the doctor's working hours."
            )

    if break_start is not None and break_end is not None:
        pause_start = datetime.combine(appointment_date, break_start)
        pause_end = datetime.combine(appointment_date, break_end)
        if appointment_start < pause_end and pause_start < appointment_end:
            raise AppointmentScheduleConflict("The selected time overlaps the doctor's break.")
