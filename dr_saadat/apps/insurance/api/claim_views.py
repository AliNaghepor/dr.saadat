"""Permission-checked API for claim batches and append-only insurer reviews."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.insurance.api.claim_serializers import (
    InsuranceClaimBatchCreateSerializer,
    InsuranceClaimBatchReadSerializer,
    InsuranceClaimReadSerializer,
    InsuranceClaimReviewCreateSerializer,
    InsuranceClaimReviewReadSerializer,
)
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.application.claims import (
    InsuranceClaimConflict,
    InsuranceClaimReferenceUnavailable,
    create_claim_batch,
    review_claim,
)
from dr_saadat.apps.insurance.models import InsuranceClaim, InsuranceClaimBatch


class InsuranceClaimBatchListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.claims.create"
            if self.request.method == "POST"
            else "insurance.claims.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_claim_batches_list",
        responses=InsuranceClaimBatchReadSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to read patient-linked records.")
        allowed = {"insurer_id", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        queryset = InsuranceClaimBatch.objects.select_related("insurer", "created_by").prefetch_related(
            "claims__reviews"
        )
        insurer_id = request.query_params.get("insurer_id")
        if insurer_id:
            try:
                UUID(insurer_id)
            except ValueError as exc:
                raise ValidationError({"insurer_id": "Enter a valid UUID."}) from exc
            queryset = queryset.filter(insurer_id=insurer_id)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(InsuranceClaimBatchReadSerializer(page, many=True).data)

    @extend_schema(
        operation_id="insurance_claim_batches_create",
        request=InsuranceClaimBatchCreateSerializer,
        responses={201: InsuranceClaimBatchReadSerializer, 200: InsuranceClaimBatchReadSerializer},
    )
    def post(self, request: Request) -> Response:
        if not request.user.has_perm("insurance.claims.read"):
            raise PermissionDenied("Claim creation also requires permission to read its response.")
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to create patient-linked records.")
        serializer = InsuranceClaimBatchCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            batch, created = create_claim_batch(
                insurer_id=serializer.validated_data["insurer_id"],
                submitted_on=serializer.validated_data["submitted_on"],
                treatment_item_ids=serializer.validated_data["treatment_item_ids"],
                idempotency_key=serializer.validated_data["idempotency_key"],
                notes=serializer.validated_data.get("notes", ""),
                actor=request.user,
                request=request._request,
            )
        except InsuranceClaimReferenceUnavailable as exc:
            raise ValidationError({"claim_batch": str(exc)}) from exc
        except InsuranceClaimConflict as exc:
            raise Conflict(str(exc)) from exc

        batch = (
            InsuranceClaimBatch.objects.select_related("insurer", "created_by")
            .prefetch_related("claims__reviews")
            .get(pk=batch.pk)
        )
        return Response(
            InsuranceClaimBatchReadSerializer(batch).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class InsuranceClaimBatchDetailView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = "insurance.claims.read"

    @extend_schema(
        operation_id="insurance_claim_batches_retrieve",
        responses=InsuranceClaimBatchReadSerializer,
    )
    def get(self, request: Request, batch_id: UUID) -> Response:
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to read patient-linked records.")
        batch = (
            InsuranceClaimBatch.objects.select_related("insurer", "created_by")
            .prefetch_related("claims__reviews__reviewed_by")
            .filter(pk=batch_id)
            .first()
        )
        if batch is None:
            raise Http404
        return Response(InsuranceClaimBatchReadSerializer(batch).data)


class InsuranceClaimReviewListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.claims.review"
            if self.request.method == "POST"
            else "insurance.claims.read"
        )
        return super().get_permissions()

    def get(self, request: Request, claim_id: UUID) -> Response:
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to read patient-linked records.")
        if not InsuranceClaim.objects.filter(pk=claim_id).exists():
            raise Http404
        reviews = InsuranceClaim.objects.get(pk=claim_id).reviews.select_related(
            "reviewed_by"
        ).order_by("review_number")
        return Response(InsuranceClaimReviewReadSerializer(reviews, many=True).data)

    @extend_schema(
        operation_id="insurance_claim_reviews_create",
        request=InsuranceClaimReviewCreateSerializer,
        responses={201: InsuranceClaimReadSerializer},
    )
    def post(self, request: Request, claim_id: UUID) -> Response:
        if not request.user.has_perm("insurance.claims.read"):
            raise PermissionDenied("Claim review also requires permission to read its result.")
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to review patient-linked records.")
        serializer = InsuranceClaimReviewCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            claim, review = review_claim(
                claim_id,
                accepted_amount_rial=serializer.validated_data["accepted_amount_rial"],
                rejected_amount_rial=serializer.validated_data["rejected_amount_rial"],
                reason=serializer.validated_data["reason"],
                actor=request.user,
                request=request._request,
            )
        except InsuranceClaimReferenceUnavailable as exc:
            raise Http404 from exc
        except InsuranceClaimConflict as exc:
            raise Conflict(str(exc)) from exc

        claim = InsuranceClaim.objects.prefetch_related("reviews__reviewed_by").get(pk=claim.pk)
        return Response(InsuranceClaimReadSerializer(claim).data, status=status.HTTP_201_CREATED)
