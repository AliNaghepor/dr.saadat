"""Pre-login licensing endpoints; activation requires explicit Host authorization."""

import base64
import hmac
import logging
import math
import os

from django.core.exceptions import RequestDataTooBig
from django.db import DatabaseError
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST, require_safe

from dr_saadat.apps.clinic.license_artifact import MAX_ARTIFACT_BYTES, LicenseArtifactError
from dr_saadat.apps.clinic.license_host import check_host_license
from dr_saadat.apps.clinic.license_middleware import license_response
from dr_saadat.apps.clinic.models import Installation

logger = logging.getLogger(__name__)


@require_safe
def license_status(request: HttpRequest) -> JsonResponse:
    try:
        installation = Installation.objects.first()
        payload: dict[str, object]
        if installation is None:
            payload = {"licensed": False, "reason": "installation_missing"}
        else:
            payload = {
                "licensed": False,
                "installation_id": str(installation.installation_id),
                "reason": "activation_required",
            }
            try:
                verified = check_host_license(allow_expired_for_read_only=True)
            except LicenseArtifactError as exc:
                payload["reason"] = str(exc)
            else:
                payload["licensed"] = not verified.read_only
                payload["read_only"] = verified.read_only
                payload["reason"] = "offline_window_expired" if verified.read_only else "valid"
                payload["license_offline_valid_until"] = verified.offline_valid_until.isoformat()
                if verified.revocation_valid_until is not None:
                    payload["revocation_valid_until"] = verified.revocation_valid_until.isoformat()
                if verified.access_valid_until is not None and verified.observed_at is not None:
                    payload["authorization_valid_until"] = verified.access_valid_until.isoformat()
                    payload["days_remaining"] = max(
                        0,
                        math.ceil(
                            (verified.access_valid_until - verified.observed_at).total_seconds()
                            / 86400
                        ),
                    )
        response = JsonResponse(payload)
    except DatabaseError:
        response = JsonResponse(
            {"licensed": False, "reason": "license_storage_unavailable"}, status=503
        )
    response["Cache-Control"] = "no-store"
    return response


def _activation_key(value: str) -> bytes:
    if len(value) != 44:
        raise ValueError("invalid activation authorization")
    decoded = base64.b64decode(value, validate=True)
    if len(decoded) != 32 or base64.b64encode(decoded).decode("ascii") != value:
        raise ValueError("invalid activation authorization")
    return decoded


@require_POST
@csrf_protect
def activate_license(request: HttpRequest) -> JsonResponse:
    # Do not infer local privilege from REMOTE_ADDR: a reverse proxy could make
    # a remote client appear local. Require separate high-entropy Host authority.
    try:
        expected = _activation_key(os.environ.get("DR_LICENSE_ACTIVATION_TOKEN", ""))
    except ValueError:
        return license_response("activation_authority_unavailable", status=503)
    try:
        supplied = _activation_key(request.headers.get("X-DR-Activation-Token", ""))
    except ValueError:
        return license_response("activation_authorization_required")
    if not hmac.compare_digest(expected, supplied):
        return license_response("activation_authorization_required")

    if request.content_type != "application/json":
        return license_response("invalid_artifact_type")
    try:
        length = int(request.META.get("CONTENT_LENGTH") or "0")
        if not 0 < length <= MAX_ARTIFACT_BYTES:
            return license_response("invalid_artifact_size")
        artifact = request.body
        if len(artifact) != length:
            return license_response("invalid_artifact_size")
        verified = check_host_license(artifact)
    except (ValueError, RequestDataTooBig) as exc:
        reason = str(exc) if isinstance(exc, LicenseArtifactError) else "invalid_artifact"
        logger.warning("License activation rejected reason=%s", reason)
        return license_response(
            reason, status=503 if reason == "host_license_configuration_unavailable" else 403
        )
    except DatabaseError:
        return license_response("license_storage_unavailable", status=503)

    logger.info("Signed license accepted license_id=%s", verified.license_id)
    response = JsonResponse({"licensed": True, "reason": "valid"})
    response["Cache-Control"] = "no-store"
    return response
