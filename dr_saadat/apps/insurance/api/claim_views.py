"""Permission-checked APIs for insurer claims, review, and receipts."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.db import IntegrityError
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
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.api.claim_serializers import (
    InsuranceClaimBatchCreateSerializer,
    InsuranceClaimBatchReadSerializer,
    InsuranceClaimBatchReviewSerializer,
    InsuranceReceiptCreateSerializer,
    InsuranceReceiptReadSerializer,
)
from dr_saadat.apps.insurance.application.claims import (
    ClaimDuplicate,
    ClaimInputInvalid,
    ClaimReferenceUnavailable,
    ClaimStateConflict,
    create_claim_batch,
    record_insurance_receipt,
    review_claim_batch,
)
from dr_saadat.apps.insurance.models import InsuranceClaimBatch, InsuranceReceipt


def _require_patient_read(request: Request) -> None:
    if not request.user.has_perm("patients.read"):
        raise PermissionDenied("You do not have permission to read patient-linked records.")


class InsuranceClaimBatchListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)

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
        _require_patient_read(request)
        allowed = {"insurer_id", "status", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported filters: {', '.join(sorted(unknown))}."}
            )
        queryset = InsuranceClaimBatch.objects.select_related("insurer").prefetch_related(
            "lines__referral", "lines__reviews"
        )
        insurer_id = request.query_params.get("insurer_id")
        if insurer_id:
            try:
                queryset = queryset.filter(insurer_id=UUID(insurer_id))
            except ValueError as exc:
                raise ValidationError({"insurer_id": "Enter a valid UUID."}) from exc
        status_value = request.query_params.get("status")
        if status_value:
            valid = {value for value, _ in InsuranceClaimBatch.Status.choices}
            if status_value not in valid:
                raise ValidationError({"status": "Unsupported claim batch status."})
            queryset = queryset.filter(status=status_value)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            InsuranceClaimBatchReadSerializer(page or [], many=True).data
        )

    @extend_schema(
        operation_id="insurance_claim_batches_create",
        request=InsuranceClaimBatchCreateSerializer,
        responses={201: InsuranceClaimBatchReadSerializer},
    )
    def post(self, request: Request) -> Response:
        _require_patient_read(request)
        serializer = InsuranceClaimBatchCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            batch = create_claim_batch(values=serializer.validated_data, actor=request.user)
        except ClaimReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        except ClaimInputInvalid as exc:
            raise ValidationError(str(exc)) from exc
        except ClaimStateConflict as exc:
            raise Conflict(str(exc)) from exc
        except ClaimDuplicate as exc:
            raise Conflict(str(exc)) from exc
        snapshot = InsuranceClaimBatchReadSerializer(batch).data
        record_event(
            actor=request.user,
            action="insurance.claim_batch.submitted",
            module="insurance",
            object_type="insurance_claim_batch",
            object_id=str(batch.pk),
            before_data=None,
            after_data=dict(snapshot),
            request=request._request,
        )
        return Response(snapshot, status=status.HTTP_201_CREATED)


class InsuranceClaimBatchDetailView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = "insurance.claims.read"

    def _get(self, batch_id: UUID) -> InsuranceClaimBatch:
        batch = (
            InsuranceClaimBatch.objects.select_related("insurer", "submitted_by", "created_by")
            .prefetch_related("lines__referral", "lines__reviews__reviewed_by")
            .filter(pk=batch_id)
            .first()
        )
        if batch is None:
            raise Http404
        return batch

    @extend_schema(
        operation_id="insurance_claim_batches_retrieve",
        responses=InsuranceClaimBatchReadSerializer,
    )
    def get(self, request: Request, batch_id: UUID) -> Response:
        _require_patient_read(request)
        return Response(InsuranceClaimBatchReadSerializer(self._get(batch_id)).data)


class InsuranceClaimBatchReviewView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = "insurance.claims.review"

    @extend_schema(
        operation_id="insurance_claim_batches_review",
        request=InsuranceClaimBatchReviewSerializer,
        responses=InsuranceClaimBatchReadSerializer,
    )
    def post(self, request: Request, batch_id: UUID) -> Response:
        _require_patient_read(request)
        serializer = InsuranceClaimBatchReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        before_batch = InsuranceClaimBatch.objects.filter(pk=batch_id).first()
        if before_batch is None:
            raise Http404
        before = {
            "status": before_batch.status,
            "batch_number": before_batch.batch_number,
        }
        try:
            batch = review_claim_batch(
                batch_id,
                decisions=serializer.validated_data["decisions"],
                actor=request.user,
            )
        except ClaimReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        except ClaimInputInvalid as exc:
            raise ValidationError(str(exc)) from exc
        except ClaimStateConflict as exc:
            raise Conflict(str(exc)) from exc
        if batch is None:
            raise Http404
        batch = InsuranceClaimBatch.objects.select_related("insurer").prefetch_related(
            "lines__referral", "lines__reviews"
        ).get(pk=batch.pk)
        after = InsuranceClaimBatchReadSerializer(batch).data
        record_event(
            actor=request.user,
            action="insurance.claim_batch.reviewed",
            module="insurance",
            object_type="insurance_claim_batch",
            object_id=str(batch.pk),
            before_data=before,
            after_data=dict(after),
            request=request._request,
        )
        return Response(after)


class InsuranceReceiptListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.receipts.create"
            if self.request.method == "POST"
            else "insurance.receipts.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_receipts_list",
        responses=InsuranceReceiptReadSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        _require_patient_read(request)
        allowed = {"insurer_id", "received_date", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported filters: {', '.join(sorted(unknown))}."}
            )
        queryset = InsuranceReceipt.objects.select_related("insurer", "recorded_by").prefetch_related(
            "allocations__claim_line__batch"
        )
        insurer_id = request.query_params.get("insurer_id")
        if insurer_id:
            try:
                queryset = queryset.filter(insurer_id=UUID(insurer_id))
            except ValueError as exc:
                raise ValidationError({"insurer_id": "Enter a valid UUID."}) from exc
        received_date = request.query_params.get("received_date")
        if received_date:
            queryset = queryset.filter(received_date=received_date)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            InsuranceReceiptReadSerializer(page or [], many=True).data
        )

    @extend_schema(
        operation_id="insurance_receipts_create",
        request=InsuranceReceiptCreateSerializer,
        responses={201: InsuranceReceiptReadSerializer},
    )
    def post(self, request: Request) -> Response:
        _require_patient_read(request)
        serializer = InsuranceReceiptCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            receipt = record_insurance_receipt(
                values=serializer.validated_data, actor=request.user
            )
        except ClaimReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        except ClaimInputInvalid as exc:
            raise ValidationError(str(exc)) from exc
        except ClaimStateConflict as exc:
            raise Conflict(str(exc)) from exc
        except ClaimDuplicate as exc:
            raise Conflict(str(exc)) from exc
        snapshot = InsuranceReceiptReadSerializer(receipt).data
        record_event(
            actor=request.user,
            action="insurance.receipt.recorded",
            module="insurance",
            object_type="insurance_receipt",
            object_id=str(receipt.pk),
            before_data=None,
            after_data=dict(snapshot),
            request=request._request,
        )
        return Response(snapshot, status=status.HTTP_201_CREATED)
