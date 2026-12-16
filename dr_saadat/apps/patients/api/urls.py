from django.urls import include, path

from dr_saadat.apps.finance.api.installment_payment_links import PatientInstallmentPaymentLinksView
from dr_saadat.apps.finance.api.installment_views import (
    PatientInstallmentCancelView,
    PatientInstallmentCapacityView,
    PatientInstallmentEligibleObligationsView,
    PatientInstallmentPlanCreateView,
    PatientInstallmentPlanPaymentView,
    PatientInstallmentScheduleListView,
)
from dr_saadat.apps.finance.api.patient_adjustment_views import (
    PatientDiscountCreateView,
    PatientZeroReceiptListCreateView,
)
from dr_saadat.apps.patients.api.printing import PatientPrintView
from dr_saadat.apps.patients.api.views import (
    PatientAssignmentDoctorListView,
    PatientChangeLookupView,
    PatientDetailView,
    PatientListCreateView,
    PatientMedicalView,
    PatientOptionDetailView,
    PatientOptionListCreateView,
    PatientOrganizationHistoryView,
    PatientPrimaryDoctorHistoryView,
)

urlpatterns = [
    path(
        "<uuid:patient_id>/installment-payment-links/",
        PatientInstallmentPaymentLinksView.as_view(),
        name="patient-installment-payment-links",
    ),
    path(
        "<uuid:patient_id>/discounts/",
        PatientDiscountCreateView.as_view(),
        name="patient-discount-create",
    ),
    path(
        "<uuid:patient_id>/zero-receipts/",
        PatientZeroReceiptListCreateView.as_view(),
        name="patient-zero-receipts",
    ),
    path(
        "<uuid:patient_id>/installments/capacity/",
        PatientInstallmentCapacityView.as_view(),
        name="patient-installment-capacity",
    ),
    path(
        "<uuid:patient_id>/installments/eligible-obligations/",
        PatientInstallmentEligibleObligationsView.as_view(),
        name="patient-installment-eligible-obligations",
    ),
    path(
        "<uuid:patient_id>/installments/create/",
        PatientInstallmentPlanCreateView.as_view(),
        name="patient-installment-plan-create",
    ),
    path(
        "<uuid:patient_id>/installments/<uuid:plan_id>/installments/<uuid:installment_id>/cancel/",
        PatientInstallmentCancelView.as_view(),
        name="patient-installment-cancel",
    ),
    path(
        "<uuid:patient_id>/installments/<uuid:plan_id>/pay/",
        PatientInstallmentPlanPaymentView.as_view(),
        name="patient-installment-plan-pay",
    ),
    path(
        "<uuid:patient_id>/installments/",
        PatientInstallmentScheduleListView.as_view(),
        name="patient-installment-schedules",
    ),
    path("<uuid:patient_id>/print/", PatientPrintView.as_view(), name="patient-print"),
    path("", PatientListCreateView.as_view(), name="patient-list-create"),
    path(
        "assignment-doctors/",
        PatientAssignmentDoctorListView.as_view(),
        name="patient-assignment-doctors",
    ),
    path("options/", PatientOptionListCreateView.as_view(), name="patient-options"),
    path("<uuid:patient_id>/documents/", include("dr_saadat.apps.documents.api.urls")),
    path(
        "options/<int:option_id>/",
        PatientOptionDetailView.as_view(),
        name="patient-option-detail",
    ),
    path(
        "<uuid:patient_id>/primary-doctor-history/",
        PatientPrimaryDoctorHistoryView.as_view(),
        name="patient-primary-doctor-history",
    ),
    path(
        "<uuid:patient_id>/organization-history/",
        PatientOrganizationHistoryView.as_view(),
        name="patient-organization-history",
    ),
    path("<uuid:patient_id>/", PatientDetailView.as_view(), name="patient-detail"),
    path(
        "<uuid:patient_id>/changes/<str:operation_id>/",
        PatientChangeLookupView.as_view(),
        name="patient-change-lookup",
    ),
    path("<uuid:patient_id>/medical/", PatientMedicalView.as_view(), name="patient-medical"),
]
