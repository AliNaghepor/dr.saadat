"""Versioned inventory API routes."""

from django.urls import path

from dr_saadat.apps.inventory.api.views import (
    InventoryBalanceListView,
    InventoryItemDetailView,
    InventoryItemListCreateView,
    InventoryMovementListCreateView,
    InventoryStockAdjustmentCreateView,
    InventoryTransferCreateView,
    InventoryUnitListCreateView,
    InventoryWarehouseListCreateView,
    TreatmentMaterialConsumptionCreateView,
)

urlpatterns = [
    path("units/", InventoryUnitListCreateView.as_view(), name="inventory-unit-list-create"),
    path(
        "warehouses/",
        InventoryWarehouseListCreateView.as_view(),
        name="inventory-warehouse-list-create",
    ),
    path("items/", InventoryItemListCreateView.as_view(), name="inventory-item-list-create"),
    path(
        "items/<int:item_id>/",
        InventoryItemDetailView.as_view(),
        name="inventory-item-detail",
    ),
    path("balances/", InventoryBalanceListView.as_view(), name="inventory-balance-list"),
    path(
        "movements/",
        InventoryMovementListCreateView.as_view(),
        name="inventory-movement-list-create",
    ),
    path(
        "adjustments/",
        InventoryStockAdjustmentCreateView.as_view(),
        name="inventory-stock-adjustment-create",
    ),
    path("transfers/", InventoryTransferCreateView.as_view(), name="inventory-transfer-create"),
    path(
        "treatment-consumptions/",
        TreatmentMaterialConsumptionCreateView.as_view(),
        name="inventory-treatment-consumption-create",
    ),
]
