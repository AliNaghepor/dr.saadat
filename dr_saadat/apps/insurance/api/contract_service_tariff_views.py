"""Permission-checked API for contract-scoped insurer service tariffs."""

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
from dr_saadat.apps.insurance.api.contract_service_tariff_serializers import (
    ContractServiceTariffCreateSerializer,
    ContractServiceTariffReadSerializer,
)
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.application.contract_service_tariff_commands import (
    ContractServiceTariffOverlap,
    ContractServiceTariffReferenceUnavailable,
    contract_service_tariff_snapshot,
    create_contract_service_tariff_version,
)
from dr_saadat.apps.insurance.models import (
    InsuranceContract,
    InsuranceContractServiceTariffVersion,
)


class ContractServiceTariffListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = ContractServiceTariffReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.contract_service_tariffs.create"
            if self.request.method == "POST"
            else "insurance.contract_service_tariffs.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_contract_service_tariffs_list",
        responses={200: ContractServiceTariffReadSerializer(many=True)},
    )
    def get(self, request: Request, contract_id: UUID) -> Response:
        allowed = {"insurance_service_id", "valid_on", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        if not InsuranceContract.objects.filter(pk=contract_id).exists():
            raise Http404
        queryset = InsuranceContractServiceTariffVersion.objects.select_related(
            "contract", "insurance_service"
        ).filter(contract_id=contract_id)
        service_id = request.query_params.get("insurance_service_id")
        if service_id:
            try:
                queryset = queryset.filter(insurance_service_id=UUID(service_id))
            except ValueError as exc:
                raise ValidationError(
                    {"insurance_service_id": "Enter a valid UUID."}
                ) from exc
        valid_on = request.query_params.get("valid_on")
        if valid_on:
            from django.utils.dateparse import parse_date

            effective_date = parse_date(valid_on)
            if effective_date is None:
                raise ValidationError({"valid_on": "Enter a valid ISO date."})
            queryset = queryset.filter(valid_from__lte=effective_date).filter(
                Q(valid_to__isnull=True) | Q(valid_to__gte=effective_date)
            )
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            ContractServiceTariffReadSerializer(page, many=True).data
        )

    @extend_schema(
        operation_id="insurance_contract_service_tariffs_create",
        request=ContractServiceTariffCreateSerializer,
        responses={201: ContractServiceTariffReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request, contract_id: UUID) -> Response:
        serializer = ContractServiceTariffCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            version = create_contract_service_tariff_version(
                contract_id=contract_id,
                values=serializer.validated_data,
                actor=request.user,
            )
        except ContractServiceTariffReferenceUnavailable as exc:
            raise ValidationError({"references": str(exc)}) from exc
        except ContractServiceTariffOverlap as exc:
            raise Conflict(str(exc)) from exc

        snapshot = contract_service_tariff_snapshot(version)
        record_event(
            actor=request.user,
            action="insurance.contract_service_tariff.created",
            module="insurance",
            object_type="insurance_contract_service_tariff",
            object_id=str(version.pk),
            before_data=None,
            after_data=snapshot,
            request=request._request,
        )
        return Response(
            ContractServiceTariffReadSerializer(version).data,
            status=status.HTTP_201_CREATED,
        )


class ContractServiceTariffDetailView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = ContractServiceTariffReadSerializer
    required_permission = "insurance.contract_service_tariffs.read"

    def get(self, request: Request, contract_id: UUID, version_id: UUID) -> Response:
        version = (
            InsuranceContractServiceTariffVersion.objects.select_related(
                "contract", "insurance_service"
            )
            .filter(pk=version_id, contract_id=contract_id)
            .first()
        )
        if version is None:
            raise Http404
        return Response(ContractServiceTariffReadSerializer(version).data)
