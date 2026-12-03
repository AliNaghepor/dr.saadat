import json
from typing import Any

from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpRequest

from dr_saadat.apps.audit.models import AuditEvent


def _json_compatible(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Normalize common Python values before persisting a JSON audit snapshot."""
    if data is None:
        return None
    return json.loads(json.dumps(data, cls=DjangoJSONEncoder))


def record_event(
    *,
    action: str,
    module: str,
    actor: Any = None,
    object_type: str = "",
    object_id: str = "",
    before_data: dict[str, Any] | None = None,
    after_data: dict[str, Any] | None = None,
    description: str = "",
    outcome: str = AuditEvent.Outcome.SUCCESS,
    request: HttpRequest | None = None,
) -> AuditEvent:
    """Persist a structured audit event without copying request bodies or secrets."""
    request_id = ""
    if request is not None:
        request_id = str(
            getattr(request, "request_id", "") or request.META.get("HTTP_X_REQUEST_ID", "")
        )[:64]

    return AuditEvent.objects.create(
        actor=actor,
        action=action,
        module=module,
        object_type=object_type,
        object_id=object_id,
        before_data=_json_compatible(before_data),
        after_data=_json_compatible(after_data),
        description=description,
        outcome=outcome,
        request_id=request_id,
    )
