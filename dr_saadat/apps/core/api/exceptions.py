"""Stable, sanitized error responses for the public HTTP API."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import InterfaceError, OperationalError
from rest_framework import exceptions
from rest_framework.exceptions import ErrorDetail
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.views import exception_handler as drf_exception_handler

from dr_saadat.apps.core.api.request_context import get_current_request_id

logger = logging.getLogger(__name__)


_ERROR_MESSAGES = {
    "VALIDATION_ERROR": "Request validation failed.",
    "REQUEST_PARSE_ERROR": "The request body could not be parsed.",
    "AUTHENTICATION_REQUIRED": "Authentication is required.",
    "AUTHENTICATION_FAILED": "Authentication failed.",
    "PERMISSION_DENIED": "You do not have permission to perform this action.",
    "RESOURCE_NOT_FOUND": "The requested resource was not found.",
    "METHOD_NOT_ALLOWED": "This HTTP method is not allowed for this resource.",
    "NOT_ACCEPTABLE": "The requested response format is not supported.",
    "CONFLICT": "The request conflicts with the current resource state.",
    "UNSUPPORTED_MEDIA_TYPE": "The request media type is not supported.",
    "RATE_LIMITED": "Too many requests. Try again later.",
    "SERVICE_UNAVAILABLE": "The service is temporarily unavailable.",
    "INTERNAL_ERROR": "An unexpected server error occurred.",
    "REQUEST_ERROR": "The request could not be processed.",
}


# Explicitly reviewed domain denials. Never disclose arbitrary exception
# detail, permission values, account existence or submitted credentials.
_PUBLIC_PERMISSION_REASONS = {
    "delegation_scope": "نمی‌توانید دسترسی‌ای را واگذار کنید که خودتان ندارید.",
    "system_account": "مدیریت حساب سیستمی از داخل مطب مجاز نیست.",
    "target_scope": "مدیریت این حساب در محدوده مجوزهای شما نیست.",
    "own_roles": "تغییر نقش حساب خودتان مجاز نیست.",
    "own_password_reset": "برای حساب خود از تغییر رمز عبور استفاده کنید.",
    "protected_manager_role": "نقش پایه مدیر مطب از این مسیر قابل تغییر نیست.",
    "own_role_policy": "تغییر دسترسی نقش متصل به حساب خودتان مجاز نیست.",
    "last_manager": "حداقل یک مدیر فعال باید باقی بماند.",
    "administration_access_changed": "دسترسی شما تغییر کرده است. دوباره وارد شوید.",
}

_PUBLIC_CONFLICT_REASONS = {
    "tariff_version_status_changed": "وضعیت نسخه تغییر کرده است. فهرست را تازه کنید و دوباره تأیید کنید.",
    "tariff_version_inactive_insurer": "بیمه‌گر غیرفعال است.",
    "tariff_version_active_conflict": "این بیمه‌گر نسخهٔ فعال دیگری دارد. ابتدا همان نسخه را جداگانه غیرفعال کنید.",
    "appointment_official_holiday": "این تاریخ تعطیل رسمی است. روز دیگری انتخاب کنید.",
    "appointment_crosses_midnight": "پایان نوبت به روز بعد می‌افتد. ساعت یا مدت را تغییر دهید.",
    "appointment_doctor_slot_taken": "پزشک در این بازه نوبت دیگری دارد. ساعت دیگری انتخاب کنید.",
    "appointment_patient_slot_taken": "بیمار در این تاریخ و ساعت نوبت دیگری دارد.",
    "appointment_workday_closed": "روز کاری بسته است. تاریخ دیگری انتخاب کنید یا از مدیر بخواهید روز را باز کند.",
}


class Conflict(exceptions.APIException):
    """Raise when a command conflicts with the current resource state."""

    status_code = 409
    default_detail = "The request conflicts with the current resource state."
    default_code = "conflict"


class ServiceUnavailable(exceptions.APIException):
    """Raise when the API cannot currently serve a request."""

    status_code = 503
    default_detail = "The service is temporarily unavailable."
    default_code = "service_unavailable"


def _flatten_validation_errors(
    detail: Any,
    *,
    field: str = "",
) -> list[dict[str, str | None]]:
    errors: list[dict[str, str | None]] = []

    if isinstance(detail, Mapping):
        for key, value in detail.items():
            if str(key) == api_settings.NON_FIELD_ERRORS_KEY:
                nested_field = field
            else:
                nested_field = f"{field}.{key}" if field else str(key)
            errors.extend(_flatten_validation_errors(value, field=nested_field))
        return errors

    if isinstance(detail, (list, tuple)):
        for index, value in enumerate(detail):
            if isinstance(value, (Mapping, list, tuple)):
                nested_field = f"{field}[{index}]" if field else f"[{index}]"
            else:
                nested_field = field
            errors.extend(_flatten_validation_errors(value, field=nested_field))
        return errors

    message = str(detail)
    code = detail.code if isinstance(detail, ErrorDetail) else "invalid"
    errors.append({"field": field or None, "code": str(code), "message": message})
    return errors


def _error_code(exc: Exception, status_code: int) -> str:
    if isinstance(exc, exceptions.ValidationError):
        return "VALIDATION_ERROR"
    if isinstance(exc, exceptions.ParseError):
        return "REQUEST_PARSE_ERROR"
    if isinstance(exc, exceptions.NotAuthenticated):
        return "AUTHENTICATION_REQUIRED"
    if isinstance(exc, exceptions.AuthenticationFailed):
        return "AUTHENTICATION_FAILED"
    if isinstance(exc, exceptions.PermissionDenied):
        return "PERMISSION_DENIED"
    if isinstance(exc, exceptions.NotFound):
        return "RESOURCE_NOT_FOUND"
    if isinstance(exc, exceptions.MethodNotAllowed):
        return "METHOD_NOT_ALLOWED"
    if isinstance(exc, exceptions.NotAcceptable):
        return "NOT_ACCEPTABLE"
    if isinstance(exc, exceptions.UnsupportedMediaType):
        return "UNSUPPORTED_MEDIA_TYPE"
    if isinstance(exc, exceptions.Throttled):
        return "RATE_LIMITED"
    return {
        400: "REQUEST_ERROR",
        401: "AUTHENTICATION_FAILED",
        403: "PERMISSION_DENIED",
        404: "RESOURCE_NOT_FOUND",
        405: "METHOD_NOT_ALLOWED",
        406: "NOT_ACCEPTABLE",
        409: "CONFLICT",
        415: "UNSUPPORTED_MEDIA_TYPE",
        429: "RATE_LIMITED",
        503: "SERVICE_UNAVAILABLE",
    }.get(status_code, "INTERNAL_ERROR" if status_code >= 500 else "REQUEST_ERROR")


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response:
    """Return one stable error envelope and never expose unexpected exception text."""

    normalized_exc = exc
    if isinstance(exc, (InterfaceError, OperationalError)):
        request_id = get_current_request_id() or "unavailable"
        logger.error(
            "Database operation unavailable exception_type=%s request_id=%s",
            type(exc).__name__,
            request_id,
        )
        normalized_exc = ServiceUnavailable()
    elif isinstance(exc, DjangoValidationError):
        detail = exc.message_dict if hasattr(exc, "message_dict") else exc.messages
        normalized_exc = exceptions.ValidationError(detail)

    response = drf_exception_handler(normalized_exc, context)
    if response is not None and isinstance(
        normalized_exc, (exceptions.NotAuthenticated, exceptions.AuthenticationFailed)
    ):
        response.status_code = 401
    status_code = response.status_code if response is not None else 500
    code = _error_code(normalized_exc, status_code)
    details = (
        _flatten_validation_errors(response.data)
        if response is not None and isinstance(normalized_exc, exceptions.ValidationError)
        else []
    )

    if isinstance(normalized_exc, exceptions.PermissionDenied):
        reason = getattr(normalized_exc.detail, "code", None)
        if isinstance(reason, str) and reason in _PUBLIC_PERMISSION_REASONS:
            details = [
                {"field": None, "code": reason, "message": _PUBLIC_PERMISSION_REASONS[reason]}
            ]

    if isinstance(normalized_exc, Conflict):
        reason = getattr(normalized_exc.detail, "code", None)
        if isinstance(reason, str) and reason in _PUBLIC_CONFLICT_REASONS:
            details = [{"field": None, "code": reason, "message": _PUBLIC_CONFLICT_REASONS[reason]}]
            logger.info("Public booking conflict reason=%s", reason)

    if isinstance(normalized_exc, exceptions.APIException) and status_code == 503:
        reason = getattr(normalized_exc.detail, "code", None)
        if reason == "calendar_signing_key_unconfigured":
            details = [
                {
                    "field": None,
                    "code": reason,
                    "message": "کلید عمومی مورد اعتماد بسته تقویم روی سرور تنظیم نشده است.",
                }
            ]

    payload = {
        "error": {
            "code": code,
            "message": _ERROR_MESSAGES[code],
            "details": details,
        }
    }

    if response is None:
        request_id = get_current_request_id() or "unavailable"
        # Exception messages may contain credentials, connection strings, or patient data.
        # Keep the diagnostic identifiers but do not serialize exception text or traceback.
        logger.error(
            "Unhandled API exception type=%s request_id=%s",
            type(exc).__name__,
            request_id,
            exc_info=False,
        )
        return Response(payload, status=status_code)

    response.data = payload
    return response
