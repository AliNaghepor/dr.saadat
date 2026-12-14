"""Versioned treatment API routes."""

from django.urls import path

from dr_saadat.apps.treatments.api.laboratory_views import (
    LaboratoryOrderDetailView,
    LaboratoryOrderListCreateView,
)
from dr_saadat.apps.treatments.api.views import (
    DentalNotationPreferenceView,
    PatientToothChartView,
    PatientToothStatusHistoryView,
    PatientToothStatusView,
    PatientToothSurfaceStatusHistoryView,
    PatientToothSurfaceStatusView,
    ToothCatalogView,
    TreatmentItemDetailView,
    TreatmentItemListCreateView,
    TreatmentSessionDetailView,
    TreatmentSessionHistoryView,
    TreatmentSessionListCreateView,
)

urlpatterns = [
    path("laboratory-orders/", LaboratoryOrderListCreateView.as_view(), name="laboratory-orders"),
    path(
        "laboratory-orders/<uuid:order_id>/",
        LaboratoryOrderDetailView.as_view(),
        name="laboratory-order-detail",
    ),
    path(
        "sessions/",
        TreatmentSessionListCreateView.as_view(),
        name="treatment-session-list-create",
    ),
    path(
        "sessions/<uuid:session_id>/",
        TreatmentSessionDetailView.as_view(),
        name="treatment-session-detail",
    ),
    path(
        "sessions/<uuid:session_id>/items/",
        TreatmentItemListCreateView.as_view(),
        name="treatment-session-items",
    ),
    path(
        "sessions/<uuid:session_id>/history/",
        TreatmentSessionHistoryView.as_view(),
        name="treatment-session-history",
    ),
    path("items/<uuid:item_id>/", TreatmentItemDetailView.as_view(), name="treatment-item-detail"),
    path("teeth/", ToothCatalogView.as_view(), name="tooth-catalog"),
    path(
        "preferences/dental-notation/",
        DentalNotationPreferenceView.as_view(),
        name="dental-notation-preference",
    ),
    path(
        "patients/<uuid:patient_id>/tooth-chart/",
        PatientToothChartView.as_view(),
        name="patient-tooth-chart",
    ),
    path(
        "patients/<uuid:patient_id>/teeth/<str:fdi_code>/status/",
        PatientToothStatusView.as_view(),
        name="patient-tooth-status",
    ),
    path(
        "patients/<uuid:patient_id>/teeth/<str:fdi_code>/surfaces/<str:surface_code>/status/",
        PatientToothSurfaceStatusView.as_view(),
        name="patient-tooth-surface-status",
    ),
    path(
        "patients/<uuid:patient_id>/teeth/<str:fdi_code>/surfaces/<str:surface_code>/history/",
        PatientToothSurfaceStatusHistoryView.as_view(),
        name="patient-tooth-surface-status-history",
    ),
    path(
        "patients/<uuid:patient_id>/teeth/<str:fdi_code>/history/",
        PatientToothStatusHistoryView.as_view(),
        name="patient-tooth-status-history",
    ),
]
