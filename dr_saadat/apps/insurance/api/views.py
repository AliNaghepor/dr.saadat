"""Permission-checked API for insurers and dated insurance contracts."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils.dateparse import parse_date
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.api.serializers import (
    InsuranceContractCreateSerializer,
    InsuranceContractReadSerializer,
    InsuranceContractUpdateSerializer,
    InsurerReadSerializer,
    InsurerWriteSerializer,
)
from dr_saadat.apps.insurance.application.commands import (
    InsuranceDuplicate,
    InsuranceReferenceUnavailable,
    InsuranceStateConflict,
    activate_contract,
    contract_snapshot,
    create_contract,
    create_insurer,
    insurer_snapshot,
    update_contract,
    update_insurer,
)
from dr_saadat.apps.insurance.models import InsuranceContract, Insurer


def _insurer_or_404(insurer_id: UUID) -> Insurer:
    insurer = Insurer.objects.filter(pk=insurer_id).first()
    if insurer is None:
        raise Http404
    return insurer


def _contract_or_404(contract_id: UUID) -> InsuranceContract:
    contract = InsuranceContract.objects.select_related("insurer").filter(pk=contract_id).first()
    if contract is None:
        raise Http404
    return contract


def _record_insurer_event(
    request: Request,
    *,
    action: str,
    insurer: Insurer,
    before: dict[str, Any] | None = None,
) -> None:
    record_event(
        actor=request.user,
        action=action,
        module="insurance",
        object_type="insurer",
        object_id=str(insurer.pk),
        before_data=before,
        after_data=insurer_snapshot(insurer),
        request=request._request,
    )


def _record_contract_event(
    request: Request,
    *,
    action: str,
    contract: InsuranceContract,
    before: dict[str, Any] | None = None,
) -> None:
    record_event(
        actor=request.user,
        action=action,
        module="insurance",
        object_type="insurance_contract",
        object_id=str(contract.pk),
        before_data=before,
        after_data=contract_snapshot(contract),
        request=request._request,
    )


class InsurerListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsurerReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[BasePermission]:
        self.required_permission = (
            "insurance.insurers.create"
            if self.request.method == "POST"
            else "insurance.insurers.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_insurers_list",
        responses={200: InsurerReadSerializer(many=True)},
    )
    def get(self, request: Request) -> Response:
        allowed = {"q", "is_active", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})

        queryset = Insurer.objects.all()
        query = request.query_params.get("q", "").strip()
        if query:
            queryset = queryset.filter(Q(code__icontains=query) | Q(name__icontains=query))
        active = request.query_params.get("is_active")
        if active is not None:
            if active not in {"true", "false"}:
                raise ValidationError({"is_active": "Use true or false."})
            queryset = queryset.filter(is_active=active == "true")

        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(InsurerReadSerializer(page, many=True).data)

    @extend_schema(
        operation_id="insurance_insurers_create",
        request=InsurerWriteSerializer,
        responses={201: InsurerReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = InsurerWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            insurer = create_insurer(values=serializer.validated_data, actor=request.user)
        except InsuranceDuplicate as exc:
            raise Conflict(str(exc)) from exc
        _record_insurer_event(request, action="insurance.insurer.created", insurer=insurer)
        return Response(InsurerReadSerializer(insurer).data, status=status.HTTP_201_CREATED)


class InsurerDetailView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsurerReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[BasePermission]:
        self.required_permission = (
            "insurance.insurers.update"
            if self.request.method == "PATCH"
            else "insurance.insurers.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_insurers_retrieve",
        responses={200: InsurerReadSerializer},
    )
    def get(self, request: Request, insurer_id: UUID) -> Response:
        return Response(InsurerReadSerializer(_insurer_or_404(insurer_id)).data)

    @extend_schema(
        operation_id="insurance_insurers_update",
        request=InsurerWriteSerializer,
        responses={200: InsurerReadSerializer},
    )
    @transaction.atomic
    def patch(self, request: Request, insurer_id: UUID) -> Response:
        insurer = _insurer_or_404(insurer_id)
        serializer = InsurerWriteSerializer(
            instance=insurer,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        try:
            result = update_insurer(
                insurer_id, values=serializer.validated_data, actor=request.user
            )
        except InsuranceDuplicate as exc:
            raise Conflict(str(exc)) from exc
        if result is None:
            raise Http404
        insurer, before = result
        _record_insurer_event(
            request,
            action="insurance.insurer.updated",
            insurer=insurer,
            before=before,
        )
        return Response(InsurerReadSerializer(insurer).data)


class InsuranceContractListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsuranceContractReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[BasePermission]:
        self.required_permission = (
            "insurance.contracts.create"
            if self.request.method == "POST"
            else "insurance.contracts.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_contracts_list",
        responses={200: InsuranceContractReadSerializer(many=True)},
    )
    def get(self, request: Request) -> Response:
        allowed = {"insurer_id", "status", "valid_on", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})

        queryset = InsuranceContract.objects.select_related("insurer").all()
        insurer_id = request.query_params.get("insurer_id")
        if insurer_id:
            try:
                queryset = queryset.filter(insurer_id=UUID(insurer_id))
            except ValueError as exc:
                raise ValidationError({"insurer_id": "Enter a valid UUID."}) from exc

        contract_status = request.query_params.get("status")
        if contract_status:
            if contract_status not in InsuranceContract.Status.values:
                raise ValidationError({"status": "Unsupported contract status."})
            queryset = queryset.filter(status=contract_status)

        valid_on = request.query_params.get("valid_on")
        if valid_on:
            effective_date = parse_date(valid_on)
            if effective_date is None:
                raise ValidationError({"valid_on": "Enter a valid ISO date."})
            queryset = queryset.filter(
                status=InsuranceContract.Status.ACTIVE,
                insurer__is_active=True,
                valid_from__lte=effective_date,
            ).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=effective_date))

        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            InsuranceContractReadSerializer(page, many=True).data
        )

    @extend_schema(
        operation_id="insurance_contracts_create",
        request=InsuranceContractCreateSerializer,
        responses={201: InsuranceContractReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = InsuranceContractCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            contract = create_contract(values=serializer.validated_data, actor=request.user)
        except InsuranceReferenceUnavailable as exc:
            raise ValidationError({"insurer_id": str(exc)}) from exc
        except InsuranceDuplicate as exc:
            raise Conflict(str(exc)) from exc
        _record_contract_event(
            request,
            action="insurance.contract.created",
            contract=contract,
        )
        return Response(
            InsuranceContractReadSerializer(contract).data,
            status=status.HTTP_201_CREATED,
        )


class InsuranceContractDetailView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsuranceContractReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[BasePermission]:
        self.required_permission = (
            "insurance.contracts.update"
            if self.request.method == "PATCH"
            else "insurance.contracts.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_contracts_retrieve",
        responses={200: InsuranceContractReadSerializer},
    )
    def get(self, request: Request, contract_id: UUID) -> Response:
        return Response(InsuranceContractReadSerializer(_contract_or_404(contract_id)).data)

    @extend_schema(
        operation_id="insurance_contracts_update",
        request=InsuranceContractUpdateSerializer,
        responses={200: InsuranceContractReadSerializer},
    )
    @transaction.atomic
    def patch(self, request: Request, contract_id: UUID) -> Response:
        contract = _contract_or_404(contract_id)
        serializer = InsuranceContractUpdateSerializer(
            instance=contract,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        try:
            result = update_contract(
                contract_id,
                values=serializer.validated_data,
                actor=request.user,
            )
        except InsuranceDuplicate as exc:
            raise Conflict(str(exc)) from exc
        except InsuranceStateConflict as exc:
            raise Conflict(str(exc)) from exc
        if result is None:
            raise Http404
        updated, before = result
        _record_contract_event(
            request,
            action="insurance.contract.updated",
            contract=updated,
            before=before,
        )
        return Response(InsuranceContractReadSerializer(updated).data)


class InsuranceContractActivateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    required_permission = "insurance.contracts.activate"
    serializer_class = InsuranceContractReadSerializer

    @extend_schema(
        operation_id="insurance_contracts_activate",
        request=None,
        responses={200: InsuranceContractReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request, contract_id: UUID) -> Response:
        try:
            result = activate_contract(contract_id, actor=request.user)
        except InsuranceReferenceUnavailable as exc:
            raise ValidationError({"insurer": str(exc)}) from exc
        except InsuranceStateConflict as exc:
            raise Conflict(str(exc)) from exc
        if result is None:
            raise Http404
        contract, before = result
        _record_contract_event(
            request,
            action="insurance.contract.activated",
            contract=contract,
            before=before,
        )
        return Response(InsuranceContractReadSerializer(contract).data)
