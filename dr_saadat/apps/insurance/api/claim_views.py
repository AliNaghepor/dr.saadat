"""Permission-checked APIs for insurer claims, review, and receipts."""

from collections.abc import Sequence
from datetime import date
from typing import Any, Literal, overload
from uuid import UUID

from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q, QuerySet
from django.db.models.functions import Coalesce, TruncDate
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
    InsuranceClaimBatchDatesSerializer,
    InsuranceClaimBatchReadSerializer,
    InsuranceClaimBatchReviewSerializer,
    InsuranceClaimBatchWriteResultSerializer,
    InsuranceClaimPrintPatientSerializer,
    InsuranceReceiptCreateSerializer,
    InsuranceReceiptReadSerializer,
)
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.application.claims import (
    ClaimDuplicate,
    ClaimInputInvalid,
    ClaimReferenceUnavailable,
    ClaimStateConflict,
    create_claim_batch,
    record_insurance_receipt,
    review_claim_batch,
)
from dr_saadat.apps.insurance.models import (
    InsuranceClaimBatch,
    InsuranceClaimLine,
    InsuranceReceipt,
)
from dr_saadat.apps.patients.application.references import (
    get_claim_patient_labels,
    get_claim_print_patient,
    search_claim_patient_ids,
)


def _require_patient_read(request: Request) -> None:
    if not request.user.has_perm("patients.read"):
        raise PermissionDenied("You do not have permission to read patient-linked records.")


def _claim_batches() -> QuerySet[InsuranceClaimBatch]:
    return InsuranceClaimBatch.objects.select_related("insurer", "submitted_by").prefetch_related(
        "lines__referral", "lines__reviews"
    )


@overload
def _serialize_batches(
    batches: InsuranceClaimBatch, *, many: Literal[False] = False
) -> dict[str, Any]: ...


@overload
def _serialize_batches(
    batches: Sequence[InsuranceClaimBatch], *, many: Literal[True]
) -> list[dict[str, Any]]: ...


def _serialize_batches(
    batches: InsuranceClaimBatch | Sequence[InsuranceClaimBatch], *, many: bool = False
) -> dict[str, Any] | list[dict[str, Any]]:
    selected = [batches] if isinstance(batches, InsuranceClaimBatch) else list(batches)
    labels = get_claim_patient_labels({line.patient_id for b in selected for line in b.lines.all()})
    return InsuranceClaimBatchReadSerializer(
        selected if many else batches,
        many=many,
        context={"claim_patient_labels": labels},
    ).data


def _iso_day(raw: str, field: str) -> date:
    try:
        value = date.fromisoformat(raw)
    except ValueError as exc:
        raise ValidationError({field: "Enter a date as YYYY-MM-DD."}) from exc
    if value.isoformat() != raw:
        raise ValidationError({field: "Enter a date as YYYY-MM-DD."})
    return value


def _audit_claim_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    # The print/list presentation includes live patient names and file numbers.
    # Do not duplicate those identifiers in the append-only audit log.
    return {
        **snapshot,
        "lines": [
            {
                key: value
                for key, value in line.items()
                if key not in {"patient_name", "file_number"}
            }
            for line in snapshot["lines"]
        ],
    }


class InsuranceClaimBatchListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.claims.create" if self.request.method == "POST" else "insurance.claims.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_claim_batches_list",
        responses=InsuranceClaimBatchReadSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        _require_patient_read(request)
        allowed = {
            "insurer_id",
            "status",
            "page",
            "page_size",
            "q",
            "sent_from",
            "sent_until",
            "bucket",
        }
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        queryset = _claim_batches()
        insurer_id = request.query_params.get("insurer_id")
        if insurer_id:
            try:
                queryset = queryset.filter(insurer_id=UUID(insurer_id))
            except ValueError as exc:
                raise ValidationError({"insurer_id": "Enter a valid UUID."}) from exc
        q = " ".join(request.query_params.get("q", "").split()).translate(
            str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
        )
        if len(q) > 160:
            raise ValidationError({"q": "Search must be at most 160 characters."})
        if q:
            matching_lines = InsuranceClaimLine.objects.filter(batch_id=OuterRef("pk")).filter(
                Q(patient_id__in=search_claim_patient_ids(q))
                | Q(referral__referral_number__icontains=q)
            )
            queryset = queryset.filter(
                Q(batch_number__icontains=q)
                | Q(insurer__name__icontains=q)
                | Exists(matching_lines)
            )
        sent_from = request.query_params.get("sent_from")
        sent_until = request.query_params.get("sent_until")
        since = _iso_day(sent_from, "sent_from") if sent_from else None
        through = _iso_day(sent_until, "sent_until") if sent_until else None
        if since and through and since > through:
            raise ValidationError({"sent_until": "End date cannot be before start date."})
        if since or through:
            queryset = queryset.annotate(
                effective_sent_on=Coalesce("sent_on", TruncDate("submitted_at"))
            )
            if since:
                queryset = queryset.filter(effective_sent_on__gte=since)
            if through:
                queryset = queryset.filter(effective_sent_on__lte=through)
        status_value = request.query_params.get("status")
        if status_value:
            valid = {value for value, _ in InsuranceClaimBatch.Status.choices}
            if status_value not in valid:
                raise ValidationError({"status": "Unsupported claim batch status."})
            queryset = queryset.filter(status=status_value)
        bucket = request.query_params.get("bucket", "")
        if bucket not in {"", "pending", "accepted", "rejected"}:
            raise ValidationError({"bucket": "Unsupported review group."})
        pending_statuses = (
            InsuranceClaimBatch.Status.SUBMITTED,
            InsuranceClaimBatch.Status.PARTIALLY_REVIEWED,
        )
        approved_lines = InsuranceClaimLine.objects.filter(
            batch_id=OuterRef("pk"), approved_amount_rial__gt=0
        )
        queryset = queryset.annotate(has_approved_line=Exists(approved_lines))
        pending = Q(status__in=pending_statuses)
        groups = {
            "pending": pending,
            "accepted": ~pending & Q(has_approved_line=True),
            "rejected": ~pending & Q(has_approved_line=False),
        }
        counts = queryset.aggregate(
            total=Count("pk"),
            **{key: Count("pk", filter=condition) for key, condition in groups.items()},
        )
        if bucket:
            queryset = queryset.filter(groups[bucket])
        paginator = BoundedPageNumberPagination()
        page: list[InsuranceClaimBatch] | None = paginator.paginate_queryset(
            queryset, request, view=self
        )
        response = paginator.get_paginated_response(_serialize_batches(page or [], many=True))
        response.data["review_counts"] = counts
        return response

    @extend_schema(
        operation_id="insurance_claim_batches_create",
        request=InsuranceClaimBatchCreateSerializer,
        responses={201: InsuranceClaimBatchWriteResultSerializer},
    )
    @transaction.atomic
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
        snapshot = _serialize_batches(batch)
        event = record_event(
            actor=request.user,
            action="insurance.claim_batch.submitted",
            module="insurance",
            object_type="insurance_claim_batch",
            object_id=str(batch.pk),
            before_data=None,
            after_data=_audit_claim_snapshot(snapshot),
            request=request._request,
            tracking_prefix="INS",
        )
        return Response(
            {**snapshot, "tracking_code": event.tracking_code}, status=status.HTTP_201_CREATED
        )


