from django.urls import path

from dr_saadat.apps.workforce.api.staff_views import StaffMemberDetailView, StaffMemberListCreateView
from dr_saadat.apps.workforce.api.views import DoctorDetailView, DoctorListCreateView

urlpatterns = [
    path("", DoctorListCreateView.as_view(), name="doctor-list-create"),
    path("<uuid:doctor_id>/", DoctorDetailView.as_view(), name="doctor-detail"),
]

staff_urlpatterns = [
    path("", StaffMemberListCreateView.as_view(), name="staff-list-create"),
    path("<uuid:staff_id>/", StaffMemberDetailView.as_view(), name="staff-detail"),
]
