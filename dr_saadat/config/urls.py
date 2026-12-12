"""Root URL configuration."""

from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny

from dr_saadat.apps.backup.status import BackupStatusView
from dr_saadat.apps.clinic.license_views import activate_license, license_status
from dr_saadat.apps.clinic.profile_views import ClinicProfileView
from dr_saadat.apps.clinic.setup_views import InitialSetupView, SetupStatusView
from dr_saadat.apps.core.api.health import LiveHealthView, ReadyHealthView
from dr_saadat.apps.core.api.metrics import metrics_view

urlpatterns = [
    path("api/v1/clinic/backup-status/", BackupStatusView.as_view(), name="backup-status"),
    path("api/v1/clinic/profile/", ClinicProfileView.as_view(), name="clinic-profile"),
    path("api/v1/setup/status/", SetupStatusView.as_view(), name="setup-status"),
    path("api/v1/setup/initialize/", InitialSetupView.as_view(), name="setup-initialize"),
    path("api/v1/license/status/", license_status, name="license-status"),
    path("api/v1/license/activate/", activate_license, name="license-activate"),
    path("api/v1/health/live/", LiveHealthView.as_view(), name="health-live"),
    path("api/v1/health/ready/", ReadyHealthView.as_view(), name="health-ready"),
    path("api/v1/metrics/", metrics_view, name="operational-metrics"),
    path("api/v1/auth/", include("dr_saadat.apps.identity.api.urls")),
    path(
        "api/v1/admin/identity/",
        include("dr_saadat.apps.identity.api.management_urls"),
    ),
    path("api/v1/admin/audit/", include("dr_saadat.apps.audit.api.urls")),
    path("api/v1/patients/", include("dr_saadat.apps.patients.api.urls")),
    path("api/v1/organizations/", include("dr_saadat.apps.organizations.api.urls")),
    path("api/v1/doctors/", include("dr_saadat.apps.workforce.api.urls")),
    path("api/v1/staff/", include("dr_saadat.apps.workforce.api.staff_urls")),
    path("api/v1/appointments/", include("dr_saadat.apps.appointments.api.urls")),
    path("api/v1/treatments/", include("dr_saadat.apps.treatments.api.urls")),
    path("api/v1/insurance/", include("dr_saadat.apps.insurance.api.urls")),
    path("api/v1/finance/", include("dr_saadat.apps.finance.api.urls")),
    path("api/v1/inventory/", include("dr_saadat.apps.inventory.api.urls")),
    path("api/v1/workdays/", include("dr_saadat.apps.workdays.api.urls")),
    path(
        "api/schema/", SpectacularAPIView.as_view(permission_classes=[AllowAny]), name="api-schema"
    ),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="api-schema", permission_classes=[AllowAny]),
        name="api-docs",
    ),
]