class InsuranceClaimBatchDetailView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = "insurance.claims.read"

    def _get(self, batch_id: UUID) -> InsuranceClaimBatch:
        batch = _claim_batches().filter(pk=batch_id).first()
        if batch is None:
            raise Http404
        return batch

    @extend_schema(
        operation_id="insurance_claim_batches_retrieve",
        responses=InsuranceClaimBatchReadSerializer,
    )
    def get(self, request: Request, batch_id: UUID) -> Response:
        _require_patient_read(request)
        return Response(_serialize_batches(self._get(batch_id)))

    @extend_schema(
        operation_id="insurance_claim_batch_dates_update",
        request=InsuranceClaimBatchDatesSerializer,
        responses=InsuranceClaimBatchWriteResultSerializer,
    )
    @transaction.atomic
    def patch(self, request: Request, batch_id: UUID) -> Response:
        _require_patient_read(request)
        if not request.user.has_perm("insurance.claims.create"):
            raise PermissionDenied("You do not have permission to change insurance batch dates.")
        serializer = InsuranceClaimBatchDatesSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        batch = InsuranceClaimBatch.objects.select_for_update().filter(pk=batch_id).first()
        if batch is None:
            raise Http404
        before = {
            field: getattr(batch, field)
            for field, value in serializer.validated_data.items()
            if value != getattr(batch, field)
        }
        changed = {field: serializer.validated_data[field] for field in before}
        tracking_code = None
        if changed:
            for field, value in changed.items():
                setattr(batch, field, value)
            batch.save(update_fields=list(changed))
            event = record_event(
                actor=request.user,
                action="insurance.claim_batch.dates_updated",
                module="insurance",
                object_type="insurance_claim_batch",
                object_id=str(batch.pk),
                before_data=before,
                after_data=changed,
                request=request._request,
                tracking_prefix="INS",
            )
            tracking_code = event.tracking_code
        snapshot = _serialize_batches(self._get(batch_id))
        return Response({**snapshot, "tracking_code": tracking_code})


class InsuranceClaimPrintPatientView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = "insurance.claims.read"

    @extend_schema(
        operation_id="insurance_claim_referral_print_patient",
        responses=InsuranceClaimPrintPatientSerializer,
    )
    def get(self, request: Request, batch_id: UUID, referral_id: UUID) -> Response:
        _require_patient_read(request)
        line = InsuranceClaimLine.objects.filter(batch_id=batch_id, referral_id=referral_id).first()
        if line is None:
            raise Http404
        patient = get_claim_print_patient(line.patient_id)
        if patient is None:
            raise Http404
        return Response(
            InsuranceClaimPrintPatientSerializer(patient).data,
            headers={"Cache-Control": "private, no-store"},
        )


class InsuranceClaimBatchReviewView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = "insurance.claims.review"

    @extend_schema(
        operation_id="insurance_claim_batches_review",
        request=InsuranceClaimBatchReviewSerializer,
        responses=InsuranceClaimBatchWriteResultSerializer,
    )
    @transaction.atomic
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
        batch = _claim_batches().get(pk=batch.pk)
        after = _serialize_batches(batch)
        event = record_event(
            actor=request.user,
            action="insurance.claim_batch.reviewed",
            module="insurance",
            object_type="insurance_claim_batch",
            object_id=str(batch.pk),
            before_data=before,
            after_data=_audit_claim_snapshot(after),
            request=request._request,
            tracking_prefix="INS",
        )
        return Response({**after, "tracking_code": event.tracking_code})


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
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        queryset = InsuranceReceipt.objects.select_related(
            "insurer", "recorded_by"
        ).prefetch_related("allocations__claim_line__batch")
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
            receipt = record_insurance_receipt(values=serializer.validated_data, actor=request.user)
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
