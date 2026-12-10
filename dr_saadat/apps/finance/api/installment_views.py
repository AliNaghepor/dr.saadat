"""Read current installment schedules, explicitly scoped to one patient."""

from typing import Any
from uuid import UUID

from django.db.models import OuterRef, Prefetch, Subquery, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.finance.models import PatientInstallment, PatientInstallmentPlanRevision
from dr_saadat.apps.patients.api.permissions import HasPatientPermissions
from dr_saadat.apps.patients.models import Patient


class InstallmentRowSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    sequence = serializers.IntegerField()
    due_date = serializers.DateField()
    amount_rial = serializers.IntegerField()
    paid_amount_rial = serializers.SerializerMethodField()
    remaining_amount_rial = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()

    def get_paid_amount_rial(self, obj: Any) -> int:
        return obj.carried_paid_amount_rial + (obj.mapped_rial or 0)

    def get_remaining_amount_rial(self, obj: Any) -> int:
        return obj.amount_rial - self.get_paid_amount_rial(obj)

    def get_status(self, obj: Any) -> str:
        if self.get_remaining_amount_rial(obj) == 0:
            return "paid"
        if self.get_paid_amount_rial(obj):
            return "partial"
        return "overdue" if self.get_is_overdue(obj) else "unpaid"

    def get_is_overdue(self, obj: Any) -> bool:
        return self.get_remaining_amount_rial(obj) > 0 and obj.due_date < self.context["today"]


class InstallmentScheduleSerializer(serializers.Serializer):
    plan_id = serializers.UUIDField()
    id = serializers.UUIDField()
    revision_number = serializers.IntegerField()
    installment_count = serializers.IntegerField()
    installments = InstallmentRowSerializer(source="current_rows", many=True)


class InstallmentSchedulePageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = InstallmentScheduleSerializer(many=True)


class PatientInstallmentScheduleListView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = ("patients.read", "finance.view_installment_plan")

    @extend_schema(
        operation_id="patient_installment_schedules_list",
        responses={200: InstallmentSchedulePageSerializer},
    )
    def get(self, request: Request, patient_id: UUID) -> Response:
        unknown = set(request.query_params) - {"page", "page_size"}
        if unknown:
            raise ValidationError({"query": "Unsupported filters."})
        patient = get_object_or_404(Patient, pk=patient_id)
        latest = PatientInstallmentPlanRevision.objects.filter(
            plan_id=OuterRef("plan_id")
        ).order_by("-revision_number").values("pk")[:1]
        rows = PatientInstallment.objects.annotate(
            mapped_rial=Sum("payments__amount_rial")
        ).order_by("sequence", "pk")
        revisions = PatientInstallmentPlanRevision.objects.filter(
            plan__account__patient_id=patient.pk,
            pk=Subquery(latest),
        ).order_by("plan__created_at", "plan_id").prefetch_related(
            Prefetch("installments", queryset=rows, to_attr="current_rows")
        )
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(revisions, request, view=self)
        data = InstallmentScheduleSerializer(
            page, many=True, context={"today": timezone.localdate()}
        ).data
        return paginator.get_paginated_response(data)
