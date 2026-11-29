"""Root URL configuration."""

from django.urls import path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.permissions import AllowAny

from dr_saadat.apps.core.api.health import LiveHealthView, ReadyHealthView

urlpatterns = [
    path("api/v1/health/live/", LiveHealthView.as_view(), name="health-live"),
    path("api/v1/health/ready/", ReadyHealthView.as_view(), name="health-ready"),
    path(
        "api/schema/", SpectacularAPIView.as_view(permission_classes=[AllowAny]), name="api-schema"
    ),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="api-schema", permission_classes=[AllowAny]),
        name="api-docs",
    ),
]
