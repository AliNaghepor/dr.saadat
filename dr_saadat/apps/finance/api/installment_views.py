"""Read current installment schedules, explicitly scoped to one patient."""

from typing import Any
from uuid import UUID

from django.db.models import BigIntegerField, Exists, OuterRef, Prefetch, Subquery, Sum, Value
from django.db.models.functions import Least
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.finance.api.serializers import PatientPaymentCreateSerializer
from dr_saadat.apps.finance.application.cashbox import (
    CashboxDuplicateSource,
    CashboxInputInvalid,
    CashboxReferenceUnavailable,
)
from dr_saadat.apps.finance.application.installment_operations import (
    cancel_installment_remainder,
    open_patient_installment_plan,
    pay_patient_installment_plan,
)
from dr_saadat.apps.finance.application.installments import (
    InstallmentDuplicateSource,
    InstallmentInputInvalid,
    InstallmentReferenceUnavailable,
)
from dr_saadat.apps.finance.application.ledger import (
    LedgerDuplicateSource,
    LedgerInputInvalid,
    LedgerReferenceUnavailable,
)
from dr_saadat.apps.finance.application.patient_summary import patient_summary
from dr_saadat.apps.finance.models import (
    PatientInstallment,
    PatientInstallmentPayment,
    PatientInstallmentPlan,
    PatientInstallmentPlanRevision,
    PatientLedgerAllocation,
    PatientLedgerEntry,
)
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.patients.api.permissions import HasPatientPermissions
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.workdays.application.commands import WorkdayStateConflict


class InstallmentRowSerializer(serializers.Serializer):
    has_linked_receipts = serializers.BooleanField()
    id = serializers.UUIDField()
    sequence = serializers.IntegerField()
    due_date = serializers.DateField()
    amount_rial = serializers.IntegerField()
    paid_amount_rial = serializers.SerializerMethodField()
    remaining_amount_rial = serializers.SerializerMethodField()
    cancelled_amount_rial = serializers.IntegerField()
    status = serializers.SerializerMethodField()
    is_overdue = serializers.SerializerMethodField()

    def get_paid_amount_rial(self, obj: Any) -> int:
        return obj.carried_paid_amount_rial + (obj.mapped_rial or 0)

    def get_remaining_amount_rial(self, obj: Any) -> int:
        return 0 if obj.cancelled_amount_rial else obj.amount_rial - self.get_paid_amount_rial(obj)

    def get_status(self, obj: Any) -> str:
        if obj.cancelled_amount_rial:
            return "cancelled"
        if self.get_remaining_amount_rial(obj) == 0:
            return "paid"
        if self.get_paid_amount_rial(obj):
            return "partial"
        return "overdue" if self.get_is_overdue(obj) else "unpaid"

    def get_is_overdue(self, obj: Any) -> bool:
        return self.get_remaining_amount_rial(obj) > 0 and obj.due_date < self.context["today"]


