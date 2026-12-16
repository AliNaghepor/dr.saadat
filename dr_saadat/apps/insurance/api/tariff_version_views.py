"""Permission-checked API for immutable insurer tariff catalogue versions."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.db import transaction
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
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.api.tariff_version_serializers import (
    InsuranceTariffVersionCreatedSerializer,
    InsuranceTariffVersionCreateSerializer,
    InsuranceTariffVersionOperationSerializer,
    InsuranceTariffVersionReadSerializer,
    InsuranceTariffVersionStatusInputSerializer,
)
from dr_saadat.apps.insurance.application.tariff_version_commands import (
    InsuranceTariffVersionInvalid,
    InsuranceTariffVersionNotFound,
    InsuranceTariffVersionReferenceUnavailable,
    InsuranceTariffVersionStatusConflict,
    change_insurance_tariff_version_status,
    create_insurance_tariff_version,
    insurance_tariff_version_snapshot,
)
from dr_saadat.apps.insurance.models import InsuranceTariffVersion, Insurer


class InsuranceTariffVersionListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsuranceTariffVersionReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.tariff_versions.create"
            if self.request.method == "POST"
            else "insurance.tariff_versions.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_tariff_versions_list",
        responses={200: InsuranceTariffVersionReadSerializer(many=True)},
    )
    def get(self, request: Request, insurer_id: UUID) -> Response:
        if not Insurer.objects.filter(pk=insurer_id).exists():
            raise Http404
        allowed = {"is_active", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        queryset = InsuranceTariffVersion.objects.filter(insurer_id=insurer_id).prefetch_related(
            "items"
        )
        active = request.query_params.get("is_active")
        if active is not None:
            if active not in {"true", "false"}:
                raise ValidationError({"is_active": "Use true or false."})
            queryset = queryset.filter(is_active=active == "true")
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            InsuranceTariffVersionReadSerializer(page, many=True).data
        )

    @extend_schema(
        operation_id="insurance_tariff_versions_create",
        request=InsuranceTariffVersionCreateSerializer,
        responses={201: InsuranceTariffVersionCreatedSerializer},
    )
    @transaction.atomic
    def post(self, request: Request, insurer_id: UUID) -> Response:
        serializer = InsuranceTariffVersionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            version = create_insurance_tariff_version(
                insurer_id=insurer_id,
                values=serializer.validated_data,
                actor=request.user,
            )
        except InsuranceTariffVersionReferenceUnavailable as exc:
            raise ValidationError({"insurer_id": str(exc)}) from exc
        except InsuranceTariffVersionInvalid as exc:
            raise Conflict(str(exc)) from exc

        snapshot = insurance_tariff_version_snapshot(version)
        event = record_event(
            actor=request.user,
            action="insurance.tariff_version.created_and_activated",
            module="insurance",
            object_type="insurance_tariff_version",
            object_id=str(version.pk),
            before_data=None,
            after_data=snapshot,
            request=request._request,
            tracking_prefix="INS",
        )
        version = InsuranceTariffVersion.objects.prefetch_related("items").get(pk=version.pk)
        return Response(
            {
                **InsuranceTariffVersionReadSerializer(version).data,
                "tracking_code": event.tracking_code,
            },
            status=status.HTTP_201_CREATED,
        )


class InsuranceTariffVersionDetailView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsuranceTariffVersionReadSerializer
    required_permission = "insurance.tariff_versions.read"

    @extend_schema(
        operation_id="insurance_tariff_versions_retrieve",
        responses={200: InsuranceTariffVersionReadSerializer},
    )
    def get(self, request: Request, insurer_id: UUID, version_id: UUID) -> Response:
        version = (
            InsuranceTariffVersion.objects.prefetch_related("items")
            .filter(pk=version_id, insurer_id=insurer_id)
            .first()
        )
        if version is None:
            raise Http404
        return Response(InsuranceTariffVersionReadSerializer(version).data)


class InsuranceTariffVersionStatusView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsuranceTariffVersionOperationSerializer
    required_permission = "insurance.tariff_versions.change_status"

    @extend_schema(
        operation_id="insurance_tariff_versions_change_status",
        request=InsuranceTariffVersionStatusInputSerializer,
        responses={200: InsuranceTariffVersionOperationSerializer},
    )
    def post(self, request: Request, insurer_id: UUID, version_id: UUID) -> Response:
        serializer = InsuranceTariffVersionStatusInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            version, affected_count, tracking_code = change_insurance_tariff_version_status(
                insurer_id=insurer_id,
                version_id=version_id,
                actor=request.user,
                request=request._request,
                **serializer.validated_data,
            )
        except InsuranceTariffVersionNotFound as exc:
            raise Http404 from exc
        except InsuranceTariffVersionStatusConflict as exc:
            raise Conflict(code=exc.reason) from exc

        return Response(
            InsuranceTariffVersionOperationSerializer(
                {
                    "version": version,
                    "affected_count": affected_count,
                    "tracking_code": tracking_code,
                }
            ).data
        )
