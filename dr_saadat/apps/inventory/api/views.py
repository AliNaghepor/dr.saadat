"""Permission-checked inventory catalogue, balances, and movement endpoints."""

from collections.abc import Mapping, Sequence
from typing import Any, NoReturn

from django.db.models import Q
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.inventory.api.serializers import (
    InventoryAdjustmentCreateSerializer,
    InventoryBalanceSerializer,
    InventoryItemCreateSerializer,
    InventoryItemReadSerializer,
    InventoryItemUpdateSerializer,
    InventoryMovementCreateSerializer,
    InventoryMovementReadSerializer,
    InventoryTransferCreateSerializer,
    InventoryUnitSerializer,
    InventoryWarehouseSerializer,
    TreatmentConsumptionCreateSerializer,
)
from dr_saadat.apps.inventory.application.commands import (
    InventoryInputInvalid,
    InventoryReferenceUnavailable,
    InventoryStateConflict,
    consume_material_for_treatment,
    create_inventory_item,
    create_inventory_unit,
    create_inventory_warehouse,
    deactivate_inventory_item,
    list_inventory_balances,
    list_inventory_movements,
    record_stock_movement,
    transfer_stock_between_warehouses,
    update_inventory_item,
)
from dr_saadat.apps.inventory.models import (
    InventoryItem,
    InventoryMovement,
    InventoryUnit,
    InventoryWarehouse,
)


class HasInventoryPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permission", "")
        if not required or not request.user.has_perm(required):
            return False
        if getattr(view, "requires_treatment_access", False):
            return request.user.has_perm("patients.read") and request.user.has_perm(
                "treatments.read"
            )
        return True


def _int_filter(request: Request, name: str) -> int | None:
    raw = request.query_params.get(name)
    if raw is None:
        return None
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValidationError({name: "A positive integer is required."}) from exc
    if value < 1:
        raise ValidationError({name: "A positive integer is required."})
    return value


def _handle_command_error(exc: Exception) -> NoReturn:
    if isinstance(exc, InventoryReferenceUnavailable):
        raise Http404 from exc
    if isinstance(exc, InventoryStateConflict):
        raise Conflict(str(exc)) from exc
    if isinstance(exc, InventoryInputInvalid):
        raise ValidationError({"inventory": str(exc)}) from exc
    raise exc


class InventoryUnitListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInventoryPermission)

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "inventory.unit.manage" if self.request.method == "POST" else "inventory.unit.view"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="inventory_units_list", responses=InventoryUnitSerializer(many=True)
    )
    def get(self, request: Request) -> Response:
        return Response(InventoryUnitSerializer(InventoryUnit.objects.all(), many=True).data)

    @extend_schema(
        operation_id="inventory_units_create",
        request=InventoryUnitSerializer,
        responses=InventoryUnitSerializer,
    )
    def post(self, request: Request) -> Response:
        serializer = InventoryUnitSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            unit = create_inventory_unit(
                code=values["code"],
                name=values["name"],
                decimal_places=values["decimal_places"],
                actor=request.user,
            )
        except (InventoryStateConflict, InventoryInputInvalid) as exc:
            _handle_command_error(exc)
        return Response(InventoryUnitSerializer(unit).data, status=status.HTTP_201_CREATED)


class InventoryWarehouseListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInventoryPermission)

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "inventory.warehouse.manage"
            if self.request.method == "POST"
            else "inventory.warehouse.view"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="inventory_warehouses_list", responses=InventoryWarehouseSerializer(many=True)
    )
    def get(self, request: Request) -> Response:
        allowed = {"include_inactive"}
        if set(request.query_params) - allowed:
            raise ValidationError({"query": "Unsupported warehouse filter."})
        include_inactive = request.query_params.get("include_inactive", "false")
        if include_inactive not in {"true", "false"}:
            raise ValidationError({"include_inactive": "Use true or false."})
        queryset = InventoryWarehouse.objects.all()
        if include_inactive != "true":
            queryset = queryset.filter(is_active=True)
        return Response(InventoryWarehouseSerializer(queryset, many=True).data)

    @extend_schema(
        operation_id="inventory_warehouses_create",
        request=InventoryWarehouseSerializer,
        responses=InventoryWarehouseSerializer,
    )
    def post(self, request: Request) -> Response:
        serializer = InventoryWarehouseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            warehouse = create_inventory_warehouse(
                code=values["code"],
                name=values["name"],
                description=values.get("description", ""),
                actor=request.user,
            )
        except (InventoryStateConflict, InventoryReferenceUnavailable) as exc:
            _handle_command_error(exc)
        return Response(
            InventoryWarehouseSerializer(warehouse).data,
            status=status.HTTP_201_CREATED,
        )


class InventoryItemListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInventoryPermission)

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "inventory.item.manage" if self.request.method == "POST" else "inventory.catalog.view"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="inventory_items_list", responses=InventoryItemReadSerializer(many=True)
    )
    def get(self, request: Request) -> Response:
        allowed = {"search", "category_code", "include_inactive", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        queryset = InventoryItem.objects.select_related("unit")
        include_inactive = request.query_params.get("include_inactive", "false")
        if include_inactive not in {"true", "false"}:
            raise ValidationError({"include_inactive": "Use true or false."})
        if include_inactive != "true":
            queryset = queryset.filter(is_active=True)
        if request.query_params.get("search"):
            search = request.query_params["search"].strip()
            if len(search) > 120:
                raise ValidationError({"search": "Search must be at most 120 characters."})
            queryset = queryset.filter(Q(name__icontains=search) | Q(code__icontains=search))
        if request.query_params.get("category_code"):
            queryset = queryset.filter(category_code=request.query_params["category_code"])
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset.distinct(), request, view=self)
        return paginator.get_paginated_response(InventoryItemReadSerializer(page, many=True).data)

    @extend_schema(
        operation_id="inventory_items_create",
        request=InventoryItemCreateSerializer,
        responses=InventoryItemReadSerializer,
    )
    def post(self, request: Request) -> Response:
        serializer = InventoryItemCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            item = create_inventory_item(
                code=values["code"],
                name=values["name"],
                category_code=values["category_code"],
                category_label=values.get("category_label", ""),
                unit_id=values["unit_id"],
                reorder_threshold=values["reorder_threshold"],
                actor=request.user,
                opening_warehouse_id=values.get("opening_warehouse_id"),
                opening_quantity=values["opening_quantity"],
                opening_date=values.get("opening_date"),
                opening_reason=values.get("opening_reason", ""),
                opening_idempotency_key=values.get("opening_idempotency_key"),
            )
        except (
            InventoryInputInvalid,
            InventoryReferenceUnavailable,
            InventoryStateConflict,
        ) as exc:
            _handle_command_error(exc)
        return Response(InventoryItemReadSerializer(item).data, status=status.HTTP_201_CREATED)


class InventoryItemDetailView(APIView):
    serializer_class = InventoryItemReadSerializer
    permission_classes = (IsAuthenticated, HasInventoryPermission)

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = "inventory.item.manage"
        return super().get_permissions()

    @extend_schema(
        operation_id="inventory_item_update",
        request=InventoryItemUpdateSerializer,
        responses=InventoryItemReadSerializer,
    )
    def patch(self, request: Request, item_id: int) -> Response:
        serializer = InventoryItemUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            item = update_inventory_item(
                item_id, values=serializer.validated_data, actor=request.user
            )
        except (InventoryReferenceUnavailable, InventoryStateConflict) as exc:
            _handle_command_error(exc)
        return Response(InventoryItemReadSerializer(item).data)

    @extend_schema(
        operation_id="inventory_item_deactivate",
        request=None,
        responses=InventoryItemReadSerializer,
    )
    def post(self, request: Request, item_id: int) -> Response:
        if request.data:
            raise ValidationError({"body": "This operation does not accept a request body."})
        try:
            item = deactivate_inventory_item(item_id, actor=request.user)
        except (InventoryReferenceUnavailable, InventoryStateConflict) as exc:
            _handle_command_error(exc)
        return Response(InventoryItemReadSerializer(item).data)


