from django.urls import path

from dr_saadat.apps.workforce.api.payroll_printing import (
    DoctorCommissionPrintView,
    PayrollStatementPrintView,
)
from dr_saadat.apps.workforce.api.payroll_views import (
    DoctorCommissionAccrualGenerateView,
    DoctorCommissionPaymentCreateView,
    DoctorCommissionPaymentReversalView,
    DoctorCommissionRateListCreateView,
    PayrollAdjustmentCreateView,
    PayrollPaymentCreateView,
    PayrollPeriodIssueView,
    PayrollPeriodListCreateView,
    PayrollStatementCorrectionView,
    PayrollStatementListView,
    StaffAdvanceListCreateView,
    StaffAdvanceRepaymentCreateView,
    StaffCompensationTermListCreateView,
    StaffShiftListCreateView,
    StaffShiftVoidView,
)
from dr_saadat.apps.workforce.api.staff_views import (
    StaffMemberDetailView,
    StaffMemberListCreateView,
)

urlpatterns = [
    path(
        "payroll/statements/<uuid:statement_id>/print/",
        PayrollStatementPrintView.as_view(),
        name="payroll-statement-print",
    ),
    path(
        "payroll/doctor-commission/<uuid:doctor_id>/print/",
        DoctorCommissionPrintView.as_view(),
        name="doctor-commission-print",
    ),
    path(
        "compensation-terms/",
        StaffCompensationTermListCreateView.as_view(),
        name="staff-compensation-term-list-create",
    ),
    path("shifts/", StaffShiftListCreateView.as_view(), name="staff-shift-list-create"),
    path("shifts/<uuid:shift_id>/void/", StaffShiftVoidView.as_view(), name="staff-shift-void"),
    path(
        "payroll/adjustments/",
        PayrollAdjustmentCreateView.as_view(),
        name="payroll-adjustment-create",
    ),
    path(
        "payroll/periods/",
        PayrollPeriodListCreateView.as_view(),
        name="payroll-period-list-create",
    ),
    path(
        "payroll/periods/<uuid:period_id>/issue/",
        PayrollPeriodIssueView.as_view(),
        name="payroll-period-issue",
    ),
    path(
        "payroll/statements/",
        PayrollStatementListView.as_view(),
        name="payroll-statement-list",
    ),
    path(
        "payroll/statements/<uuid:statement_id>/payments/",
        PayrollPaymentCreateView.as_view(),
        name="payroll-payment-create",
    ),
    path(
        "payroll/statements/<uuid:statement_id>/corrections/",
        PayrollStatementCorrectionView.as_view(),
        name="payroll-statement-correction",
    ),
    path(
        "payroll/doctor-commission/rates/",
        DoctorCommissionRateListCreateView.as_view(),
        name="doctor-commission-rates",
    ),
    path(
        "payroll/doctor-commission/accruals/",
        DoctorCommissionAccrualGenerateView.as_view(),
        name="doctor-commission-accruals",
    ),
    path(
        "payroll/doctor-commission/payments/",
        DoctorCommissionPaymentCreateView.as_view(),
        name="doctor-commission-payment-create",
    ),
    path(
        "payroll/doctor-commission/payments/<uuid:payment_id>/reversals/",
        DoctorCommissionPaymentReversalView.as_view(),
        name="doctor-commission-payment-reversal",
    ),
    path(
        "payroll/advances/",
        StaffAdvanceListCreateView.as_view(),
        name="staff-advance-list-create",
    ),
    path(
        "payroll/advances/<uuid:advance_id>/repayments/",
        StaffAdvanceRepaymentCreateView.as_view(),
        name="staff-advance-repayment-create",
    ),
    path("", StaffMemberListCreateView.as_view(), name="staff-list-create"),
    path("<uuid:staff_id>/", StaffMemberDetailView.as_view(), name="staff-detail"),
]
