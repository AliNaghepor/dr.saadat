from django.urls import path

from dr_saadat.apps.finance.api.views import (
    CashboxAdjustmentCreateView,
    CashboxMovementListView,
    CashboxSummaryView,
    ClinicExpenseListCreateView,
    ClinicExpenseReversalCreateView,
    PatientPaymentListCreateView,
    PaymentChannelDeactivateView,
    PaymentChannelListCreateView,
)

urlpatterns = [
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
