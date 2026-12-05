"""Fail-closed request gate for deployments that enable offline licensing."""

from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponseBase, JsonResponse

from dr_saadat.apps.licensing.service import get_license_status


GetResponse = Callable[[HttpRequest], HttpResponseBase]


class LicenseGateMiddleware:
    """Allow only liveness and licensing recovery routes while unlicensed."""

    def __init__(self, get_response: GetResponse) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        if not getattr(settings, "LICENSE_ENFORCEMENT_ENABLED", False):
            return self.get_response(request)

        path = request.path_info
        if path == "/api/v1/health/live/" or path.startswith("/api/v1/license/"):
            return self.get_response(request)

        try:
            license_status = get_license_status()
        except Exception:
            license_status = {"status": "unavailable", "licensed": False}

        if license_status.get("licensed") is True and license_status.get("status") == "active":
            return self.get_response(request)

        unavailable = license_status.get("status") == "unavailable"
        response = JsonResponse(
            {
                "error": {
                    "code": "LICENSE_SERVICE_UNAVAILABLE" if unavailable else "LICENSE_REQUIRED",
                    "message": (
                        "The local license service is temporarily unavailable."
                        if unavailable
                        else "A valid license is required to use this installation."
                    ),
                    "status": license_status.get("status", "invalid"),
                }
            },
            status=503 if unavailable else 423,
        )
        response["Cache-Control"] = "no-store"
        return response
