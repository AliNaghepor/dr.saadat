from types import SimpleNamespace

import pytest

from django.contrib.auth import get_user_model
from django.test import RequestFactory
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request

from dr_saadat.apps.core.api.filters import (
    AllowlistedFilterBackend,
    AllowlistedOrderingFilter,
)
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination


def _request(path: str) -> Request:
    return Request(RequestFactory().get(path))


def test_filter_backend_applies_only_declared_exact_filters() -> None:
    queryset = get_user_model().objects.all()
    view = SimpleNamespace(filter_fields={"username": "username"})

    result = AllowlistedFilterBackend().filter_queryset(
        _request("/users/?username=clinic"),
        queryset,
        view,
    )

    assert "clinic" in str(result.query)


def test_filter_backend_rejects_unknown_and_repeated_parameters() -> None:
    backend = AllowlistedFilterBackend()
    queryset = get_user_model().objects.none()
    view = SimpleNamespace(filter_fields={"username": "username"})

    with pytest.raises(ValidationError, match="Unsupported query parameter"):
        backend.filter_queryset(_request("/users/?is_staff=true"), queryset, view)

    with pytest.raises(ValidationError, match="supplied once"):
        backend.filter_queryset(_request("/users/?username=a&username=b"), queryset, view)


def test_ordering_backend_validates_fields_and_appends_primary_key() -> None:
    queryset = get_user_model().objects.none()
    view = SimpleNamespace(ordering_fields=("username", "date_joined"))

    result = AllowlistedOrderingFilter().filter_queryset(
        _request("/users/?ordering=-date_joined"),
        queryset,
        view,
    )

    assert result.query.order_by == ("-date_joined", "id")


def test_ordering_backend_rejects_unlisted_fields() -> None:
    with pytest.raises(ValidationError, match="Unsupported ordering field"):
        AllowlistedOrderingFilter().filter_queryset(
            _request("/users/?ordering=password"),
            get_user_model().objects.none(),
            SimpleNamespace(ordering_fields=("username",)),
        )


def test_ordering_backend_uses_primary_key_when_no_order_is_declared() -> None:
    result = AllowlistedOrderingFilter().filter_queryset(
        _request("/users/"),
        get_user_model().objects.none(),
        SimpleNamespace(ordering_fields=()),
    )

    assert result.query.order_by == ("id",)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("/users/", 20),
        ("/users/?page_size=10", 10),
        ("/users/?page_size=500", 50),
    ],
)
def test_pagination_uses_default_and_caps_page_size(query: str, expected: int) -> None:
    assert BoundedPageNumberPagination().get_page_size(_request(query)) == expected


@pytest.mark.parametrize("query", ["/users/?page_size=0", "/users/?page_size=invalid"])
def test_pagination_rejects_invalid_page_size(query: str) -> None:
    with pytest.raises(ValidationError, match="positive integer"):
        BoundedPageNumberPagination().get_page_size(_request(query))
