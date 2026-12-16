"""Transactional Idempotency-Key support for DRF command endpoints."""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Callable
from functools import wraps
from typing import Any

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, NotAuthenticated, ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from dr_saadat.apps.core.models import IdempotencyRecord

_KEY_PATTERN = re.compile(r"^[ -~]{1,128}$")


class IdempotencyConflict(APIException):
    status_code = 409
    default_code = "idempotency_conflict"
    default_detail = (
        "The Idempotency-Key was already used for a different request or is still processing."
    )


def _request_digest(request: Request) -> str:
    try:
        canonical = json.dumps(
            request.data,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            default=str,
        )
    except (TypeError, ValueError) as exc:
        raise ValidationError("The request body cannot be canonicalized for idempotency.") from exc
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def idempotent_command(
    command: str,
) -> Callable[[Callable[..., Response]], Callable[..., Response]]:
    """Replay successful JSON responses; keep reservation and business writes atomic.

    The header is opt-in during the compatibility rollout. Once all supported
    clients send it, individual endpoints can make it mandatory without changing
    the persistence or replay contract.
    """

    if not command or len(command) > 127:
        raise ValueError("command must contain 1 to 127 characters")

    def decorate(handler: Callable[..., Response]) -> Callable[..., Response]:
        @wraps(handler)
        def wrapped(view: Any, request: Request, *args: Any, **kwargs: Any) -> Response:
            raw_key = request.headers.get("Idempotency-Key")
            if raw_key is None:
                return handler(view, request, *args, **kwargs)

            key = raw_key.strip()
            if not _KEY_PATTERN.fullmatch(key):
                raise ValidationError(
                    {"Idempotency-Key": "Use 1 to 128 printable ASCII characters."}
                )
            user_id = request.user.pk
            if user_id is None:
                raise NotAuthenticated()
            method = request.method
            if method is None:
                raise APIException("The HTTP method is required for idempotent commands.")
            digest = _request_digest(request)
            route_scope = json.dumps(kwargs, sort_keys=True, separators=(",", ":"), default=str)
            route_digest = hashlib.sha256(route_scope.encode("utf-8")).hexdigest()[:32]
            scoped_command = f"{command}:{route_digest}"

            with transaction.atomic():
                record, created = IdempotencyRecord.objects.get_or_create(
                    user_id=user_id,
                    method=method.upper(),
                    command=scoped_command,
                    key=key,
                    defaults={"request_digest": digest},
                )
                if not created:
                    if record.request_digest != digest:
                        raise IdempotencyConflict()
                    if record.completed_at is None or record.response_status is None:
                        raise IdempotencyConflict()
                    replay = Response(record.response_body, status=record.response_status)
                    replay["Idempotency-Replayed"] = "true"
                    return replay

                response = handler(view, request, *args, **kwargs)
                if not isinstance(response, Response) or getattr(response, "streaming", False):
                    raise APIException(
                        "Idempotency is supported only for non-streaming JSON responses."
                    )
                if response.status_code >= 400:
                    record.delete()
                    return response
                try:
                    # Force serializer evaluation while the command transaction is open.
                    body = json.loads(json.dumps(response.data, ensure_ascii=False, default=str))
                except (AttributeError, TypeError, ValueError) as exc:
                    raise APIException("The command response cannot be stored for replay.") from exc

                record.response_status = response.status_code
                record.response_body = body
                record.completed_at = timezone.now()
                record.save(update_fields=("response_status", "response_body", "completed_at"))
                response["Idempotency-Replayed"] = "false"
                return response

        return wrapped

    return decorate
