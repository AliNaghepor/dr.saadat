from django.urls import path

from dr_saadat.apps.documents.api.views import (
    PatientDocumentDownloadView,
    PatientDocumentListCreateView,
)

urlpatterns = [
    path("", PatientDocumentListCreateView.as_view(), name="patient-document-list-create"),
    path(
        "<uuid:document_id>/download/",
        PatientDocumentDownloadView.as_view(),
        name="patient-document-download",
    ),
]
