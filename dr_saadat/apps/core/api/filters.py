"""Allowlisted exact filtering and deterministic ordering backends."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from django.core.exceptions import FieldError
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import QuerySet
from rest_framework.exceptions import ErrorDetail, ValidationError
from rest_framework.filters import BaseFilterBackend
from rest_framework.request import Request

_RESERVED_QUERY_PARAMETERS = {"page", "page_size", "ordering", "format"}


class AllowlistedFilterBackend(BaseFilterBackend):
    """Apply exact filters declared by a view; reject all other query parameters."""

    def filter_queryset(
        self, request: Request, queryset: QuerySet[Any], view: Any
    ) -> QuerySet[Any]:
        configured_fields = getattr(view, "filter_fields", {})
        if not isinstance(configured_fields, Mapping):
            raise TypeError("view.filter_fields must be a mapping of query names to ORM lookups.")

        for parameter in request.query_params:
            values = request.query_params.getlist(parameter)
            if len(values) != 1:
                raise ValidationError(
                    {parameter: ErrorDetail("Parameter must be supplied once.", code="invalid")}
                )
            if parameter in _RESERVED_QUERY_PARAMETERS:
                continue

            lookup = configured_fields.get(parameter)
            if not isinstance(lookup, str) or not lookup or "__" in lookup:
                raise ValidationError(
                    {
                        "query": ErrorDetail(
                            f"Unsupported query parameter: {parameter}.",
                            code="unknown",
                        )
                    }
                )

            value = values[0]
            if not value:
                raise ValidationError(
                    {parameter: ErrorDetail("This parameter may not be empty.", code="blank")}
                )

            try:
                queryset = queryset.filter(**{f"{lookup}__exact": value})
            except (DjangoValidationError, FieldError, TypeError, ValueError) as exc:
                raise ValidationError(
                    {parameter: ErrorDetail("Invalid filter value.", code="invalid")}
                ) from exc

        return queryset


class AllowlistedOrderingFilter(BaseFilterBackend):
    """Apply only explicitly allowed ordering fields and append a stable PK tie-breaker."""

    def filter_queryset(
        self, request: Request, queryset: QuerySet[Any], view: Any
    ) -> QuerySet[Any]:
        configured_fields = getattr(view, "ordering_fields", ())
        if isinstance(configured_fields, str) or not isinstance(configured_fields, Sequence):
            raise TypeError("view.ordering_fields must be a sequence of field names.")

        allowed_fields = set(configured_fields)
        raw_ordering = request.query_params.get("ordering")

        if raw_ordering is None:
            configured_ordering = getattr(view, "ordering", None)
            if isinstance(configured_ordering, str):
                ordering = [configured_ordering]
            else:
                ordering = list(configured_ordering or ())
        else:
            ordering = raw_ordering.split(",")
            if any(not field for field in ordering):
                raise ValidationError(
                    {"ordering": ErrorDetail("Ordering contains an empty field.", code="invalid")}
                )

        normalized_fields: list[str] = []
        for term in ordering:
            field_name = term[1:] if term.startswith("-") else term
            if (
                not field_name
                or field_name.startswith("-")
                or field_name not in allowed_fields
                or field_name in normalized_fields
            ):
                raise ValidationError(
                    {"ordering": ErrorDetail("Unsupported ordering field.", code="invalid")}
                )
            normalized_fields.append(field_name)

        primary_key = queryset.model._meta.pk
        if primary_key is None:
            raise TypeError("Ordering requires a model with a primary key.")
        primary_key_name = primary_key.name

        if not ordering:
            ordering = [primary_key_name]
        elif primary_key_name not in normalized_fields:
            ordering.append(primary_key_name)

        return queryset.order_by(*ordering)
