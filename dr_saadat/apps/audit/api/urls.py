from django.urls import path

from dr_saadat.apps.audit.api.views import AuditEventListView

urlpatterns = [
    path("events/", AuditEventListView.as_view(), name="audit-events"),
]
