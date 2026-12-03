from django.urls import path

from dr_saadat.apps.workforce.api.views import DoctorDetailView, DoctorListCreateView

urlpatterns = [
    path("", DoctorListCreateView.as_view(), name="doctor-list-create"),
    path("<uuid:doctor_id>/", DoctorDetailView.as_view(), name="doctor-detail"),
]