class InventoryBalanceListView(APIView):
    permission_classes = (IsAuthenticated, HasInventoryPermission)
    required_permission = "inventory.stock.view"

    @extend_schema(
        operation_id="inventory_balances_list", responses=InventoryBalanceSerializer(many=True)
    )
    def get(self, request: Request) -> Response:
        allowed = {"item_id", "warehouse_id", "low_stock_only", "stock_state", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        low_stock = request.query_params.get("low_stock_only", "false")
        if low_stock not in {"true", "false"}:
            raise ValidationError({"low_stock_only": "Use true or false."})
        stock_state = request.query_params.get("stock_state")
        if stock_state not in {None, "low", "depleted"}:
            raise ValidationError({"stock_state": "Use low or depleted."})
        queryset = list_inventory_balances(
            item_id=_int_filter(request, "item_id"),
            warehouse_id=_int_filter(request, "warehouse_id"),
            low_stock_only=low_stock == "true",
            stock_state=stock_state,
        )
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(InventoryBalanceSerializer(page, many=True).data)


class InventoryMovementListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInventoryPermission)

    def get_permissions(self) -> Sequence[Any]:
        if self.request.method == "POST":
            payload = self.request.data
            kind = payload.get("kind") if isinstance(payload, Mapping) else None
            self.required_permission = (
                "inventory.stock.receive"
                if kind == InventoryMovement.Kind.INBOUND
                else "inventory.stock.issue"
            )
        else:
            self.required_permission = "inventory.stock.view"
        return super().get_permissions()

    @extend_schema(
        operation_id="inventory_movements_list",
        responses=InventoryMovementReadSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        allowed = {"item_id", "warehouse_id", "kind", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        kind = request.query_params.get("kind")
        if kind and kind not in InventoryMovement.Kind.values:
            raise ValidationError({"kind": "Unsupported movement kind."})
        queryset = list_inventory_movements(
            item_id=_int_filter(request, "item_id"),
            warehouse_id=_int_filter(request, "warehouse_id"),
            kind=kind,
        )
        if is_reception(request.user):
            queryset = queryset.exclude(
                Q(treatment_item__hidden_from_reception=True)
                | Q(treatment_item__insurance_only=True)
            )
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            InventoryMovementReadSerializer(page, many=True).data
        )

    @extend_schema(
        operation_id="inventory_movements_create",
        request=InventoryMovementCreateSerializer,
        responses=InventoryMovementReadSerializer,
    )
    def post(self, request: Request) -> Response:
        serializer = InventoryMovementCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            movement = record_stock_movement(
                item_id=values["item_id"],
                warehouse_id=values["warehouse_id"],
                kind=values["kind"],
                quantity=values["quantity"],
                movement_date=values["movement_date"],
                reason=values["reason"],
                idempotency_key=values["idempotency_key"],
                actor=request.user,
            )
        except (
            InventoryInputInvalid,
            InventoryReferenceUnavailable,
            InventoryStateConflict,
        ) as exc:
            _handle_command_error(exc)
        return Response(
            InventoryMovementReadSerializer(movement).data,
            status=status.HTTP_201_CREATED,
        )


class InventoryStockAdjustmentCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInventoryPermission)
    required_permission = "inventory.stock.adjust"

    @extend_schema(
        operation_id="inventory_stock_adjustment_create",
        request=InventoryAdjustmentCreateSerializer,
        responses=InventoryMovementReadSerializer,
    )
    def post(self, request: Request) -> Response:
        serializer = InventoryAdjustmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            movement = record_stock_movement(
                item_id=values["item_id"],
                warehouse_id=values["warehouse_id"],
                kind=InventoryMovement.Kind.ADJUSTMENT,
                quantity=values["quantity"],
                movement_date=values["movement_date"],
                reason=values["reason"],
                idempotency_key=values["idempotency_key"],
                actor=request.user,
                adjustment_direction=values["direction"],
            )
        except (
            InventoryInputInvalid,
            InventoryReferenceUnavailable,
            InventoryStateConflict,
        ) as exc:
            _handle_command_error(exc)
        return Response(
            InventoryMovementReadSerializer(movement).data,
            status=status.HTTP_201_CREATED,
        )


class InventoryTransferCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInventoryPermission)
    required_permission = "inventory.stock.transfer"

    @extend_schema(
        operation_id="inventory_transfer_create",
        request=InventoryTransferCreateSerializer,
        responses=InventoryMovementReadSerializer(many=True),
    )
    def post(self, request: Request) -> Response:
        serializer = InventoryTransferCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            transfer = transfer_stock_between_warehouses(
                item_id=values["item_id"],
                from_warehouse_id=values["from_warehouse_id"],
                to_warehouse_id=values["to_warehouse_id"],
                quantity=values["quantity"],
                transfer_date=values["transfer_date"],
                reason=values["reason"],
                idempotency_key=values["idempotency_key"],
                actor=request.user,
            )
        except (
            InventoryInputInvalid,
            InventoryReferenceUnavailable,
            InventoryStateConflict,
        ) as exc:
            _handle_command_error(exc)
        movements = transfer.movements.select_related(
            "item", "warehouse", "actor", "treatment_item"
        ).order_by("kind")
        return Response(
            InventoryMovementReadSerializer(movements, many=True).data,
            status=status.HTTP_201_CREATED,
        )


class TreatmentMaterialConsumptionCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInventoryPermission)
    required_permission = "inventory.stock.consume_for_treatment"
    requires_treatment_access = True

    @extend_schema(
        operation_id="inventory_treatment_consumption_create",
        request=TreatmentConsumptionCreateSerializer,
        responses=InventoryMovementReadSerializer,
    )
    def post(self, request: Request) -> Response:
        serializer = TreatmentConsumptionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            movement = consume_material_for_treatment(
                treatment_item_id=values["treatment_item_id"],
                item_id=values["item_id"],
                warehouse_id=values["warehouse_id"],
                quantity=values["quantity"],
                movement_date=values["movement_date"],
                reason=values["reason"],
                idempotency_key=values["idempotency_key"],
                actor=request.user,
            )
        except (
            InventoryInputInvalid,
            InventoryReferenceUnavailable,
            InventoryStateConflict,
        ) as exc:
            _handle_command_error(exc)
        return Response(
            InventoryMovementReadSerializer(movement).data,
            status=status.HTTP_201_CREATED,
        )
