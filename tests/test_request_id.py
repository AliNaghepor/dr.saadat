from uuid import UUID, uuid4

import pytest
from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.test import RequestFactory
from rest_framework.test import APIClient

from dr_saadat.apps.core.api.middleware import (
    REQUEST_ID_HEADER,
    RequestIDMiddleware,
)
from dr_saadat.apps.core.api.request_context import get_current_request_id


def _empty_response(_request: HttpRequest) -> HttpResponse:
    return HttpResponse()


def test_middleware_generates_uuid4_and_exposes_request_context() -> None:
    request = RequestFactory().get("/")
    observed_request_ids: list[str] = []

    def get_response(inner_request: HttpRequest) -> HttpResponse:
        request_id = getattr(inner_request, "request_id")
        assert isinstance(request_id, str)
        observed_request_ids.append(request_id)
        assert get_current_request_id() == request_id
        return HttpResponse("ok")

    response = RequestIDMiddleware(get_response)(request)
    request_id = observed_request_ids[0]

    assert UUID(request_id).version == 4
    assert response.headers[REQUEST_ID_HEADER] == request_id
    assert get_current_request_id() is None


def test_middleware_preserves_valid_incoming_uuid4() -> None:
    incoming_request_id = str(uuid4())
    request = RequestFactory().get("/", HTTP_X_REQUEST_ID=incoming_request_id)

    response = RequestIDMiddleware(_empty_response)(request)

    assert response.headers[REQUEST_ID_HEADER] == incoming_request_id


@pytest.mark.parametrize(
    "incoming_request_id",
    ["not-a-valid-request-id", "a" * 256, "1" * 36],
)
def test_middleware_replaces_invalid_incoming_request_id(
    incoming_request_id: str,
) -> None:
    request = RequestFactory().get("/", HTTP_X_REQUEST_ID=incoming_request_id)

    response = RequestIDMiddleware(_empty_response)(request)
    response_request_id = response.headers[REQUEST_ID_HEADER]

    assert response_request_id != incoming_request_id
    assert UUID(response_request_id).version == 4


def test_middleware_generates_a_new_id_for_each_request() -> None:
    middleware = RequestIDMiddleware(_empty_response)

    first_response = middleware(RequestFactory().get("/"))
    second_response = middleware(RequestFactory().get("/"))

    assert first_response.headers[REQUEST_ID_HEADER] != second_response.headers[REQUEST_ID_HEADER]


def test_middleware_resets_context_when_downstream_raises() -> None:
    def raise_error(_request: HttpRequest) -> HttpResponse:
        raise RuntimeError("downstream failure")

    middleware = RequestIDMiddleware(raise_error)

    with pytest.raises(RuntimeError, match="downstream failure"):
        middleware(RequestFactory().get("/"))

    assert get_current_request_id() is None


def test_successful_api_response_includes_request_id_header() -> None:
    response = APIClient().get("/api/v1/health/live/")

    request_id = response.headers[REQUEST_ID_HEADER]
    assert UUID(request_id).version == 4


def test_django_not_found_response_includes_request_id_header() -> None:
    response = APIClient().get("/api/v1/route-that-does-not-exist/")

    assert response.status_code == 404
    assert UUID(response.headers[REQUEST_ID_HEADER]).version == 4


def test_request_id_middleware_is_outermost() -> None:
    assert settings.MIDDLEWARE[0] == (
        "dr_saadat.apps.core.api.middleware.RequestIDMiddleware"
    )
