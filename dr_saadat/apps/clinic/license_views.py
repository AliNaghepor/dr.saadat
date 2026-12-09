"""Non-sensitive license status for pre-login clients."""

from django.db import DatabaseError
from django.http import HttpRequest, JsonResponse
from django.views.decorators.http import require_safe

from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.license_host import check_host_license
from dr_saadat.apps.clinic.models import Installation


@require_safe
def license_status(request: HttpRequest) -> JsonResponse:
    try:
        installation = Installation.objects.first()
        if installation is None:
            payload = {"licensed": False, "reason": "installation_missing"}
        else:
            payload = {
                "licensed": False,
                "installation_id": str(installation.installation_id),
                "reason": "activation_required",
            }
            try:
                check_host_license()
            except LicenseArtifactError as exc:
                payload["reason"] = str(exc)
            else:
                payload["licensed"] = True
                payload["reason"] = "valid"
        response = JsonResponse(payload)
    except DatabaseError:
        response = JsonResponse(
            {"licensed": False, "reason": "license_storage_unavailable"}, status=503
        )
    response["Cache-Control"] = "no-store"
    return response
