"""Permission-checked API for clinic tariff and insurer service mappings."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.insurance.api.mapping_serializers import (
    TariffInsuranceMappingCreateSerializer,
    TariffInsuranceMappingReadSerializer,
    TariffInsuranceMappingUpdateSerializer,
)
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.application.mapping_commands import (
    TariffInsuranceMappingDuplicate,
    TariffInsuranceMappingReferenceUnavailable,
    create_tariff_insurance_mapping,
    tariff_insurance_mapping_snapshot,
    update_tariff_insurance_mapping,
)
from dr_saadat.apps.insurance.models import TariffInsuranceServiceMapping


class TariffInsuranceMappingListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = TariffInsuranceMappingReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.tariff_mappings.create"
            if self.request.method == "POST"
            else "insurance.tariff_mappings.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_tariff_mappings_list",
        responses={200: TariffInsuranceMappingReadSerializer(many=True)},
    )
    def get(self, request: Request) -> Response:
        allowed = {
            "q",
            "tariff_id",
            "insurance_service_id",
            "insurer_id",
            "is_active",
            "page",
            "page_size",
        }
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        queryset = TariffInsuranceServiceMapping.objects.select_related(
            "tariff",
            "insurance_service",
            "insurance_service__insurer",
            "created_by",
            "updated_by",
        )
        query = request.query_params.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(tariff__code__icontains=query)
                | Q(tariff__name__icontains=query)
                | Q(insurance_service__code__icontains=query)
                | Q(insurance_service__title__icontains=query)
                | Q(insurance_service__insurer__name__icontains=query)
            )
        for field in ("tariff_id", "insurance_service_id", "insurer_id"):
            value = request.query_params.get(field)
            if value:
                try:
                    parsed = UUID(value)
                except ValueError as exc:
                    raise ValidationError({field: "Enter a valid UUID."}) from exc
                if field == "insurer_id":
                    queryset = queryset.filter(insurance_service__insurer_id=parsed)
                else:
                    queryset = queryset.filter(**{field: parsed})
        active = request.query_params.get("is_active")
        if active is not None:
            if active not in {"true", "false"}:
                raise ValidationError({"is_active": "Use true or false."})
            queryset = queryset.filter(is_active=active == "true")
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            TariffInsuranceMappingReadSerializer(page, many=True).data
        )

    @extend_schema(
        operation_id="insurance_tariff_mappings_create",
        request=TariffInsuranceMappingCreateSerializer,
        responses={201: TariffInsuranceMappingReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = TariffInsuranceMappingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            mapping = create_tariff_insurance_mapping(
                tariff_id=serializer.validated_data["tariff_id"],
                insurance_service_id=serializer.validated_data["insurance_service_id"],
                actor=request.user,
            )
        except TariffInsuranceMappingReferenceUnavailable as exc:
            raise ValidationError({"references": str(exc)}) from exc
        except TariffInsuranceMappingDuplicate as exc:
            raise Conflict(str(exc)) from exc
        record_event(
            actor=request.user,
            action="insurance.tariff_mapping.created",
            module="insurance",
            object_type="tariff_insurance_mapping",
            object_id=str(mapping.pk),
            before_data=None,
            after_data=tariff_insurance_mapping_snapshot(mapping),
            request=request._request,
        )
        return Response(
            TariffInsuranceMappingReadSerializer(mapping).data,
            status=status.HTTP_201_CREATED,
        )


class TariffInsuranceMappingDetailView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = TariffInsuranceMappingReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.tariff_mappings.update"
            if self.request.method == "PATCH"
            else "insurance.tariff_mappings.read"
        )
        return super().get_permissions()

    def _get_mapping(self, mapping_id: UUID) -> TariffInsuranceServiceMapping:
        mapping = (
            TariffInsuranceServiceMapping.objects.select_related(
                "tariff",
                "insurance_service",
                "insurance_service__insurer",
                "created_by",
                "updated_by",
            )
            .filter(pk=mapping_id)
            .first()
        )
        if mapping is None:
            raise Http404
        return mapping

    @extend_schema(
        operation_id="insurance_tariff_mappings_retrieve",
        responses=TariffInsuranceMappingReadSerializer,
    )
    def get(self, request: Request, mapping_id: UUID) -> Response:
        return Response(TariffInsuranceMappingReadSerializer(self._get_mapping(mapping_id)).data)

    @extend_schema(
        operation_id="insurance_tariff_mappings_update",
        request=TariffInsuranceMappingUpdateSerializer,
        responses=TariffInsuranceMappingReadSerializer,
    )
    @transaction.atomic
    def patch(self, request: Request, mapping_id: UUID) -> Response:
        mapping = self._get_mapping(mapping_id)
        serializer = TariffInsuranceMappingUpdateSerializer(
            instance=mapping, data=request.data, partial=True
        )
        serializer.is_valid(raise_exception=True)
        try:
            result = update_tariff_insurance_mapping(
                mapping_id, values=serializer.validated_data, actor=request.user
            )
        except TariffInsuranceMappingReferenceUnavailable as exc:
            raise ValidationError({"is_active": str(exc)}) from exc
        except TariffInsuranceMappingDuplicate as exc:
            raise Conflict(str(exc)) from exc
        if result is None:
            raise Http404
        updated, before = result
        record_event(
            actor=request.user,
            action="insurance.tariff_mapping.updated",
            module="insurance",
            object_type="tariff_insurance_mapping",
            object_id=str(updated.pk),
            before_data=before,
            after_data=tariff_insurance_mapping_snapshot(updated),
            request=request._request,
        )
        return Response(TariffInsuranceMappingReadSerializer(updated).data)
