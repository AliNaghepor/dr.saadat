from django.urls import path

from dr_saadat.apps.insurance.api.views import (
    InsuranceContractActivateView,
    InsuranceContractDetailView,
    InsuranceContractListCreateView,
    InsurerDetailView,
    InsurerListCreateView,
)

urlpatterns = [
    path("insurers/", InsurerListCreateView.as_view(), name="insurer-list-create"),
    path("insurers/<uuid:insurer_id>/", InsurerDetailView.as_view(), name="insurer-detail"),
    path(
        "contracts/",
        InsuranceContractListCreateView.as_view(),
        name="insurance-contract-list-create",
    ),
    path(
        "contracts/<uuid:contract_id>/",
        InsuranceContractDetailView.as_view(),
        name="insurance-contract-detail",
    ),
    path(
        "contracts/<uuid:contract_id>/activate/",
        InsuranceContractActivateView.as_view(),
        name="insurance-contract-activate",
    ),
]
