from django.urls import path

from dr_saadat.apps.finance.api.debtors import DebtorsView
from dr_saadat.apps.finance.api.doctor_performance import DoctorPerformanceReportView
from dr_saadat.apps.finance.api.management_dashboard import ManagementDashboardView
from dr_saadat.apps.finance.api.organization_dues import OrganizationInstallmentDuesView
from dr_saadat.apps.finance.api.views import (
    CashboxAdjustmentCreateView,
    CashboxMovementListView,
    CashboxSummaryView,
    ClinicExpenseListCreateView,
    ClinicExpenseReversalCreateView,
    ClinicReportView,
    PatientPaymentCorrectionView,
    PatientPaymentListCreateView,
    PaymentBreakdownReportView,
    PaymentChannelDeactivateView,
    PaymentChannelListCreateView,
)

urlpatterns = [
    path("reports/dashboard/", ManagementDashboardView.as_view(), name="management-dashboard"),
    path("reports/debtors/", DebtorsView.as_view(), name="finance-debtors-report"),
    path(
        "installments/organization-dues/",
        OrganizationInstallmentDuesView.as_view(),
        name="finance-organization-installment-dues",
    ),
    path(
        "reports/doctor-performance/",
        DoctorPerformanceReportView.as_view(),
        name="doctor-performance-report",
    ),
    path(
        "reports/clinic/",
        ClinicReportView.as_view(),
        name="clinic-report-summary",
    ),
    path(
        "reports/payment-breakdown/",
        PaymentBreakdownReportView.as_view(),
        name="finance-payment-breakdown-report",
    ),
    path(
        "payment-channels/",
        PaymentChannelListCreateView.as_view(),
        name="finance-payment-channel-list-create",
    ),
    path(
        "payment-channels/<uuid:channel_id>/deactivate/",
        PaymentChannelDeactivateView.as_view(),
        name="finance-payment-channel-deactivate",
    ),
    path(
        "patient-payments/",
        PatientPaymentListCreateView.as_view(),
        name="finance-patient-payment-list-create",
    ),
    path(
        "patient-payments/<uuid:ledger_entry_id>/correction/",
        PatientPaymentCorrectionView.as_view(),
        name="finance-patient-payment-correction",
    ),
    path(
        "cashbox/",
        CashboxSummaryView.as_view(),
        name="finance-cashbox-summary",
    ),
    path(
        "cashbox/movements/",
        CashboxMovementListView.as_view(),
        name="finance-cashbox-movement-list",
    ),
    path(
        "cashbox/adjustments/",
        CashboxAdjustmentCreateView.as_view(),
        name="finance-cashbox-adjustment-create",
    ),
    path(
        "expenses/",
        ClinicExpenseListCreateView.as_view(),
        name="finance-expense-list-create",
    ),
    path(
        "expenses/<uuid:expense_id>/reversals/",
        ClinicExpenseReversalCreateView.as_view(),
        name="finance-expense-reversal-create",
    ),
]
