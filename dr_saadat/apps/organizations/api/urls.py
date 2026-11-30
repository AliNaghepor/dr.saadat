from django.urls import path

from dr_saadat.apps.organizations.api import views

urlpatterns = [
    path("", views.OrganizationListCreateView.as_view(), name="organization-list-create"),
    path(
        "<int:organization_id>/",
        views.OrganizationDetailView.as_view(),
        name="organization-detail",
    ),
]
