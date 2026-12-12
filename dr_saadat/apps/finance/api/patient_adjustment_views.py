"""Reasoned discounts and immutable zero receipts for a single patient."""

from typing import Any
from uuid import UUID

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.finance.application.cashbox import MAX_RIAL
from dr_saadat.apps.finance.application.ledger import (
    LedgerDuplicateSource,
    LedgerInputInvalid,
    ZeroReceiptDuplicateSource,
    ZeroReceiptInputInvalid,
    issue_patient_zero_receipt,
    post_patient_entry,
)
from dr_saadat.apps.finance.application.patient_summary import patient_summary
from dr_saadat.apps.finance.models import PatientAccount, PatientLedgerEntry, PatientZeroReceipt
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.patients.api.permissions import HasPatientPermissions
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.workdays.application.commands import assert_workday_open


class ReasonedAdjustmentSerializer(StrictSerializer):
    reason = serializers.CharField(min_length=1, max_length=500)
    source_key = serializers.CharField(min_length=1, max_length=128)


class PatientDiscountCreateSerializer(ReasonedAdjustmentSerializer):
    amount_rial = serializers.IntegerField(min_value=1, max_value=MAX_RIAL)


class PatientDiscountReadSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    amount_rial = serializers.IntegerField()
    reason = serializers.CharField()
    created_at = serializers.DateTimeField()


class ZeroReceiptReadSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    cash_amount_rial = serializers.IntegerField()
    card_amount_rial = serializers.IntegerField()
    net_amount_rial = serializers.IntegerField()
    reason = serializers.CharField()
    created_at = serializers.DateTimeField()


class ZeroReceiptPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = ZeroReceiptReadSerializer(many=True)


class PatientDiscountCreateView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = ("patients.read", "finance.apply_patient_discount")

    @extend_schema(operation_id="patient_discount_list")
    def get(self, request: Request, patient_id: UUID) -> Response:
        get_object_or_404(Patient, pk=patient_id)
        rows = PatientLedgerEntry.objects.filter(
            account__patient_id=patient_id,
            entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
        ).order_by("-created_at", "-pk")
        if is_reception(request.user) or not request.user.has_perm(
            "finance.patient_payment.history"
        ):
            rows = rows.filter(created_at__date=timezone.localdate())
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response(PatientDiscountReadSerializer(page, many=True).data)

    @extend_schema(
        operation_id="patient_discount_create",
        request=PatientDiscountCreateSerializer,
        responses={201: PatientDiscountReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request, patient_id: UUID) -> Response:
        serializer = PatientDiscountCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        patient = get_object_or_404(Patient, pk=patient_id)
        assert_workday_open()
        account = PatientAccount.objects.select_for_update().filter(patient=patient).first()
        if account is None:
            raise ValidationError({"amount_rial": "The patient has no outstanding debt."})
        summary = patient_summary(patient_id)
        if values["amount_rial"] > max(
            0, account.balance_rial - summary["installment_remaining_rial"]
        ):
            raise ValidationError({"amount_rial": "Discount exceeds unscheduled outstanding debt."})
        try:
            entry = post_patient_entry(
                patient_id=patient_id,
                entry_type=PatientLedgerEntry.EntryType.DISCOUNT,
                actor=request.user,
                description="Patient discount",
                **values,
            )
        except LedgerDuplicateSource as exc:
            raise Conflict(str(exc)) from exc
        except LedgerInputInvalid as exc:
            raise ValidationError({"discount": str(exc)}) from exc
        event = record_event(
            tracking_prefix="DSC",
            action="patient_discount.recorded",
            module="finance",
            actor=request.user,
            object_type="patient_discount",
            object_id=str(entry.pk),
            request=request._request,
            after_data={"patient_id": str(patient_id), "amount_rial": entry.amount_rial},
        )
        data = PatientDiscountReadSerializer(entry).data
        data["tracking_code"] = event.tracking_code
        return Response(data, status=status.HTTP_201_CREATED)


class PatientZeroReceiptListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]

    def get_permissions(self) -> list[Any]:
        self.required_permissions = (
            "patients.read",
            "finance.create_zero_receipt"
            if self.request.method == "POST"
            else "finance.view_zero_receipt",
        )
        return list(super().get_permissions())

    @extend_schema(
        operation_id="patient_zero_receipts_list",
        responses={200: ZeroReceiptPageSerializer},
    )
    def get(self, request: Request, patient_id: UUID) -> Response:
        unknown = set(request.query_params) - {"page", "page_size"}
        if unknown:
            raise ValidationError({"query": "Unsupported filters."})
        patient = get_object_or_404(Patient, pk=patient_id)
        rows = PatientZeroReceipt.objects.filter(account__patient=patient)
        if is_reception(request.user) or not request.user.has_perm(
            "finance.patient_payment.history"
        ):
            rows = rows.filter(created_at__date=timezone.localdate())
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(rows.order_by("-created_at", "-pk"), request, view=self)
        return paginator.get_paginated_response(ZeroReceiptReadSerializer(page, many=True).data)

    @extend_schema(
        operation_id="patient_zero_receipt_create",
        request=ReasonedAdjustmentSerializer,
        responses={201: ZeroReceiptReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request, patient_id: UUID) -> Response:
        serializer = ReasonedAdjustmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        patient = get_object_or_404(Patient, pk=patient_id)
        assert_workday_open()
        account, _ = PatientAccount.objects.get_or_create(patient=patient)
        try:
            receipt = issue_patient_zero_receipt(
                account_id=account.pk,
                actor=request.user,
                **serializer.validated_data,
            )
        except ZeroReceiptDuplicateSource as exc:
            raise Conflict(str(exc)) from exc
        except ZeroReceiptInputInvalid as exc:
            raise ValidationError({"receipt": str(exc)}) from exc
        record_event(
            action="patient_zero_receipt.created",
            module="finance",
            actor=request.user,
            object_type="patient_zero_receipt",
            object_id=str(receipt.pk),
            request=request._request,
            after_data={"patient_id": str(patient_id), "amount_rial": 0},
        )
        return Response(ZeroReceiptReadSerializer(receipt).data, status=status.HTTP_201_CREATED)
