"""Permission-checked API for insurers and dated insurance contracts."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Func, Q, Value
from django.http import Http404
from django.utils.dateparse import parse_date
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.clinic.application.timezone import clinic_localdate
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.api.serializers import (
    InsuranceContractCreateSerializer,
    InsuranceContractReadSerializer,
    InsuranceContractUpdateSerializer,
    InsurerReadSerializer,
    InsurerWriteResultSerializer,
    InsurerWriteSerializer,
    TariffCategoryCreateSerializer,
    TariffCategoryReadSerializer,
    TariffCategoryUpdateSerializer,
    TariffCreateSerializer,
    TariffReadSerializer,
    TariffUpdateSerializer,
    TariffVersionCreateSerializer,
    TariffVersionReadSerializer,
)
from dr_saadat.apps.insurance.application.commands import (
    InsuranceDuplicate,
    InsuranceReferenceUnavailable,
    InsuranceStateConflict,
    TariffDuplicate,
    TariffReferenceUnavailable,
    TariffStateConflict,
    TariffVersionOverlap,
    activate_contract,
    contract_snapshot,
    create_contract,
    create_insurer,
    create_tariff,
    create_tariff_category,
    create_tariff_version,
    insurer_snapshot,
    resolve_tariff_version,
    tariff_category_snapshot,
    tariff_snapshot,
    tariff_version_snapshot,
    update_contract,
    update_insurer,
    update_tariff,
    update_tariff_category,
)
from dr_saadat.apps.insurance.models import (
    InsuranceContract,
    Insurer,
    Tariff,
    TariffCategory,
    TariffVersion,
)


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
) -> AuditEvent:
    return record_event(
        actor=request.user,
        action=action,
        module="insurance",
        object_type="insurer",
        object_id=str(insurer.pk),
        before_data=before,
        after_data=insurer_snapshot(insurer),
        request=request._request,
        tracking_prefix="INS",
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

    def get_permissions(self) -> Sequence[Any]:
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
        responses={201: InsurerWriteResultSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = InsurerWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            insurer = create_insurer(values=serializer.validated_data, actor=request.user)
        except InsuranceDuplicate as exc:
            raise Conflict(str(exc)) from exc
        event = _record_insurer_event(request, action="insurance.insurer.created", insurer=insurer)
        return Response(
            {**InsurerReadSerializer(insurer).data, "tracking_code": event.tracking_code},
            status=status.HTTP_201_CREATED,
        )


class InsurerDetailView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsurerReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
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
        responses={200: InsurerWriteResultSerializer},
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
        event = _record_insurer_event(
            request,
            action="insurance.insurer.updated",
            insurer=insurer,
            before=before,
        )
        return Response(
            {**InsurerReadSerializer(insurer).data, "tracking_code": event.tracking_code}
        )


class InsuranceContractListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = InsuranceContractReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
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

    def get_permissions(self) -> Sequence[Any]:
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


def _category_or_404(category_id: UUID) -> TariffCategory:
    category = TariffCategory.objects.filter(pk=category_id).first()
    if category is None:
        raise Http404
    return category


def _tariff_or_404(tariff_id: UUID) -> Tariff:
    tariff = Tariff.objects.select_related("category").filter(pk=tariff_id).first()
    if tariff is None:
        raise Http404
    return tariff


def _record_category_event(
    request: Request,
    *,
    action: str,
    category: TariffCategory,
    before: dict[str, Any] | None = None,
) -> None:
    record_event(
        actor=request.user,
        action=action,
        module="insurance",
        object_type="tariff_category",
        object_id=str(category.pk),
        before_data=before,
        after_data=tariff_category_snapshot(category),
        request=request._request,
    )


def _record_tariff_event(
    request: Request,
    *,
    action: str,
    tariff: Tariff,
    before: dict[str, Any] | None = None,
) -> None:
    record_event(
        actor=request.user,
        action=action,
        module="insurance",
        object_type="tariff",
        object_id=str(tariff.pk),
        before_data=before,
        after_data=tariff_snapshot(tariff),
        request=request._request,
    )


def _record_tariff_version_event(
    request: Request,
    *,
    version: TariffVersion,
) -> None:
    record_event(
        actor=request.user,
        action="insurance.tariff_version.created",
        module="insurance",
        object_type="tariff_version",
        object_id=str(version.pk),
        after_data=tariff_version_snapshot(version),
        request=request._request,
    )


class TariffCategoryListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = TariffCategoryReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.tariff_categories.create"
            if self.request.method == "POST"
            else "insurance.tariff_categories.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_tariff_categories_list",
        responses={200: TariffCategoryReadSerializer(many=True)},
    )
    def get(self, request: Request) -> Response:
        allowed = {"q", "is_active", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        queryset = TariffCategory.objects.all()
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
        return paginator.get_paginated_response(TariffCategoryReadSerializer(page, many=True).data)

    @extend_schema(
        operation_id="insurance_tariff_categories_create",
        request=TariffCategoryCreateSerializer,
        responses={201: TariffCategoryReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = TariffCategoryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            category = create_tariff_category(
                values=serializer.validated_data,
                actor=request.user,
            )
        except TariffDuplicate as exc:
            raise Conflict(str(exc)) from exc
        _record_category_event(
            request,
            action="insurance.tariff_category.created",
            category=category,
        )
        return Response(
            TariffCategoryReadSerializer(category).data,
            status=status.HTTP_201_CREATED,
        )


class TariffCategoryDetailView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = TariffCategoryReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.tariff_categories.update"
            if self.request.method == "PATCH"
            else "insurance.tariff_categories.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_tariff_categories_retrieve",
        responses={200: TariffCategoryReadSerializer},
    )
    def get(self, request: Request, category_id: UUID) -> Response:
        return Response(TariffCategoryReadSerializer(_category_or_404(category_id)).data)

    @extend_schema(
        operation_id="insurance_tariff_categories_update",
        request=TariffCategoryUpdateSerializer,
        responses={200: TariffCategoryReadSerializer},
    )
    @transaction.atomic
    def patch(self, request: Request, category_id: UUID) -> Response:
        category = _category_or_404(category_id)
        serializer = TariffCategoryUpdateSerializer(
            instance=category,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        try:
            result = update_tariff_category(
                category_id,
                values=serializer.validated_data,
                actor=request.user,
            )
        except TariffDuplicate as exc:
            raise Conflict(str(exc)) from exc
        if result is None:
            raise Http404
        updated, before = result
        _record_category_event(
            request,
            action="insurance.tariff_category.updated",
            category=updated,
            before=before,
        )
        return Response(TariffCategoryReadSerializer(updated).data)


class TariffListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = TariffReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.tariffs.create"
            if self.request.method == "POST"
            else "insurance.tariffs.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_tariffs_list",
        responses={200: TariffReadSerializer(many=True)},
    )
    def get(self, request: Request) -> Response:
        allowed = {"q", "category_id", "is_active", "page", "page_size", "include_current_version"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        queryset = Tariff.objects.select_related("category").all()
        query = request.query_params.get("q", "").strip()
        if query:
            variants = "٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹كيىآأإة\u200c\u200d"
            standard = "01234567890123456789کییاااه  "
            tokens = query[:120].translate(str.maketrans(variants, standard)).split()[:8]
            if tokens:
                queryset = queryset.alias(
                    search_code=Func(
                        "code", Value(variants), Value(standard), function="TRANSLATE"
                    ),
                    search_name=Func(
                        "name", Value(variants), Value(standard), function="TRANSLATE"
                    ),
                )
                for token in tokens:
                    queryset = queryset.filter(
                        Q(search_code__icontains=token) | Q(search_name__icontains=token)
                    )
        category_id = request.query_params.get("category_id")
        if category_id:
            try:
                queryset = queryset.filter(category_id=UUID(category_id))
            except ValueError as exc:
                raise ValidationError({"category_id": "Enter a valid UUID."}) from exc
        active = request.query_params.get("is_active")
        if active is not None:
            if active not in {"true", "false"}:
                raise ValidationError({"is_active": "Use true or false."})
            queryset = queryset.filter(is_active=active == "true")
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        assert page is not None  # The bounded paginator always provides a page.
        rows = TariffReadSerializer(page, many=True).data
        include_version = request.query_params.get("include_current_version")
        if include_version not in (None, "true", "false"):
            raise ValidationError({"include_current_version": "Use true or false."})
        if include_version == "true":
            if not request.user.has_perm("insurance.tariff_versions.read"):
                raise PermissionDenied("Tariff version read permission is required.")
            today = clinic_localdate()
            effective = (
                TariffVersion.objects.select_related("tariff")
                .filter(tariff_id__in=[tariff.pk for tariff in page], valid_from__lte=today)
                .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today))
                .order_by("tariff_id", "-version_number")
            )
            by_tariff: dict[str, Any] = {}
            for version in effective:
                key = str(version.tariff_id)
                if key in by_tariff:
                    raise Conflict("More than one tariff version is valid on the current date.")
                by_tariff[key] = TariffVersionReadSerializer(version).data
            for row in rows:
                row["current_version"] = by_tariff.get(str(row["id"]))
        return paginator.get_paginated_response(rows)

    @extend_schema(
        operation_id="insurance_tariffs_create",
        request=TariffCreateSerializer,
        responses={201: TariffReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = TariffCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            tariff = create_tariff(values=serializer.validated_data, actor=request.user)
        except TariffReferenceUnavailable as exc:
            raise ValidationError({"category_id": str(exc)}) from exc
        except TariffDuplicate as exc:
            raise Conflict(str(exc)) from exc
        _record_tariff_event(
            request,
            action="insurance.tariff.created",
            tariff=tariff,
        )
        return Response(TariffReadSerializer(tariff).data, status=status.HTTP_201_CREATED)


class TariffDetailView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = TariffReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.tariffs.update"
            if self.request.method == "PATCH"
            else "insurance.tariffs.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_tariffs_retrieve",
        responses={200: TariffReadSerializer},
    )
    def get(self, request: Request, tariff_id: UUID) -> Response:
        return Response(TariffReadSerializer(_tariff_or_404(tariff_id)).data)

    @extend_schema(
        operation_id="insurance_tariffs_update",
        request=TariffUpdateSerializer,
        responses={200: TariffReadSerializer},
    )
    @transaction.atomic
    def patch(self, request: Request, tariff_id: UUID) -> Response:
        tariff = _tariff_or_404(tariff_id)
        serializer = TariffUpdateSerializer(
            instance=tariff,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        try:
            result = update_tariff(
                tariff_id,
                values=serializer.validated_data,
                actor=request.user,
            )
        except TariffReferenceUnavailable as exc:
            raise ValidationError({"category_id": str(exc)}) from exc
        except TariffStateConflict as exc:
            raise Conflict(str(exc)) from exc
        except TariffDuplicate as exc:
            raise Conflict(str(exc)) from exc
        if result is None:
            raise Http404
        updated, before = result
        _record_tariff_event(
            request,
            action="insurance.tariff.updated",
            tariff=updated,
            before=before,
        )
        return Response(TariffReadSerializer(updated).data)


class TariffVersionListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    serializer_class = TariffVersionReadSerializer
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
        responses={200: TariffVersionReadSerializer(many=True)},
    )
    def get(self, request: Request, tariff_id: UUID) -> Response:
        _tariff_or_404(tariff_id)
        allowed = {"page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        queryset = TariffVersion.objects.select_related("tariff").filter(tariff_id=tariff_id)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(TariffVersionReadSerializer(page, many=True).data)

    @extend_schema(
        operation_id="insurance_tariff_versions_create",
        request=TariffVersionCreateSerializer,
        responses={201: TariffVersionReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request, tariff_id: UUID) -> Response:
        serializer = TariffVersionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            version = create_tariff_version(
                tariff_id,
                values=serializer.validated_data,
                actor=request.user,
            )
        except TariffReferenceUnavailable as exc:
            raise ValidationError({"tariff_id": str(exc)}) from exc
        except TariffVersionOverlap as exc:
            raise Conflict(str(exc)) from exc
        _record_tariff_version_event(request, version=version)
        return Response(
            TariffVersionReadSerializer(version).data,
            status=status.HTTP_201_CREATED,
        )


class TariffVersionResolveView(APIView):
    permission_classes = [IsAuthenticated, HasInsurancePermissions]
    required_permission = "insurance.tariff_versions.read"
    serializer_class = TariffVersionReadSerializer

    @extend_schema(
        operation_id="insurance_tariff_version_resolve",
        responses={200: TariffVersionReadSerializer},
    )
    def get(self, request: Request, tariff_id: UUID) -> Response:
        unknown = set(request.query_params) - {"on"}
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        _tariff_or_404(tariff_id)
        date_value = request.query_params.get("on")
        effective_date = parse_date(date_value) if date_value else clinic_localdate()
        if effective_date is None:
            raise ValidationError({"on": "Enter a valid ISO date."})
        try:
            version = resolve_tariff_version(tariff_id, on_date=effective_date)
        except TariffVersionOverlap as exc:
            raise Conflict(str(exc)) from exc
        if version is None:
            raise Http404
        return Response(TariffVersionReadSerializer(version).data)
