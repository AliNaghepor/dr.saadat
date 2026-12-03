from django.urls import path

from dr_saadat.apps.workforce.api.staff_views import (
    StaffMemberDetailView,
    StaffMemberListCreateView,
)

urlpatterns = [
    path("", StaffMemberListCreateView.as_view(), name="staff-list-create"),
    path("<uuid:staff_id>/", StaffMemberDetailView.as_view(), name="staff-detail"),
]
