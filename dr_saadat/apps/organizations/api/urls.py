from django.urls import path

from dr_saadat.apps.organizations.api.views import (
    OrganizationDetailView,
    OrganizationListCreateView,
)


urlpatterns = [
    path("", OrganizationListCreateView.as_view(), name="organization-list-create"),
    path("<int:organization_id>/", OrganizationDetailView.as_view(), name="organization-detail"),
]
