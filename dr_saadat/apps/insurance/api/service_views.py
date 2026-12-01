"""Permission-checked API for the insurer-owned service catalog."""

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
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.api.service_serializers import (
    InsuranceServiceCreateSerializer,
    InsuranceServiceReadSerializer,
    InsuranceServiceUpdateSerializer,
)
from dr_saadat.apps.insurance.application.service_commands import (
    InsuranceServiceDuplicate,
    InsuranceServiceReferenceUnavailable,
    create_insurance_service,
    insurance_service_snapshot,
    update_insurance_service,
)
from dr_saadat.apps.insurance.models import InsuranceService


class InsuranceServiceListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsuranceServiceReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.services.create"
            if self.request.method == "POST"
            else "insurance.services.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_services_list",
        responses={200: InsuranceServiceReadSerializer(many=True)},
    )
    def get(self, request: Request) -> Response:
        allowed = {"q", "insurer_id", "is_active", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported filters: {', '.join(sorted(unknown))}."}
            )

        queryset = InsuranceService.objects.select_related(
            "insurer", "created_by", "updated_by"
        )
        query = request.query_params.get("q", "").strip()
        if query:
            queryset = queryset.filter(Q(code__icontains=query) | Q(title__icontains=query))

        insurer_value = request.query_params.get("insurer_id")
        if insurer_value:
            try:
                queryset = queryset.filter(insurer_id=UUID(insurer_value))
            except ValueError as exc:
                raise ValidationError({"insurer_id": "Enter a valid UUID."}) from exc

        active = request.query_params.get("is_active")
        if active is not None:
            if active not in {"true", "false"}:
                raise ValidationError({"is_active": "Use true or false."})
            queryset = queryset.filter(is_active=active == "true")

        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            InsuranceServiceReadSerializer(page, many=True).data
        )

    @extend_schema(
        operation_id="insurance_services_create",
        request=InsuranceServiceCreateSerializer,
        responses={201: InsuranceServiceReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = InsuranceServiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            service = create_insurance_service(
                values=serializer.validated_data,
                actor=request.user,
            )
        except InsuranceServiceReferenceUnavailable as exc:
            raise ValidationError({"insurer_id": str(exc)}) from exc
        except InsuranceServiceDuplicate as exc:
            raise Conflict(str(exc)) from exc

        record_event(
            actor=request.user,
            action="insurance.service.created",
            module="insurance",
            object_type="insurance_service",
            object_id=str(service.pk),
            before_data=None,
            after_data=insurance_service_snapshot(service),
            request=request._request,
        )
        return Response(
            InsuranceServiceReadSerializer(service).data,
            status=status.HTTP_201_CREATED,
        )


class InsuranceServiceDetailView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsuranceServiceReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.services.update"
            if self.request.method == "PATCH"
            else "insurance.services.read"
        )
        return super().get_permissions()

    def _get_service(self, service_id: UUID) -> InsuranceService:
        service = (
            InsuranceService.objects.select_related("insurer", "created_by", "updated_by")
            .filter(pk=service_id)
            .first()
        )
        if service is None:
            raise Http404
        return service

    @extend_schema(
        operation_id="insurance_services_retrieve",
        responses={200: InsuranceServiceReadSerializer},
    )
    def get(self, request: Request, service_id: UUID) -> Response:
        return Response(InsuranceServiceReadSerializer(self._get_service(service_id)).data)

    @extend_schema(
        operation_id="insurance_services_update",
        request=InsuranceServiceUpdateSerializer,
        responses={200: InsuranceServiceReadSerializer},
    )
    @transaction.atomic
    def patch(self, request: Request, service_id: UUID) -> Response:
        service = self._get_service(service_id)
        serializer = InsuranceServiceUpdateSerializer(
            instance=service,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        result = update_insurance_service(
            service_id,
            values=serializer.validated_data,
            actor=request.user,
        )
        if result is None:
            raise Http404
        updated, before = result
        record_event(
            actor=request.user,
            action="insurance.service.updated",
            module="insurance",
            object_type="insurance_service",
            object_id=str(updated.pk),
            before_data=before,
            after_data=insurance_service_snapshot(updated),
            request=request._request,
        )
        return Response(InsuranceServiceReadSerializer(updated).data)
