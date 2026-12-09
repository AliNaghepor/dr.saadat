"""Fail-closed Host license gate independent of renderer and user permissions."""

from collections.abc import Callable

from django.db import DatabaseError
from django.http import HttpRequest, HttpResponseBase, JsonResponse

from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.license_host import check_host_license

PUBLIC_DIAGNOSTICS = frozenset({
    "/api/v1/health/live/",
    "/api/v1/health/ready/",
    "/api/v1/license/status/",
    "/api/v1/auth/csrf/",
})


def license_response(reason: str, *, status: int = 403) -> JsonResponse:
    response = JsonResponse(
        {
            "error": {
                "code": "LICENSE_UNAVAILABLE" if status == 503 else "LICENSE_REQUIRED",
                "message": "مجوز معتبر نرم‌افزار در دسترس نیست.",
                "details": [
                    {"field": None, "code": reason, "message": "وضعیت مجوز را بررسی کنید."}
                ],
            }
        },
        status=status,
    )
    response["Cache-Control"] = "no-store"
    return response


class LicenseGateMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        # Exact safe diagnostic paths only. No prefix, query, header, role or
        # renderer flag can exempt a protected route.
        if request.method in {"GET", "HEAD"} and request.path_info in PUBLIC_DIAGNOSTICS:
            return self.get_response(request)
        if request.method == "POST" and request.path_info == "/api/v1/license/activate/":
            return self.get_response(request)
        try:
            check_host_license()
        except LicenseArtifactError as exc:
            reason = str(exc)
            status = 503 if reason == "host_license_configuration_unavailable" else 403
            return license_response(reason, status=status)
        except DatabaseError:
            return license_response("license_storage_unavailable", status=503)
        return self.get_response(request)
