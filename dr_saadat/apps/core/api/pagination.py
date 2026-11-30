"""Bounded page-number pagination for collection endpoints."""

from __future__ import annotations

from rest_framework.exceptions import ErrorDetail, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.request import Request


class BoundedPageNumberPagination(PageNumberPagination):
    """Use a conservative default and cap client-requested page sizes."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 50

    def get_page_size(self, request: Request) -> int:
        raw_value = request.query_params.get(self.page_size_query_param or "")
        if raw_value is None:
            return self.page_size

        try:
            requested_size = int(raw_value)
        except ValueError as exc:
            raise ValidationError(
                {
                    "page_size": ErrorDetail(
                        "Must be a positive integer.",
                        code="invalid",
                    )
                }
            ) from exc

        if requested_size < 1:
            raise ValidationError(
                {
                    "page_size": ErrorDetail(
                        "Must be a positive integer.",
                        code="invalid",
                    )
                }
            )

        return min(requested_size, self.max_page_size)
