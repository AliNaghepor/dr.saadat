from django.urls import path

from dr_saadat.apps.appointments.api.calendar_views import (
    CalendarDateConversionView,
    CalendarMonthView,
    CalendarPackageListImportView,
)
from dr_saadat.apps.appointments.api.schedule_views import AppointmentSchedulingPolicyView
from dr_saadat.apps.appointments.api.views import (
    AppointmentCalendarCountView,
    AppointmentCancelView,
    AppointmentDetailView,
    AppointmentHistoryView,
    AppointmentListCreateView,
    AppointmentPatientLinkView,
    AppointmentRescheduleView,
    PatientUpcomingAppointmentsView,
)

urlpatterns = [
    path(
        "patients/<uuid:patient_id>/upcoming/",
        PatientUpcomingAppointmentsView.as_view(),
        name="patient-upcoming-appointments",
    ),
    path(
        "calendar-counts/",
        AppointmentCalendarCountView.as_view(),
        name="appointment-calendar-counts",
    ),
    path("calendar/convert/", CalendarDateConversionView.as_view(), name="calendar-convert"),
    path("calendar/month/", CalendarMonthView.as_view(), name="calendar-month"),
    path("calendar/packages/", CalendarPackageListImportView.as_view(), name="calendar-packages"),
    path(
        "scheduling-policy/",
        AppointmentSchedulingPolicyView.as_view(),
        name="appointment-scheduling-policy",
    ),
    path("", AppointmentListCreateView.as_view(), name="appointment-list-create"),
    path("<uuid:appointment_id>/", AppointmentDetailView.as_view(), name="appointment-detail"),
    path(
        "<uuid:appointment_id>/cancel/",
        AppointmentCancelView.as_view(),
        name="appointment-cancel",
    ),
    path(
        "<uuid:appointment_id>/link-patient/",
        AppointmentPatientLinkView.as_view(),
        name="appointment-link-patient",
    ),
    path(
        "<uuid:appointment_id>/reschedule/",
        AppointmentRescheduleView.as_view(),
        name="appointment-reschedule",
    ),
    path(
        "<uuid:appointment_id>/history/",
        AppointmentHistoryView.as_view(),
        name="appointment-history",
    ),
]
