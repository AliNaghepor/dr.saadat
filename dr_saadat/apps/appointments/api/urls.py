from django.urls import path

from dr_saadat.apps.appointments.api.calendar_views import (
    CalendarDateConversionView,
    CalendarMonthView,
    CalendarPackageListImportView,
)

from dr_saadat.apps.appointments.api.schedule_views import (
    AppointmentSchedulingPolicyView,
    DoctorScheduleExceptionDeleteView,
    DoctorScheduleExceptionListCreateView,
    DoctorWeeklyScheduleView,
)
from dr_saadat.apps.appointments.api.views import (
    AppointmentCancelView,
    AppointmentDetailView,
    AppointmentHistoryView,
    AppointmentListCreateView,
)

urlpatterns = [
    path("calendar/convert/", CalendarDateConversionView.as_view(), name="calendar-convert"),
    path("calendar/month/", CalendarMonthView.as_view(), name="calendar-month"),
    path("calendar/packages/", CalendarPackageListImportView.as_view(), name="calendar-packages"),
    path(
        "scheduling-policy/",
        AppointmentSchedulingPolicyView.as_view(),
        name="appointment-scheduling-policy",
    ),
    path(
        "schedules/<uuid:doctor_id>/",
        DoctorWeeklyScheduleView.as_view(),
        name="doctor-weekly-schedule",
    ),
    path(
        "schedules/<uuid:doctor_id>/exceptions/",
        DoctorScheduleExceptionListCreateView.as_view(),
        name="doctor-schedule-exceptions",
    ),
    path(
        "schedules/<uuid:doctor_id>/exceptions/<int:exception_id>/",
        DoctorScheduleExceptionDeleteView.as_view(),
        name="doctor-schedule-exception-delete",
    ),
    path("", AppointmentListCreateView.as_view(), name="appointment-list-create"),
    path("<uuid:appointment_id>/", AppointmentDetailView.as_view(), name="appointment-detail"),
    path(
        "<uuid:appointment_id>/cancel/",
        AppointmentCancelView.as_view(),
        name="appointment-cancel",
    ),
    path(
        "<uuid:appointment_id>/history/",
        AppointmentHistoryView.as_view(),
        name="appointment-history",
    ),
]
