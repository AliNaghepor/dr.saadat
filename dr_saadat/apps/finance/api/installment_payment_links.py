"""Paginated, patient-scoped links between a posted receipt and exact installments."""

from uuid import UUID

from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.finance.models import PatientInstallmentPayment, PatientLedgerEntry
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.patients.api.permissions import HasPatientPermissions
from dr_saadat.apps.patients.models import Patient


class InstallmentPaymentLinkSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    installment_id = serializers.UUIDField()
    plan_id = serializers.UUIDField(source="installment.revision.plan_id")
    revision_id = serializers.UUIDField(source="installment.revision_id")
    sequence = serializers.IntegerField(source="installment.sequence")
    due_date = serializers.DateField(source="installment.due_date")
    amount_rial = serializers.IntegerField()
    receipt_id = serializers.UUIDField(source="ledger_allocation.credit_entry_id")
    tracking_serial = serializers.IntegerField(
        source="ledger_allocation.credit_entry.payment_tender.tracking_serial"
    )
    receipt_amount_rial = serializers.IntegerField(
        source="ledger_allocation.credit_entry.amount_rial"
    )
    receipt_created_at = serializers.DateTimeField(
        source="ledger_allocation.credit_entry.payment_tender.created_at"
    )
    cash_amount_rial = serializers.IntegerField(
        source="ledger_allocation.credit_entry.payment_tender.cash_amount_rial"
    )
    card_amount_rial = serializers.IntegerField(
        source="ledger_allocation.credit_entry.payment_tender.card_amount_rial"
    )
    transfer_amount_rial = serializers.IntegerField(
        source="ledger_allocation.credit_entry.payment_tender.transfer_amount_rial"
    )
    salary_amount_rial = serializers.IntegerField(
        source="ledger_allocation.credit_entry.payment_tender.salary_amount_rial"
    )


class InstallmentPaymentLinkPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = InstallmentPaymentLinkSerializer(many=True)


class PatientInstallmentPaymentLinksView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = (
        "patients.read",
        "finance.view_installment_plan",
        "finance.patient_payment.view",
    )

    @extend_schema(
        operation_id="patient_installment_payment_links",
        description="Select by exact installment ID, posted receipt ledger ID, or both.",
        parameters=[
            OpenApiParameter("installment_id", OpenApiTypes.UUID),
            OpenApiParameter("receipt_id", OpenApiTypes.UUID),
            OpenApiParameter("page", OpenApiTypes.INT),
            OpenApiParameter("page_size", OpenApiTypes.INT),
        ],
        responses={200: InstallmentPaymentLinkPageSerializer},
    )
    def get(self, request: Request, patient_id: UUID) -> Response:
        unknown = set(request.query_params) - {"installment_id", "receipt_id", "page", "page_size"}
        if unknown:
            raise ValidationError({"query": "Unsupported filters."})
        fields = {
            "installment_id": "installment_id",
            "receipt_id": "ledger_allocation__credit_entry_id",
        }
        filters: dict[str, UUID] = {}
        for parameter, field in fields.items():
            values = request.query_params.getlist(parameter)
            if not values:
                continue
            if len(values) != 1:
                raise ValidationError({parameter: "Provide at most one identifier."})
            try:
                filters[field] = UUID(values[0])
            except ValueError as exc:
                raise ValidationError({parameter: "Enter a valid UUID."}) from exc
        if not filters:
            raise ValidationError({"query": "An installment or receipt identifier is required."})
        patient = get_object_or_404(Patient, pk=patient_id)
        rows = PatientInstallmentPayment.objects.filter(
            installment__revision__plan__account__patient_id=patient.pk,
            ledger_allocation__credit_entry__account__patient_id=patient.pk,
            ledger_allocation__credit_entry__entry_type=PatientLedgerEntry.EntryType.RECEIPT,
            ledger_allocation__credit_entry__payment_tender__isnull=False,
            **filters,
        )
        if is_reception(request.user) or not request.user.has_perm(
            "finance.patient_payment.history"
        ):
            rows = rows.filter(
                ledger_allocation__credit_entry__payment_tender__created_at__date=timezone.localdate()
            )
        rows = rows.select_related(
            "installment__revision",
            "ledger_allocation__credit_entry__payment_tender",
        ).order_by("created_at", "pk")
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response(
            InstallmentPaymentLinkSerializer(page, many=True).data
        )
