from django.urls import path

from dr_saadat.apps.appointments.api.schedule_views import (\n    AppointmentSchedulingPolicyView,\n    DoctorScheduleExceptionDeleteView,\n    DoctorScheduleExceptionListCreateView,\n    DoctorWeeklyScheduleView,\n)\nfrom dr_saadat.apps.appointments.api.views import (
    AppointmentCancelView,
    AppointmentDetailView,
    AppointmentHistoryView,
    AppointmentListCreateView,
)

urlpatterns = [\n    path(\"scheduling-policy/\", AppointmentSchedulingPolicyView.as_view(), name=\"appointment-scheduling-policy\"),\n    path(\"schedules/<uuid:doctor_id>/\", DoctorWeeklyScheduleView.as_view(), name=\"doctor-weekly-schedule\"),\n    path(\"schedules/<uuid:doctor_id>/exceptions/\", DoctorScheduleExceptionListCreateView.as_view(), name=\"doctor-schedule-exceptions\"),\n    path(\"schedules/<uuid:doctor_id>/exceptions/<int:exception_id>/\", DoctorScheduleExceptionDeleteView.as_view(), name=\"doctor-schedule-exception-delete\"),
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
