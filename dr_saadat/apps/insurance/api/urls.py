from django.urls import path

from dr_saadat.apps.insurance.api.claim_queue_views import InsuranceClaimQueueView
from dr_saadat.apps.insurance.api.claim_views import (
    InsuranceClaimBatchDetailView,
    InsuranceClaimBatchListCreateView,
    InsuranceClaimBatchReviewView,
    InsuranceClaimPrintPatientView,
    InsuranceReceiptListCreateView,
)
from dr_saadat.apps.insurance.api.mapping_views import (
    TariffInsuranceMappingDetailView,
    TariffInsuranceMappingListCreateView,
)
from dr_saadat.apps.insurance.api.referral_views import (
    InsuranceReferralDetailView,
    InsuranceReferralHistoryView,
    InsuranceReferralListCreateView,
)
from dr_saadat.apps.insurance.api.service_views import (
    InsuranceServiceDetailView,
    InsuranceServiceListCreateView,
)
from dr_saadat.apps.insurance.api.tariff_item_search import InsuranceTariffItemSearchView
from dr_saadat.apps.insurance.api.tariff_version_views import (
    InsuranceTariffVersionDetailView,
    InsuranceTariffVersionListCreateView,
    InsuranceTariffVersionStatusView,
)
from dr_saadat.apps.insurance.api.views import (
    InsuranceContractActivateView,
    InsuranceContractDetailView,
    InsuranceContractListCreateView,
    InsurerDetailView,
    InsurerListCreateView,
    TariffCategoryDetailView,
    TariffCategoryListCreateView,
    TariffDetailView,
    TariffListCreateView,
    TariffVersionListCreateView,
    TariffVersionResolveView,
)

urlpatterns = [
    path("claims/queue/", InsuranceClaimQueueView.as_view(), name="insurance-claim-queue"),
    path(
        "tariff-items/",
        InsuranceTariffItemSearchView.as_view(),
        name="insurance-tariff-item-search",
    ),
    path(
        "claims/batches/",
        InsuranceClaimBatchListCreateView.as_view(),
        name="insurance-claim-batch-list-create",
    ),
    path(
        "claims/batches/<uuid:batch_id>/",
        InsuranceClaimBatchDetailView.as_view(),
        name="insurance-claim-batch-detail",
    ),
    path(
        "claims/batches/<uuid:batch_id>/review/",
        InsuranceClaimBatchReviewView.as_view(),
        name="insurance-claim-batch-review",
    ),
    path(
        "claims/batches/<uuid:batch_id>/referrals/<uuid:referral_id>/print-patient/",
        InsuranceClaimPrintPatientView.as_view(),
        name="insurance-claim-print-patient",
    ),
    path(
        "receipts/",
        InsuranceReceiptListCreateView.as_view(),
        name="insurance-receipt-list-create",
    ),
    path(
        "insurers/<uuid:insurer_id>/tariff-versions/",
        InsuranceTariffVersionListCreateView.as_view(),
        name="insurance-insurer-tariff-version-list-create",
    ),
    path(
        "insurers/<uuid:insurer_id>/tariff-versions/<uuid:version_id>/status/",
        InsuranceTariffVersionStatusView.as_view(),
        name="insurance-insurer-tariff-version-status",
    ),
    path(
        "insurers/<uuid:insurer_id>/tariff-versions/<uuid:version_id>/",
        InsuranceTariffVersionDetailView.as_view(),
        name="insurance-insurer-tariff-version-detail",
    ),
    path(
        "referrals/",
        InsuranceReferralListCreateView.as_view(),
        name="insurance-referral-list-create",
    ),
    path(
        "referrals/<uuid:referral_id>/",
        InsuranceReferralDetailView.as_view(),
        name="insurance-referral-detail",
    ),
    path(
        "referrals/<uuid:referral_id>/submit/",
        InsuranceReferralDetailView.as_view(),
        name="insurance-referral-submit",
    ),
    path(
        "referrals/<uuid:referral_id>/revert/",
        InsuranceReferralDetailView.as_view(),
        name="insurance-referral-revert",
    ),
    path(
        "referrals/<uuid:referral_id>/history/",
        InsuranceReferralHistoryView.as_view(),
        name="insurance-referral-history",
    ),
    path(
        "tariff-mappings/",
        TariffInsuranceMappingListCreateView.as_view(),
        name="tariff-insurance-mapping-list-create",
    ),
    path(
        "tariff-mappings/<uuid:mapping_id>/",
        TariffInsuranceMappingDetailView.as_view(),
        name="tariff-insurance-mapping-detail",
    ),
    path(
        "services/", InsuranceServiceListCreateView.as_view(), name="insurance-service-list-create"
    ),
    path(
        "services/<uuid:service_id>/",
        InsuranceServiceDetailView.as_view(),
        name="insurance-service-detail",
    ),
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
    path(
        "tariff-categories/",
        TariffCategoryListCreateView.as_view(),
        name="tariff-category-list-create",
    ),
    path(
        "tariff-categories/<uuid:category_id>/",
        TariffCategoryDetailView.as_view(),
        name="tariff-category-detail",
    ),
    path("tariffs/", TariffListCreateView.as_view(), name="tariff-list-create"),
    path("tariffs/<uuid:tariff_id>/", TariffDetailView.as_view(), name="tariff-detail"),
    path(
        "tariffs/<uuid:tariff_id>/versions/",
        TariffVersionListCreateView.as_view(),
        name="tariff-version-list-create",
    ),
    path(
        "tariffs/<uuid:tariff_id>/version/",
        TariffVersionResolveView.as_view(),
        name="tariff-version-resolve",
    ),
]
