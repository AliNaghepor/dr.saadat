"""Enforce the clinic-wide official holiday policy, independent of doctors."""

from datetime import date

from persiantools.jdatetime import JalaliDate

from dr_saadat.apps.appointments.application.calendar_locks import lock_calendar_year
from dr_saadat.apps.appointments.models import (
    AppointmentSchedulingPolicy,
    CalendarDay,
    CalendarPackage,
)


class AppointmentScheduleConflict(Exception):
    """The clinic-wide official holiday policy prevents booking."""

    public_reason = "appointment_official_holiday"


def assert_booking_not_on_official_holiday(appointment_date: date) -> None:
    policy = AppointmentSchedulingPolicy.objects.select_for_update().filter(pk=1).first()
    jalali_year = JalaliDate.to_jalali(appointment_date).year
    lock_calendar_year(jalali_year)
    calendar_package = (
        CalendarPackage.objects.select_for_update()
        .filter(calendar_year=jalali_year, is_active=True)
        .first()
    )
    if policy and policy.allow_on_non_working_days:
        return
    if (
        calendar_package
        and CalendarDay.objects.filter(
            calendar_package=calendar_package, date=appointment_date, is_official_holiday=True
        ).exists()
    ):
        raise AppointmentScheduleConflict("The selected date is an official holiday.")
