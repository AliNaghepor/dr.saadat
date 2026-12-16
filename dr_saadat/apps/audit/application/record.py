import json
from typing import Any

from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.http import HttpRequest

from dr_saadat.apps.audit.models import AuditEvent, AuditTrackingSequence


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
    tracking_prefix: str | None = None,
) -> AuditEvent:
    """Persist a structured audit event without copying request bodies or secrets."""
    request_id = ""
    if request is not None:
        request_id = str(
            getattr(request, "request_id", "") or request.META.get("HTTP_X_REQUEST_ID", "")
        )[:64]

    data = dict(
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

    if tracking_prefix is None:
        return AuditEvent.objects.create(**data)
    if tracking_prefix not in {"PAT", "TRT", "LAB", "DSC", "APT", "DOC", "INS"}:
        raise ValueError("Unsupported operation tracking prefix.")
    with transaction.atomic():
        sequence, _ = AuditTrackingSequence.objects.select_for_update().get_or_create(
            prefix=tracking_prefix
        )
        sequence.last_number += 1
        sequence.save(update_fields=["last_number"])
        return AuditEvent.objects.create(
            **data, tracking_code=f"{tracking_prefix}-{sequence.last_number}"
        )
