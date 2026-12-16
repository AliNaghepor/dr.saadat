"""Read-only search over the active insurer tariff catalogues."""

import re
from uuid import UUID

from django.db.models import F, Func, Q, Value
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.models import InsuranceTariffItem

_EQUIVALENTS = "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩يىك"
_CANONICAL = "01234567890123456789ییک"
_SPACES = " \t\r\n\u200c\u200d\u00a0\u202f"
_TRANSLATION = str.maketrans(_EQUIVALENTS + _SPACES, _CANONICAL + " " * len(_SPACES))
_UUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.IGNORECASE)


class InsuranceTariffSearchResultSerializer(serializers.ModelSerializer):
    insurer_id = serializers.UUIDField(source="tariff_version.insurer_id", read_only=True)
    insurer_name = serializers.CharField(source="tariff_version.insurer.name", read_only=True)
    version_number = serializers.IntegerField(
        source="tariff_version.version_number", read_only=True
    )

    class Meta:
        model = InsuranceTariffItem
        fields = (
            "id",
            "code",
            "description",
            "price_rial",
            "insurer_id",
            "insurer_name",
            "version_number",
        )


class InsuranceTariffItemSearchView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    required_permission = "insurance.tariff_versions.read"

    @extend_schema(
        operation_id="insurance_tariff_items_search",
        parameters=[
            OpenApiParameter("q", str),
            OpenApiParameter("insurer_id", UUID),
            OpenApiParameter("max_price_rial", int),
            OpenApiParameter("page", int),
            OpenApiParameter("page_size", int),
        ],
        responses=InsuranceTariffSearchResultSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        params = request.query_params
        raw_query = params.get("q", "")
        if len(raw_query) > 160:
            raise ValidationError({"q": "Use at most 160 characters."})
        tokens = list(dict.fromkeys(raw_query.translate(_TRANSLATION).split()))
        if len(tokens) > 12:
            raise ValidationError({"q": "Use at most 12 search terms."})
        queryset = InsuranceTariffItem.objects.filter(
            tariff_version__is_active=True,
            tariff_version__insurer__is_active=True,
        ).select_related("tariff_version__insurer")
        insurer_id = params.get("insurer_id")
        if insurer_id is not None:
            if not _UUID.fullmatch(insurer_id):
                raise ValidationError({"insurer_id": "Enter a valid UUID."})
            queryset = queryset.filter(tariff_version__insurer_id=UUID(insurer_id))
        maximum = params.get("max_price_rial")
        if maximum is not None:
            maximum = maximum.translate(_TRANSLATION)
            if not re.fullmatch(r"[0-9]{1,19}", maximum) or int(maximum) > 2**63 - 1:
                raise ValidationError({"max_price_rial": "Enter a non-negative integer in Rial."})
            queryset = queryset.filter(price_rial__lte=int(maximum))
        if tokens:
            # Search in the database; eliminate spacing variants (including half-spaces)
            # from catalogue text so e.g. دندانپزشکی also matches دندان‌پزشکی.
            def normalized(field: str) -> Func:
                return Func(
                    F(field),
                    Value(_EQUIVALENTS + _SPACES),
                    Value(_CANONICAL),
                    function="TRANSLATE",
                )

            queryset = queryset.alias(
                normalized_code=normalized("code"),
                normalized_description=normalized("description"),
            )
            for token in tokens:
                queryset = queryset.filter(
                    Q(normalized_code__icontains=token) | Q(normalized_description__icontains=token)
                )
        else:
            queryset = queryset.none()
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(
            queryset.order_by("code", "tariff_version__insurer_id", "pk"), request, view=self
        )
        return paginator.get_paginated_response(
            InsuranceTariffSearchResultSerializer(page, many=True).data
        )