class InstallmentScheduleSerializer(serializers.Serializer):
    is_current = serializers.BooleanField()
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
        unknown = set(request.query_params) - {"page", "page_size", "plan_id", "revision_id"}
        if unknown:
            raise ValidationError({"query": "Unsupported filters."})
        patient = get_object_or_404(Patient, pk=patient_id)
        plan_ids = request.query_params.getlist("plan_id")
        if len(plan_ids) > 1:
            raise ValidationError({"plan_id": "Provide at most one plan identifier."})
        plan_filter: dict[str, UUID] = {}
        if plan_ids:
            try:
                plan_filter["plan_id"] = UUID(plan_ids[0])
            except ValueError as exc:
                raise ValidationError({"plan_id": "Enter a valid UUID."}) from exc
        revision_ids = request.query_params.getlist("revision_id")
        if len(revision_ids) > 1:
            raise ValidationError({"revision_id": "Provide at most one revision identifier."})
        if revision_ids:
            if not plan_filter:
                raise ValidationError({"plan_id": "This field is required with revision_id."})
            try:
                plan_filter["pk"] = UUID(revision_ids[0])
            except ValueError as exc:
                raise ValidationError({"revision_id": "Enter a valid UUID."}) from exc
        latest = (
            PatientInstallmentPlanRevision.objects.filter(plan_id=OuterRef("plan_id"))
            .order_by("-revision_number")
            .values("pk")[:1]
        )
        rows = PatientInstallment.objects.select_related("cancellation").annotate(
            mapped_rial=Sum("payments__amount_rial")
        )
        if request.user.has_perm("finance.patient_payment.view"):
            linked = PatientInstallmentPayment.objects.filter(
                installment_id=OuterRef("id"),
                ledger_allocation__credit_entry__account__patient_id=patient.pk,
                ledger_allocation__credit_entry__entry_type=PatientLedgerEntry.EntryType.RECEIPT,
                ledger_allocation__credit_entry__payment_tender__isnull=False,
            )
            if is_reception(request.user) or not request.user.has_perm(
                "finance.patient_payment.history"
            ):
                linked = linked.filter(
                    ledger_allocation__credit_entry__payment_tender__created_at__date=timezone.localdate()
                )
            rows = rows.annotate(has_linked_receipts=Exists(linked))
        else:
            rows = rows.annotate(has_linked_receipts=Value(False))
        rows = rows.order_by("sequence", "pk")
        revisions = (
            PatientInstallmentPlanRevision.objects.filter(
                plan__account__patient_id=patient.pk,
                **plan_filter,
            )
            .annotate(
                is_current=~Exists(
                    PatientInstallmentPlanRevision.objects.filter(
                        plan_id=OuterRef("plan_id"),
                        revision_number__gt=OuterRef("revision_number"),
                    )
                )
            )
            .order_by("plan__created_at", "plan_id")
            .prefetch_related(Prefetch("installments", queryset=rows, to_attr="current_rows"))
        )
        if not revision_ids:
            revisions = revisions.filter(pk=Subquery(latest))
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(revisions, request, view=self)
        data = InstallmentScheduleSerializer(
            page, many=True, context={"today": timezone.localdate()}
        ).data
        return paginator.get_paginated_response(data)


class InstallmentPlanCreateSerializer(StrictSerializer):
    obligation_entry_id = serializers.UUIDField(required=False)
    creation_key = serializers.CharField(required=False, min_length=1, max_length=128)
    principal_rial = serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=500)
    due_dates = serializers.ListField(
        child=serializers.DateField(),
        min_length=1,
        max_length=120,
    )


class InstallmentPlanCreatedSerializer(serializers.Serializer):
    plan_id = serializers.UUIDField()


class InstallmentPlanPaymentSerializer(PatientPaymentCreateSerializer):
    patient_id = None  # type: ignore[assignment]  # DRF removes an inherited field.
    revision_id = serializers.UUIDField()
    installment_id = serializers.UUIDField(required=False, allow_null=True, default=None)


class InstallmentPlanPaidSerializer(serializers.Serializer):
    ledger_entry_id = serializers.UUIDField()
    tracking_serial = serializers.IntegerField(min_value=1)
    amount_rial = serializers.IntegerField()
    mapping_ids = serializers.ListField(child=serializers.UUIDField())


class PatientInstallmentPlanCreateView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = ("patients.read", "finance.create_installment_plan")

    @extend_schema(
        operation_id="patient_installment_plan_create",
        request=InstallmentPlanCreateSerializer,
        responses={201: InstallmentPlanCreatedSerializer},
    )
    def post(self, request: Request, patient_id: UUID) -> Response:
        serializer = InstallmentPlanCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            plan = open_patient_installment_plan(
                patient_id=patient_id,
                actor=request.user,
                request=request._request,
                **serializer.validated_data,
            )
        except InstallmentReferenceUnavailable as exc:
            raise Http404 from exc
        except InstallmentInputInvalid as exc:
            raise ValidationError({"installment": str(exc)}) from exc
        except InstallmentDuplicateSource as exc:
            raise Conflict(str(exc)) from exc
        except WorkdayStateConflict as exc:
            raise Conflict(str(exc)) from exc
        return Response({"plan_id": str(plan.pk)}, status=status.HTTP_201_CREATED)


class PatientInstallmentPlanPaymentView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = (
        "patients.read",
        "finance.allocate_installment_payment",
        "finance.patient_payment.record",
    )

    @extend_schema(
        operation_id="patient_installment_plan_pay",
        request=InstallmentPlanPaymentSerializer,
        responses={201: InstallmentPlanPaidSerializer},
    )
    def post(self, request: Request, patient_id: UUID, plan_id: UUID) -> Response:
        serializer = InstallmentPlanPaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = dict(serializer.validated_data)
        revision_id = payment.pop("revision_id")
        installment_id = payment.pop("installment_id")
        try:
            result = pay_patient_installment_plan(
                patient_id=patient_id,
                plan_id=plan_id,
                revision_id=revision_id,
                installment_id=installment_id,
                actor=request.user,
                payment=payment,
                request=request._request,
            )
        except (InstallmentReferenceUnavailable, LedgerReferenceUnavailable) as exc:
            raise Http404 from exc
        except (
            InstallmentInputInvalid,
            LedgerInputInvalid,
            CashboxInputInvalid,
            CashboxReferenceUnavailable,
        ) as exc:
            raise ValidationError({"payment": str(exc)}) from exc
        except (
            InstallmentDuplicateSource,
            LedgerDuplicateSource,
            CashboxDuplicateSource,
            WorkdayStateConflict,
        ) as exc:
            raise Conflict(str(exc)) from exc
        return Response(result, status=status.HTTP_201_CREATED)


