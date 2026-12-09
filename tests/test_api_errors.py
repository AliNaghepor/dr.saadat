import pytest
from django.conf import settings
from django.core.exceptions import (
    PermissionDenied as DjangoPermissionDenied,
)
from django.core.exceptions import (
    ValidationError as DjangoValidationError,
)
from django.db import InterfaceError, OperationalError
from django.http import Http404
from rest_framework import exceptions
from rest_framework.exceptions import ErrorDetail

from dr_saadat.apps.core.api.exceptions import (
    Conflict,
    ServiceUnavailable,
    api_exception_handler,
)
from dr_saadat.apps.core.api.request_context import (
    reset_current_request_id,
    set_current_request_id,
)


def test_validation_error_uses_stable_envelope_and_preserves_codes() -> None:
    exc = exceptions.ValidationError(
        {
            "phone_number": [
                ErrorDetail("Enter a valid phone number.", code="invalid"),
                ErrorDetail("This field is required.", code="required"),
            ],
            "profile": {
                "name": [ErrorDetail("This field is required.", code="required")],
            },
            "items": [
                {"amount": [ErrorDetail("A valid number is required.", code="invalid")]},
            ],
            "non_field_errors": [ErrorDetail("The request is inconsistent.", code="invalid")],
        }
    )

    response = api_exception_handler(exc, {})

    assert response.status_code == 400
    assert response.data == {
        "error": {
            "code": "VALIDATION_ERROR",
            "message": "Request validation failed.",
            "details": [
                {
                    "field": "phone_number",
                    "code": "invalid",
                    "message": "Enter a valid phone number.",
                },
                {
                    "field": "phone_number",
                    "code": "required",
                    "message": "This field is required.",
                },
                {
                    "field": "profile.name",
                    "code": "required",
                    "message": "This field is required.",
                },
                {
                    "field": "items[0].amount",
                    "code": "invalid",
                    "message": "A valid number is required.",
                },
                {
                    "field": None,
                    "code": "invalid",
                    "message": "The request is inconsistent.",
                },
            ],
        }
    }


@pytest.mark.parametrize(
    ("exc", "status_code", "error_code"),
    [
        (exceptions.NotAuthenticated(), 401, "AUTHENTICATION_REQUIRED"),
        (exceptions.AuthenticationFailed(), 401, "AUTHENTICATION_FAILED"),
        (exceptions.PermissionDenied(), 403, "PERMISSION_DENIED"),
        (exceptions.NotFound(), 404, "RESOURCE_NOT_FOUND"),
        (exceptions.ParseError(), 400, "REQUEST_PARSE_ERROR"),
        (exceptions.MethodNotAllowed("POST"), 405, "METHOD_NOT_ALLOWED"),
        (exceptions.NotAcceptable(), 406, "NOT_ACCEPTABLE"),
        (Conflict(), 409, "CONFLICT"),
        (exceptions.UnsupportedMediaType("text/plain"), 415, "UNSUPPORTED_MEDIA_TYPE"),
        (exceptions.Throttled(), 429, "RATE_LIMITED"),
        (ServiceUnavailable(), 503, "SERVICE_UNAVAILABLE"),
        (Http404(), 404, "RESOURCE_NOT_FOUND"),
        (DjangoPermissionDenied(), 403, "PERMISSION_DENIED"),
    ],
)
def test_known_exceptions_map_to_stable_codes(
    exc: Exception,
    status_code: int,
    error_code: str,
) -> None:
    response = api_exception_handler(exc, {})

    assert response.status_code == status_code
    assert response.data["error"]["code"] == error_code
    assert response.data["error"]["details"] == []


def test_django_validation_error_is_normalized() -> None:
    exc = DjangoValidationError({"national_code": ["Invalid national code."]})

    response = api_exception_handler(exc, {})

    assert response.status_code == 400
    assert response.data["error"]["code"] == "VALIDATION_ERROR"
    assert response.data["error"]["details"] == [
        {"field": "national_code", "code": "invalid", "message": "Invalid national code."}
    ]


def test_unexpected_exception_is_sanitized(caplog: pytest.LogCaptureFixture) -> None:
    secret_detail = "postgres://private-user:private-password@db.internal/clinic"
    request_id = "d1f6b6c4-a812-4d37-b109-4d4a0b0e9a1f"
    token = set_current_request_id(request_id)
    try:
        try:
            raise RuntimeError(secret_detail)
        except RuntimeError as exc:
            response = api_exception_handler(exc, {})
    finally:
        reset_current_request_id(token)

    assert response.status_code == 500
    assert response.data == {
        "error": {
            "code": "INTERNAL_ERROR",
            "message": "An unexpected server error occurred.",
            "details": [],
        }
    }
    assert secret_detail not in str(response.data)
    assert "RuntimeError" in caplog.text
    assert request_id in caplog.text
    assert secret_detail not in caplog.text


def test_shared_exception_handler_is_configured() -> None:
    assert (
        settings.REST_FRAMEWORK["EXCEPTION_HANDLER"]
        == "dr_saadat.apps.core.api.exceptions.api_exception_handler"
    )


@pytest.mark.parametrize("exc_type", [OperationalError, InterfaceError])
def test_database_unavailability_is_sanitized_without_logging_connection_details(
    exc_type: type[Exception],
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_detail = "postgres://private-user:private-password@db.internal/clinic"
    response = api_exception_handler(exc_type(secret_detail), {})

    assert response.status_code == 503
    assert response.data == {
        "error": {
            "code": "SERVICE_UNAVAILABLE",
            "message": "The service is temporarily unavailable.",
            "details": [],
        }
    }
    assert secret_detail not in str(response.data)
    assert secret_detail not in caplog.text


def test_rate_limit_response_preserves_retry_after_header() -> None:
    response = api_exception_handler(exceptions.Throttled(wait=37), {})

    assert response.status_code == 429
    assert response["Retry-After"] == "37"
    assert response.data["error"]["code"] == "RATE_LIMITED"
