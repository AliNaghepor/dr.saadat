"""Paginated referral groups eligible for a local claim batch."""

from uuid import UUID

from django.db.models import Count, Exists, OuterRef, Q, Subquery, Sum
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.application.claims import unclaimed_insurance_items
from dr_saadat.apps.insurance.models import InsuranceReferral
from dr_saadat.apps.patients.application.references import (
    get_claim_patient_labels,
    get_patient_physical_receipt_status,
    search_claim_patient_ids,
)
from dr_saadat.apps.patients.domain.normalization import normalize_digits


class ClaimQueuePatientSerializer(serializers.Serializer):
    full_name = serializers.CharField()
    file_number = serializers.CharField()


class ClaimQueueRowSerializer(serializers.Serializer):
    referral_id = serializers.UUIDField()
    referral_number = serializers.CharField()
    referral_issued_on = serializers.DateField(allow_null=True)
    patient_physical_receipt = serializers.DictField(
        child=serializers.BooleanField(), allow_null=True
    )
    patient = ClaimQueuePatientSerializer(allow_null=True)
    service_count = serializers.IntegerField()
    claimed_amount_rial = serializers.CharField()


class InsuranceClaimQueueView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = "insurance.claims.read"

    @extend_schema(
        operation_id="insurance_claim_queue",
        parameters=[
            OpenApiParameter("insurer_id", UUID, required=True),
            OpenApiParameter("page", int),
            OpenApiParameter("page_size", int),
            OpenApiParameter("q", str),
        ],
        responses=ClaimQueueRowSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        if not request.user.has_perm("patients.read") or is_reception(request.user):
            raise PermissionDenied("You do not have permission to read the insurance claim queue.")
        unknown = set(request.query_params) - {"insurer_id", "page", "page_size", "q"}
        if unknown:
            raise ValidationError({"query": "Unsupported claim queue filter."})
        try:
            insurer_id = UUID(request.query_params.get("insurer_id", ""))
        except ValueError as exc:
            raise ValidationError({"insurer_id": "Select an insurer."}) from exc

        items = unclaimed_insurance_items().filter(insurance_referral_id=OuterRef("pk"))
        grouped = (
            items.order_by()
            .values("insurance_referral_id")
            .annotate(service_count=Count("pk"), claimed_rial=Sum("insurance_share"))
        )
        referrals = (
            InsuranceReferral.objects.filter(insurer_id=insurer_id, sent_at__isnull=False)
            .filter(Exists(items))
            .annotate(
                service_count=Subquery(grouped.values("service_count")),
                claimed_rial=Subquery(grouped.values("claimed_rial")),
            )
            .order_by("sent_at", "pk")
        )
        query = normalize_digits(request.query_params.get("q", "")).strip()
        if len(query) > 100:
            raise ValidationError({"q": "The search is too long."})
        for term in query.split():
            referrals = referrals.filter(
                Q(referral_number__icontains=term)
                | Q(patient_id__in=search_claim_patient_ids(term))
            )
        paginator = BoundedPageNumberPagination()
        page = list(paginator.paginate_queryset(referrals, request, view=self) or [])
        patient_ids = {referral.patient_id for referral in page}
        patients = get_claim_patient_labels(patient_ids)
        physical_receipts = get_patient_physical_receipt_status(patient_ids)
        return paginator.get_paginated_response(
            [
                {
                    "referral_id": str(referral.pk),
                    "referral_number": referral.referral_number,
                    "referral_issued_on": referral.issued_on,
                    "patient_physical_receipt": physical_receipts.get(referral.patient_id),
                    "patient": patients.get(referral.patient_id),
                    "service_count": referral.service_count,
                    "claimed_amount_rial": str(referral.claimed_rial),
                }
                for referral in page
            ]
        )
