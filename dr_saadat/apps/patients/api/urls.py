from django.urls import path

from dr_saadat.apps.patients.api.views import (
    PatientArchiveView,
    PatientDetailView,
    PatientListCreateView,
    PatientMedicalView,
    PatientOptionDetailView,
    PatientOptionListCreateView,
    PatientOrganizationHistoryView,
    PatientPrimaryDoctorHistoryView,
)

urlpatterns = [
    path("", PatientListCreateView.as_view(), name="patient-list-create"),
    path("options/", PatientOptionListCreateView.as_view(), name="patient-options"),
    path(
        "options/<int:option_id>/",
        PatientOptionDetailView.as_view(),
        name="patient-option-detail",
    ),
    path(
        "<uuid:patient_id>/primary-doctor-history/",
        PatientPrimaryDoctorHistoryView.as_view(),
        name="patient-primary-doctor-history",
    ),
    path(
        "<uuid:patient_id>/organization-history/",
        PatientOrganizationHistoryView.as_view(),
        name="patient-organization-history",
    ),
    path("<uuid:patient_id>/", PatientDetailView.as_view(), name="patient-detail"),
    path("<uuid:patient_id>/archive/", PatientArchiveView.as_view(), name="patient-archive"),
    path("<uuid:patient_id>/medical/", PatientMedicalView.as_view(), name="patient-medical"),
]