class InstallmentCapacitySerializer(serializers.Serializer):
    non_installment_debt_rial = serializers.IntegerField()
    balance_rial = serializers.IntegerField()
    installment_remaining_rial = serializers.IntegerField()


class PatientInstallmentCapacityView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = ("patients.read", "finance.create_installment_plan")

    @extend_schema(
        operation_id="patient_installment_capacity",
        responses={200: InstallmentCapacitySerializer},
    )
    def get(self, request: Request, patient_id: UUID) -> Response:
        if request.query_params:
            raise ValidationError({"query": "Unsupported filters."})
        patient = get_object_or_404(Patient, pk=patient_id)
        return Response(InstallmentCapacitySerializer(patient_summary(patient.pk)).data)


class InstallmentEligibleObligationSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    amount_rial = serializers.IntegerField()
    max_principal_rial = serializers.IntegerField()
    created_at = serializers.DateTimeField()


class InstallmentEligibleObligationPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = InstallmentEligibleObligationSerializer(many=True)


class PatientInstallmentEligibleObligationsView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = ("patients.read", "finance.create_installment_plan")

    @extend_schema(
        operation_id="patient_installment_eligible_obligations",
        responses={200: InstallmentEligibleObligationPageSerializer},
    )
    def get(self, request: Request, patient_id: UUID) -> Response:
        unknown = set(request.query_params) - {"page", "page_size"}
        if unknown:
            raise ValidationError({"query": "Unsupported filters."})
        patient = get_object_or_404(Patient, pk=patient_id)
        summary = patient_summary(patient.pk)
        capacity = max(0, summary["balance_rial"] - summary["installment_remaining_rial"])
        obligations = (
            PatientLedgerEntry.objects.filter(
                account__patient_id=patient.pk,
                entry_type=PatientLedgerEntry.EntryType.OBLIGATION,
                amount_rial__gt=0,
            )
            .filter(
                ~Exists(PatientLedgerAllocation.objects.filter(obligation_entry_id=OuterRef("pk"))),
                ~Exists(PatientInstallmentPlan.objects.filter(obligation_entry_id=OuterRef("pk"))),
            )
            .annotate(
                max_principal_rial=Least(
                    "amount_rial", Value(capacity, output_field=BigIntegerField())
                )
            )
            .filter(max_principal_rial__gt=0)
            .order_by("created_at", "pk")
        )
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(obligations, request, view=self)
        return paginator.get_paginated_response(
            InstallmentEligibleObligationSerializer(page, many=True).data
        )


class InstallmentCancellationInput(StrictSerializer):
    revision_id = serializers.UUIDField()
    reason = serializers.CharField(max_length=500)


class InstallmentCancelledSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    installment_id = serializers.UUIDField()
    cancelled_amount_rial = serializers.IntegerField()
    reason = serializers.CharField()
    cancelled_at = serializers.DateTimeField()


class PatientInstallmentCancelView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = ("patients.read", "finance.revise_installment_plan")

    @extend_schema(
        operation_id="patient_installment_cancel_remainder",
        request=InstallmentCancellationInput,
        responses={201: InstallmentCancelledSerializer},
    )
    def post(
        self, request: Request, patient_id: UUID, plan_id: UUID, installment_id: UUID
    ) -> Response:
        data = InstallmentCancellationInput(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            result = cancel_installment_remainder(
                patient_id=patient_id,
                plan_id=plan_id,
                installment_id=installment_id,
                revision_id=data.validated_data["revision_id"],
                reason=data.validated_data["reason"],
                actor=request.user,
                request=request._request,
            )
        except InstallmentReferenceUnavailable as exc:
            raise Http404 from exc
        except InstallmentInputInvalid as exc:
            raise Conflict(str(exc)) from exc
        return Response(InstallmentCancelledSerializer(result).data, status=status.HTTP_201_CREATED)
