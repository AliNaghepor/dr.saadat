import json
from itertools import islice
from typing import Any
from uuid import UUID

from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpRequest

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.clinic.application.references import current_clinic_id

_REDACTED = "[REDACTED]"
_MAX_SNAPSHOT_DEPTH = 8
_MAX_COLLECTION_ITEMS = 100
_MAX_STRING_LENGTH = 500
_SENSITIVE_KEYS = {
    "access_token",
    "address",
    "allergy",
    "api_key",
    "authorization",
    "birth_date",
    "card_number",
    "clinical_note",
    "cookie",
    "csrf_token",
    "date_of_birth",
    "diagnosis",
    "display_name",
    "document",
    "document_content",
    "email",
    "file",
    "file_content",
    "first_name",
    "full_name",
    "image",
    "insurance_number",
    "last_name",
    "medical_history",
    "medical_record_number",
    "medication",
    "medication_details",
    "medications",
    "dosage",
    "dose",
    "prescription",
    "prescriptions",
    "mobile",
    "mobile_number",
    "national_code",
    "national_id",
    "new_password",
    "note",
    "notes",
    "password",
    "patient",
    "patient_display_name",
    "patient_id",
    "patient_identifier",
    "patient_name",
    "phone",
    "phone_number",
    "private_key",
    "raw_password",
    "refresh_token",
    "secret",
    "session_key",
    "token",
}


def _sanitize_value(value: Any, *, key: str = "", depth: int = 0) -> Any:
    """Bound and redact snapshots before they become durable audit data."""
    normalized_key = key.strip().lower().replace("-", "_").replace(" ", "_")
    if normalized_key in _SENSITIVE_KEYS:
        return _REDACTED
    if depth > _MAX_SNAPSHOT_DEPTH:
        return "[TRUNCATED]"
    if isinstance(value, dict):
        return {
            str(child_key)[:100]: _sanitize_value(
                child_value,
                key=str(child_key),
                depth=depth + 1,
            )
            for child_key, child_value in islice(value.items(), _MAX_COLLECTION_ITEMS)
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item, depth=depth + 1) for item in value[:_MAX_COLLECTION_ITEMS]]
    if isinstance(value, str):
        return value[:_MAX_STRING_LENGTH]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)[:_MAX_STRING_LENGTH]


def _json_compatible(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalize and sanitize values before persisting a JSON audit snapshot."""
    if data is None:
        return None
    sanitized = _sanitize_value(data)
    return json.loads(json.dumps(sanitized, cls=DjangoJSONEncoder))


def _request_id(request: HttpRequest | None) -> str:
    if request is None:
        return ""
    candidate = str(getattr(request, "request_id", "") or request.META.get("HTTP_X_REQUEST_ID", ""))
    try:
        parsed = UUID(candidate)
    except ValueError, TypeError, AttributeError:
        return ""
    if parsed.version != 4 or str(parsed) != candidate.lower():
        return ""
    return str(parsed)


def record_event(
    *,
    action: str,
    module: str,
    actor: Any = None,
    clinic_id: str = "",
    object_type: str = "",
    object_id: str = "",
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
    description: str = "",
    outcome: str = AuditEvent.Outcome.SUCCESS,
    request: HttpRequest | None = None,
) -> AuditEvent:
    """Persist a structured, scoped audit event without copying secrets or PHI."""
    resolved_clinic_id = clinic_id or current_clinic_id()
    if request is not None and not resolved_clinic_id:
        resolved_clinic_id = str(getattr(request, "clinic_id", "") or "")

    return AuditEvent.objects.create(
        actor=actor,
        clinic_id=resolved_clinic_id[:64],
        action=action,
        module=module,
        object_type=object_type,
        object_id=object_id,
        before_data=_json_compatible(before_data),
        after_data=_json_compatible(after_data),
        description=description[:500],
        outcome=outcome,
        request_id=_request_id(request),
    )
