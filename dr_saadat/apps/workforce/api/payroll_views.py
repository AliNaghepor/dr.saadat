"""Permission-protected APIs for shifts, payroll, advances and staged payments."""

from __future__ import annotations

import re
from datetime import date
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Sum
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.workforce.application.doctor_commission import (
    create_doctor_commission_rate,
    generate_doctor_commission_accruals,
    record_doctor_commission_payment,
    reverse_doctor_commission_payment,
)
from dr_saadat.apps.workforce.application.payroll import (
    add_adjustment,
    create_compensation_term,
    create_period,
    issue_advance,
    issue_period,
    record_payment,
    record_shift,
    repay_advance,
    revise_payroll_statement,
    void_shift,
)
from dr_saadat.apps.workforce.models import (
    DoctorCommissionAccrual,
    DoctorCommissionPayment,
    DoctorCommissionPaymentAllocation,
    DoctorCommissionRate,
    PayrollAdjustment,
    PayrollPayment,
    PayrollPeriod,
    PayrollStatement,
    StaffAdvance,
    StaffCompensationTerm,
    StaffShift,
)


class StrictInputSerializer(serializers.Serializer):
    def to_internal_value(self, data: Any) -> dict[str, Any]:
        if isinstance(data, dict):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError({"unknown_fields": sorted(unknown)})
        return super().to_internal_value(data)


class CompensationTermInputSerializer(StrictInputSerializer):
    staff_id = serializers.UUIDField()
    effective_from = serializers.DateField()
    effective_to = serializers.DateField(required=False, allow_null=True, default=None)
    compensation_model = serializers.ChoiceField(
        choices=StaffCompensationTerm.CompensationModel.choices
    )
    base_amount_rial = serializers.IntegerField(min_value=0)
    overtime_rate_rial = serializers.IntegerField(min_value=0, required=False, default=0)
    reason = serializers.CharField(min_length=3, max_length=500)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        effective_to = attrs.get("effective_to")
        if effective_to is not None and effective_to < attrs["effective_from"]:
            raise serializers.ValidationError(
                {"effective_to": "End date cannot precede start date."}
            )
        return attrs


class ShiftInputSerializer(StrictInputSerializer):
    staff_id = serializers.UUIDField()
    work_date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    attendance_state = serializers.ChoiceField(choices=StaffShift.AttendanceState.choices)
    overtime_minutes = serializers.IntegerField(min_value=0, max_value=1440, default=0)
    notes = serializers.CharField(required=False, allow_blank=True, max_length=2000, default="")
    doctor_ids = serializers.ListField(
        child=serializers.UUIDField(), required=False, allow_empty=True, max_length=2, default=list
    )


class ShiftVoidSerializer(StrictInputSerializer):
    reason = serializers.CharField(min_length=3, max_length=1000)


class AdjustmentInputSerializer(StrictInputSerializer):
    staff_id = serializers.UUIDField()
    period_key = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$")
    direction = serializers.ChoiceField(choices=PayrollAdjustment.Direction.choices)
    category_code = serializers.CharField(min_length=2, max_length=80)
    amount_rial = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(min_length=3, max_length=1000)


class PeriodInputSerializer(StrictInputSerializer):
    period_key = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$")
    start_date = serializers.DateField()
    end_date = serializers.DateField()


class PaymentInputSerializer(StrictInputSerializer):
    amount_rial = serializers.IntegerField(min_value=1)
    payment_method = serializers.ChoiceField(choices=PayrollPayment.Method.choices)
    payment_date = serializers.DateField()
    tracking_reference = serializers.CharField(
        required=False, allow_blank=True, max_length=120, default=""
    )
    payment_channel_id = serializers.UUIDField(required=False, allow_null=True, default=None)


class AdvanceInputSerializer(StrictInputSerializer):
    staff_id = serializers.UUIDField()
    amount_rial = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(min_length=3, max_length=500)
    issued_date = serializers.DateField()


class AdvanceRepaymentInputSerializer(StrictInputSerializer):
    amount_rial = serializers.IntegerField(min_value=1)
    period_key = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$")
    repayment_date = serializers.DateField()


class HasWorkforcePermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        permission_code = getattr(view, "permission_code", None)
        return bool(
            request.user
            and request.user.is_authenticated
            and isinstance(permission_code, str)
            and permission_code
            and request.user.has_perm(permission_code)
        )


def _audit(
    request: Request, *, action: str, object_type: str, object_id: str, after: dict[str, Any]
) -> None:
    record_event(
        actor=request.user,
        action=action,
        module="workforce",
        object_type=object_type,
        object_id=object_id,
        after_data=after,
        request=request._request,
    )


def _statement_data(statement: PayrollStatement) -> dict:
    paid = statement.payments.aggregate(total=Sum("amount_rial"))["total"] or 0
    return {
        "id": str(statement.pk),
        "period_key": statement.period.period_key,
        "staff_id": str(statement.staff_id),
        "staff_name": statement.staff_name_snapshot,
        "position": statement.position_snapshot,
        "revision": statement.revision,
        "supersedes_statement_id": str(statement.supersedes_id)
        if statement.supersedes_id
        else None,
        "is_superseded": statement.revisions.exists(),
        "revision_reason": (
            statement.revision_source_event.reason
            if hasattr(statement, "revision_source_event")
            else None
        ),
        "compensation": statement.compensation_snapshot,
        "attendance": statement.attendance_snapshot,
        "lines": statement.lines_snapshot,
        "gross_amount_rial": statement.gross_amount_rial,
        "deduction_amount_rial": statement.deduction_amount_rial,
        "net_amount_rial": statement.net_amount_rial,
        "paid_amount_rial": paid,
        "outstanding_amount_rial": statement.net_amount_rial - paid,
        "payments": [
            {
                "id": str(payment.pk),
                "amount_rial": payment.amount_rial,
                "payment_method": payment.payment_method,
                "payment_date": payment.payment_date,
                "tracking_reference": payment.tracking_reference,
                "expense_id": str(payment.expense_id),
                "payment_channel_id": (
                    str(payment.expense.payment_channel_id)
                    if payment.expense.payment_channel_id
                    else None
                ),
                "payment_channel_name": (
                    payment.expense.payment_channel.name
                    if payment.expense.payment_channel is not None
                    else None
                ),
                "created_at": payment.created_at,
            }
            for payment in statement.payments.all()
        ],
        "issued_at": statement.issued_at,
    }


class PayrollIssuedStatementResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    staff_id = serializers.UUIDField()
    net_amount_rial = serializers.IntegerField()


class PayrollPeriodIssueResponseSerializer(serializers.Serializer):
    status = serializers.CharField()
    statement_count = serializers.IntegerField()
    statements = PayrollIssuedStatementResponseSerializer(many=True)


class PayrollPaymentResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    amount_rial = serializers.IntegerField()
    payment_method = serializers.CharField()
    payment_date = serializers.DateField()
    tracking_reference = serializers.CharField()
    expense_id = serializers.UUIDField()
    payment_channel_id = serializers.UUIDField(allow_null=True)
    payment_channel_name = serializers.CharField(allow_null=True)
    created_at = serializers.DateTimeField()


class PayrollStatementResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    period_key = serializers.CharField()
    staff_id = serializers.UUIDField()
    staff_name = serializers.CharField()
    position = serializers.CharField()
    revision = serializers.IntegerField()
    supersedes_statement_id = serializers.UUIDField(allow_null=True)
    is_superseded = serializers.BooleanField()
    revision_reason = serializers.CharField(allow_null=True)
    compensation = serializers.JSONField()
    attendance = serializers.JSONField()
    lines = serializers.JSONField()
    gross_amount_rial = serializers.IntegerField()
    deduction_amount_rial = serializers.IntegerField()
    net_amount_rial = serializers.IntegerField()
    paid_amount_rial = serializers.IntegerField()
    outstanding_amount_rial = serializers.IntegerField()
    payments = PayrollPaymentResponseSerializer(many=True)
    issued_at = serializers.DateTimeField(allow_null=True)


class DoctorCommissionAccrualResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    doctor_id = serializers.UUIDField()
    doctor_name = serializers.CharField()
    bucket = serializers.CharField()
    period_key = serializers.CharField()
    basis_amount_rial = serializers.IntegerField()
    applied_rate = serializers.CharField()
    calculated_amount_rial = serializers.IntegerField()
    paid_amount_rial = serializers.IntegerField()
    outstanding_amount_rial = serializers.IntegerField()
    payout_cadence = serializers.CharField()
    source_snapshot = serializers.JSONField()
    source_version = serializers.CharField()
    created_at = serializers.DateTimeField()


class DoctorCommissionAccrualGenerationResponseSerializer(serializers.Serializer):
    period_key = serializers.CharField()
    inserted_count = serializers.IntegerField()
    already_generated_count = serializers.IntegerField()
    totals_rial = serializers.DictField(child=serializers.IntegerField())


class DoctorCommissionAllocationResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    accrual_id = serializers.UUIDField(allow_null=True)
    bucket = serializers.CharField()
    amount_rial = serializers.IntegerField()
    reverses_allocation_id = serializers.UUIDField(allow_null=True)


class DoctorCommissionPaymentResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    doctor_id = serializers.UUIDField()
    doctor_name = serializers.CharField()
    period_key = serializers.CharField()
    payment_date = serializers.DateField()
    amount_rial = serializers.IntegerField()
    payment_method = serializers.CharField()
    tracking_reference = serializers.CharField()
    expense_id = serializers.UUIDField(allow_null=True)
    expense_reversal_id = serializers.UUIDField(allow_null=True)
    reverses_payment_id = serializers.UUIDField(allow_null=True)
    reversal_reason = serializers.CharField(allow_null=True)
    allocations = DoctorCommissionAllocationResponseSerializer(many=True)
    created_at = serializers.DateTimeField()


class DoctorCommissionPaymentCreatedResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    expense_id = serializers.UUIDField()
    amount_rial = serializers.IntegerField()


class DoctorCommissionPaymentReversedResponseSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    reverses_payment_id = serializers.UUIDField()
    expense_reversal_id = serializers.UUIDField(allow_null=True)
    amount_rial = serializers.IntegerField()


class PageResponseSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = serializers.ListField(child=serializers.JSONField())


class StaffCompensationTermListCreateView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CompensationTermInputSerializer

    def get_permissions(self) -> list[BasePermission]:
        self.permission_code = (
            "payroll.compensation.view"
            if self.request.method in {"GET", "HEAD"}
            else "payroll.compensation.manage"
        )
        return [IsAuthenticated(), HasWorkforcePermission()]

    def get(self, request: Request) -> Response:
        allowed = {"staff_id", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        queryset = StaffCompensationTerm.objects.select_related("staff", "created_by")
        if not request.user.has_perm("payroll.compensation.manage"):
            queryset = queryset.filter(staff__linked_user_id=request.user.pk)
        staff_id = request.query_params.get("staff_id")
        if staff_id:
            try:
                staff_uuid = UUID(staff_id)
            except ValueError as exc:
                raise ValidationError({"staff_id": "Invalid UUID."}) from exc
            queryset = queryset.filter(staff_id=staff_uuid)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        data = [
            {
                "id": str(item.pk),
                "staff_id": str(item.staff_id),
                "staff_name": item.staff.full_name,
                "effective_from": item.effective_from,
                "effective_to": item.effective_to,
                "compensation_model": item.compensation_model,
                "base_amount_rial": item.base_amount_rial,
                "overtime_rate_rial": item.overtime_rate_rial,
                "reason": item.reason,
                "created_at": item.created_at,
            }
            for item in (page or [])
        ]
        return paginator.get_paginated_response(data)

    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            term = create_compensation_term(actor=request.user, **serializer.validated_data)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.compensation.created",
            object_type="staff_compensation_term",
            object_id=str(term.pk),
            after={
                "staff_id": str(term.staff_id),
                "effective_from": term.effective_from.isoformat(),
                "effective_to": term.effective_to.isoformat() if term.effective_to else None,
                "compensation_model": term.compensation_model,
                "base_amount_rial": term.base_amount_rial,
                "overtime_rate_rial": term.overtime_rate_rial,
                "reason": term.reason,
            },
        )
        return Response(
            {
                "id": str(term.pk),
                "staff_id": str(term.staff_id),
                "effective_from": term.effective_from,
                "compensation_model": term.compensation_model,
            },
            status=status.HTTP_201_CREATED,
        )


class StaffShiftListCreateView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ShiftInputSerializer

    def get_permissions(self) -> list[BasePermission]:
        self.permission_code = "staff.shift.view"
        return [IsAuthenticated(), HasWorkforcePermission()]

    def get(self, request: Request) -> Response:
        allowed = {"staff_id", "start_date", "end_date", "attendance_state", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        queryset = (
            StaffShift.objects.select_related("staff", "created_by")
            .prefetch_related("doctor_assignments")
            .exclude(void_event__isnull=False)
        )
        if not request.user.has_perm("staff.shift.manage"):
            queryset = queryset.filter(staff__linked_user_id=request.user.pk)
        staff_id = request.query_params.get("staff_id")
        if staff_id:
            try:
                staff_uuid = UUID(staff_id)
            except ValueError as exc:
                raise ValidationError({"staff_id": "Invalid UUID."}) from exc
            queryset = queryset.filter(staff_id=staff_uuid)
        start = request.query_params.get("start_date")
        end = request.query_params.get("end_date")
        if bool(start) != bool(end):
            raise ValidationError({"date_range": "Both start_date and end_date are required."})
        if start and end:
            try:
                start_date, end_date = date.fromisoformat(start), date.fromisoformat(end)
            except ValueError as exc:
                raise ValidationError({"date_range": "Dates must use ISO format."}) from exc
            if end_date < start_date or (end_date - start_date).days > 366:
                raise ValidationError(
                    {"date_range": "Date range must be valid and at most 367 days."}
                )
            queryset = queryset.filter(work_date__range=(start_date, end_date))
        state = request.query_params.get("attendance_state")
        if state:
            if state not in StaffShift.AttendanceState.values:
                raise ValidationError({"attendance_state": "Unsupported attendance state."})
            queryset = queryset.filter(attendance_state=state)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        items = [
            {
                "id": str(x.pk),
                "staff_id": str(x.staff_id),
                "staff_name": x.staff_name_snapshot,
                "work_date": x.work_date,
                "start_time": x.start_time,
                "end_time": x.end_time,
                "attendance_state": x.attendance_state,
                "overtime_minutes": x.overtime_minutes,
                "status": x.status,
                "notes": x.notes,
                "doctors": [
                    {"doctor_id": str(a.doctor_id), "name": a.doctor_name_snapshot}
                    for a in x.doctor_assignments.all()
                ],
            }
            for x in (page or [])
        ]
        return paginator.get_paginated_response(items)

    @transaction.atomic
    def post(self, request: Request) -> Response:
        self.permission_code = "staff.shift.manage"
        self.check_permissions(request)
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            shift = record_shift(actor=request.user, **serializer.validated_data)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.shift.created",
            object_type="staff_shift",
            object_id=str(shift.pk),
            after={
                "staff_id": str(shift.staff_id),
                "work_date": shift.work_date.isoformat(),
                "attendance_state": shift.attendance_state,
                "overtime_minutes": shift.overtime_minutes,
                "notes": shift.notes,
                "doctor_ids": [str(item.doctor_id) for item in shift.doctor_assignments.all()],
            },
        )
        return Response(
            {"id": str(shift.pk), "status": shift.status}, status=status.HTTP_201_CREATED
        )


class StaffShiftVoidView(APIView):
    serializer_class = ShiftVoidSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    permission_code = "staff.shift.correct"

    @transaction.atomic
    def post(self, request: Request, shift_id: UUID) -> Response:
        serializer = ShiftVoidSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            event = void_shift(actor=request.user, shift_id=shift_id, **serializer.validated_data)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        except Conflict:
            raise
        _audit(
            request,
            action="workforce.shift.voided",
            object_type="staff_shift",
            object_id=str(shift_id),
            after={"reason": event.reason},
        )
        return Response({"shift_id": str(shift_id), "voided": True, "reason": event.reason})


class PayrollAdjustmentCreateView(APIView):
    serializer_class = AdjustmentInputSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    permission_code = "payroll.adjustment.manage"

    @extend_schema(operation_id="payroll_statements_list", responses=PageResponseSerializer)
    def get(self, request: Request) -> Response:
        allowed = {"period_key", "staff_id", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        queryset = PayrollAdjustment.objects.select_related("staff", "created_by")
        period_key = request.query_params.get("period_key")
        staff_id = request.query_params.get("staff_id")
        if period_key:
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period_key):
                raise ValidationError({"period_key": "Invalid period key."})
            queryset = queryset.filter(period_key=period_key)
        if staff_id:
            try:
                staff_uuid = UUID(staff_id)
            except ValueError as exc:
                raise ValidationError({"staff_id": "Invalid UUID."}) from exc
            queryset = queryset.filter(staff_id=staff_uuid)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        data = [
            {
                "id": str(item.pk),
                "staff_id": str(item.staff_id),
                "staff_name": item.staff.full_name,
                "period_key": item.period_key,
                "direction": item.direction,
                "category_code": item.category_code,
                "amount_rial": item.amount_rial,
                "reason": item.reason,
                "created_at": item.created_at,
            }
            for item in (page or [])
        ]
        return paginator.get_paginated_response(data)

    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = AdjustmentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            item = add_adjustment(actor=request.user, **serializer.validated_data)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.payroll.adjustment.created",
            object_type="payroll_adjustment",
            object_id=str(item.pk),
            after={
                "staff_id": str(item.staff_id),
                "period_key": item.period_key,
                "direction": item.direction,
                "amount_rial": item.amount_rial,
                "category_code": item.category_code,
                "reason": item.reason,
            },
        )
        return Response(
            {"id": str(item.pk), "period_key": item.period_key}, status=status.HTTP_201_CREATED
        )


class PayrollPeriodListCreateView(APIView):
    serializer_class = PeriodInputSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    permission_code = "payroll.period.manage"

    def get(self, request: Request) -> Response:
        items = PayrollPeriod.objects.all()
        return Response(
            [
                {
                    "id": str(x.pk),
                    "period_key": x.period_key,
                    "start_date": x.start_date,
                    "end_date": x.end_date,
                    "status": x.status,
                }
                for x in items[:100]
            ]
        )

    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = PeriodInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            period = create_period(actor=request.user, **serializer.validated_data)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.payroll.period.created",
            object_type="payroll_period",
            object_id=str(period.pk),
            after={
                "period_key": period.period_key,
                "start_date": period.start_date.isoformat(),
                "end_date": period.end_date.isoformat(),
            },
        )
        return Response(
            {"id": str(period.pk), "period_key": period.period_key, "status": period.status},
            status=status.HTTP_201_CREATED,
        )


class PayrollPeriodIssueView(APIView):
    serializer_class = PayrollPeriodIssueResponseSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    permission_code = "payroll.period.manage"

    @extend_schema(
        operation_id="payroll_period_issue",
        request=None,
        responses=PayrollPeriodIssueResponseSerializer,
    )
    @transaction.atomic
    def post(self, request: Request, period_id: UUID) -> Response:
        if request.data:
            raise ValidationError({"detail": "This endpoint does not accept a request body."})
        try:
            statements = issue_period(actor=request.user, period_id=period_id)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.payroll.period.issued",
            object_type="payroll_period",
            object_id=str(period_id),
            after={"statement_count": len(statements)},
        )
        return Response(
            {
                "status": "issued",
                "statement_count": len(statements),
                "statements": [
                    {
                        "id": str(x.pk),
                        "staff_id": str(x.staff_id),
                        "net_amount_rial": x.net_amount_rial,
                    }
                    for x in statements
                ],
            }
        )


class PayrollStatementListView(APIView):
    serializer_class = PayrollStatementResponseSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    permission_code = "payroll.statement.view"

    def get(self, request: Request) -> Response:
        allowed = {"period_key", "staff_id", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        queryset = PayrollStatement.objects.select_related("period", "staff").prefetch_related(
            "payments__expense__payment_channel"
        )
        if not request.user.has_perm("payroll.period.manage"):
            queryset = queryset.filter(staff__linked_user_id=request.user.pk)
        period_key = request.query_params.get("period_key")
        staff_id = request.query_params.get("staff_id")
        if period_key:
            if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", period_key):
                raise ValidationError({"period_key": "Invalid period key."})
            queryset = queryset.filter(period__period_key=period_key)
        if staff_id:
            try:
                staff_uuid = UUID(staff_id)
            except ValueError as exc:
                raise ValidationError({"staff_id": "Invalid UUID."}) from exc
            queryset = queryset.filter(staff_id=staff_uuid)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response([_statement_data(x) for x in (page or [])])


class PayrollPaymentCreateView(APIView):
    serializer_class = PaymentInputSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    permission_code = "payroll.payment.record"

    @transaction.atomic
    def post(self, request: Request, statement_id: UUID) -> Response:
        serializer = PaymentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payment, outstanding = record_payment(
                actor=request.user, statement_id=statement_id, **serializer.validated_data
            )
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.payroll.payment.recorded",
            object_type="payroll_payment",
            object_id=str(payment.pk),
            after={
                "statement_id": str(statement_id),
                "amount_rial": payment.amount_rial,
                "outstanding_amount_rial": outstanding,
                "payment_method": payment.payment_method,
                "payment_date": payment.payment_date.isoformat(),
                "tracking_reference": payment.tracking_reference,
                "expense_id": str(payment.expense_id),
                "payment_channel_id": (
                    str(payment.expense.payment_channel_id)
                    if payment.expense.payment_channel_id
                    else None
                ),
            },
        )
        return Response(
            {
                "id": str(payment.pk),
                "expense_id": str(payment.expense_id),
                "amount_rial": payment.amount_rial,
                "outstanding_amount_rial": outstanding,
            },
            status=status.HTTP_201_CREATED,
        )


class StaffAdvanceListCreateView(APIView):
    serializer_class = AdvanceInputSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    permission_code = "payroll.advance.manage"

    def get(self, request: Request) -> Response:
        queryset = StaffAdvance.objects.select_related("staff").prefetch_related("repayments")
        result = []
        for advance in queryset[:100]:
            repaid = sum(x.amount_rial for x in advance.repayments.all())
            result.append(
                {
                    "id": str(advance.pk),
                    "staff_id": str(advance.staff_id),
                    "staff_name": advance.staff.full_name,
                    "amount_rial": advance.amount_rial,
                    "repaid_amount_rial": repaid,
                    "outstanding_amount_rial": advance.amount_rial - repaid,
                    "reason": advance.reason,
                    "issued_date": advance.issued_date,
                    "repayments": [
                        {
                            "id": repayment.pk,
                            "amount_rial": repayment.amount_rial,
                            "period_key": repayment.period_key,
                            "repayment_date": repayment.repayment_date,
                        }
                        for repayment in advance.repayments.all()
                    ],
                }
            )
        return Response(result)

    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = AdvanceInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            advance = issue_advance(actor=request.user, **serializer.validated_data)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.payroll.advance.issued",
            object_type="staff_advance",
            object_id=str(advance.pk),
            after={
                "staff_id": str(advance.staff_id),
                "amount_rial": advance.amount_rial,
                "reason": advance.reason,
                "issued_date": advance.issued_date.isoformat(),
            },
        )
        return Response(
            {"id": str(advance.pk), "amount_rial": advance.amount_rial},
            status=status.HTTP_201_CREATED,
        )


class StaffAdvanceRepaymentCreateView(APIView):
    serializer_class = AdvanceRepaymentInputSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    permission_code = "payroll.advance.manage"

    @transaction.atomic
    def post(self, request: Request, advance_id: UUID) -> Response:
        serializer = AdvanceRepaymentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            repayment, outstanding = repay_advance(
                actor=request.user, advance_id=advance_id, **serializer.validated_data
            )
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.payroll.advance.repayment",
            object_type="staff_advance_repayment",
            object_id=str(repayment.pk),
            after={
                "advance_id": str(advance_id),
                "amount_rial": repayment.amount_rial,
                "outstanding_amount_rial": outstanding,
                "period_key": repayment.period_key,
                "repayment_date": repayment.repayment_date.isoformat(),
            },
        )
        return Response(
            {
                "id": repayment.pk,
                "amount_rial": repayment.amount_rial,
                "outstanding_amount_rial": outstanding,
            },
            status=status.HTTP_201_CREATED,
        )


class PayrollStatementCorrectionInputSerializer(StrictInputSerializer):
    direction = serializers.ChoiceField(choices=PayrollAdjustment.Direction.choices)
    amount_rial = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(min_length=3, max_length=1000)


class PayrollStatementCorrectionView(APIView):
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    permission_code = "payroll.statement.correct"
    serializer_class = PayrollStatementCorrectionInputSerializer

    @transaction.atomic
    def post(self, request: Request, statement_id: UUID) -> Response:
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            previous, replacement = revise_payroll_statement(
                actor=request.user, statement_id=statement_id, **serializer.validated_data
            )
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.payroll.statement.corrected",
            object_type="payroll_statement",
            object_id=str(replacement.pk),
            after={
                "previous_statement_id": str(previous.pk),
                "revision": replacement.revision,
                "direction": serializer.validated_data["direction"],
                "amount_rial": serializer.validated_data["amount_rial"],
                "reason": serializer.validated_data["reason"],
                "net_amount_rial": replacement.net_amount_rial,
            },
        )
        return Response(
            {
                "previous_statement_id": str(previous.pk),
                "statement": _statement_data(replacement),
            },
            status=status.HTTP_201_CREATED,
        )


class DoctorCommissionRateInputSerializer(StrictInputSerializer):
    doctor_id = serializers.UUIDField()
    effective_from = serializers.DateField()
    effective_to = serializers.DateField(required=False, allow_null=True, default=None)
    free_rate = serializers.DecimalField(max_digits=5, decimal_places=2, min_value=0, max_value=100)
    franchise_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100
    )
    insurance_rate = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100
    )
    insurance_basis = serializers.ChoiceField(choices=DoctorCommissionRate.InsuranceBasis.choices)
    free_payout_cadence = serializers.ChoiceField(choices=DoctorCommissionRate.Cadence.choices)
    franchise_payout_cadence = serializers.ChoiceField(choices=DoctorCommissionRate.Cadence.choices)
    insurance_payout_cadence = serializers.ChoiceField(choices=DoctorCommissionRate.Cadence.choices)


class DoctorCommissionRateListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    serializer_class = DoctorCommissionRateInputSerializer

    def get_permissions(self) -> list[BasePermission]:
        self.permission_code = (
            "payroll.doctor.commission.view"
            if self.request.method in {"GET", "HEAD"}
            else "payroll.doctor.commission.manage"
        )
        return [IsAuthenticated(), HasWorkforcePermission()]

    def get(self, request: Request) -> Response:
        allowed = {"doctor_id", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        queryset = DoctorCommissionRate.objects.select_related("doctor", "created_by")
        doctor_id = request.query_params.get("doctor_id")
        if doctor_id:
            try:
                queryset = queryset.filter(doctor_id=UUID(doctor_id))
            except ValueError as exc:
                raise ValidationError({"doctor_id": "Invalid UUID."}) from exc
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            [
                {
                    "id": str(x.pk),
                    "doctor_id": str(x.doctor_id),
                    "doctor_name": str(x.doctor),
                    "effective_from": x.effective_from,
                    "effective_to": x.effective_to,
                    "free_rate": str(x.free_rate),
                    "franchise_rate": str(x.franchise_rate),
                    "insurance_rate": str(x.insurance_rate),
                    "insurance_basis": x.insurance_basis,
                    "free_payout_cadence": x.free_payout_cadence,
                    "franchise_payout_cadence": x.franchise_payout_cadence,
                    "insurance_payout_cadence": x.insurance_payout_cadence,
                    "created_at": x.created_at,
                }
                for x in (page or [])
            ]
        )

    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            rate = create_doctor_commission_rate(actor=request.user, **serializer.validated_data)
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.doctor_commission.rate.created",
            object_type="doctor_commission_rate",
            object_id=str(rate.pk),
            after={
                "doctor_id": str(rate.doctor_id),
                "effective_from": rate.effective_from.isoformat(),
                "effective_to": rate.effective_to.isoformat() if rate.effective_to else None,
                "free_rate": str(rate.free_rate),
                "franchise_rate": str(rate.franchise_rate),
                "insurance_rate": str(rate.insurance_rate),
                "insurance_basis": rate.insurance_basis,
            },
        )
        return Response(
            {"id": str(rate.pk), "doctor_id": str(rate.doctor_id)}, status=status.HTTP_201_CREATED
        )


class DoctorCommissionAccrualGenerateSerializer(StrictInputSerializer):
    period_key = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$")
    doctor_id = serializers.UUIDField(required=False)


class DoctorCommissionAccrualGenerateView(APIView):
    serializer_class = DoctorCommissionAccrualGenerateSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]

    def get_permissions(self) -> list[BasePermission]:
        self.permission_code = (
            "payroll.doctor.commission.view"
            if self.request.method in {"GET", "HEAD"}
            else "payroll.doctor.commission.manage"
        )
        return [IsAuthenticated(), HasWorkforcePermission()]

    @extend_schema(operation_id="doctor_commission_accruals_list", responses=PageResponseSerializer)
    def get(self, request: Request) -> Response:
        allowed = {"doctor_id", "period_key", "bucket", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        queryset = DoctorCommissionAccrual.objects.select_related("doctor")
        doctor_id = request.query_params.get("doctor_id")
        period_key = request.query_params.get("period_key")
        bucket = request.query_params.get("bucket")
        if doctor_id:
            try:
                queryset = queryset.filter(doctor_id=UUID(doctor_id))
            except ValueError as exc:
                raise ValidationError({"doctor_id": "Invalid UUID."}) from exc
        if period_key:
            if not re.fullmatch(r"^\d{4}-(0[1-9]|1[0-2])$", period_key):
                raise ValidationError({"period_key": "Invalid period key."})
            queryset = queryset.filter(period_key=period_key)
        if bucket:
            if bucket not in DoctorCommissionAccrual.Bucket.values:
                raise ValidationError({"bucket": "Unsupported commission bucket."})
            queryset = queryset.filter(bucket=bucket)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        data = []
        for accrual in page or []:
            paid = (
                DoctorCommissionPaymentAllocation.objects.filter(
                    accrual=accrual, reverses_allocation__isnull=True
                ).aggregate(total=Sum("amount_rial"))["total"]
                or 0
            )
            reversed_amount = (
                DoctorCommissionPaymentAllocation.objects.filter(
                    reverses_allocation__accrual=accrual
                ).aggregate(total=Sum("amount_rial"))["total"]
                or 0
            )
            paid -= reversed_amount
            data.append(
                {
                    "id": str(accrual.pk),
                    "doctor_id": str(accrual.doctor_id),
                    "doctor_name": str(accrual.doctor),
                    "bucket": accrual.bucket,
                    "period_key": accrual.period_key,
                    "basis_amount_rial": accrual.basis_amount_rial,
                    "applied_rate": str(accrual.applied_rate),
                    "calculated_amount_rial": accrual.calculated_amount_rial,
                    "paid_amount_rial": paid,
                    "outstanding_amount_rial": accrual.calculated_amount_rial - paid,
                    "payout_cadence": accrual.payout_cadence,
                    "source_snapshot": accrual.source_snapshot,
                    "source_version": accrual.source_version,
                    "created_at": accrual.created_at,
                }
            )
        return paginator.get_paginated_response(data)

    @extend_schema(
        operation_id="doctor_commission_accruals_generate",
        responses={201: DoctorCommissionAccrualGenerationResponseSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = DoctorCommissionAccrualGenerateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = generate_doctor_commission_accruals(
                actor=request.user, **serializer.validated_data
            )
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.doctor_commission.accruals.generated",
            object_type="doctor_commission_period",
            object_id=serializer.validated_data["period_key"],
            after=result,
        )
        return Response(result, status=status.HTTP_201_CREATED)


class DoctorCommissionPaymentInputSerializer(StrictInputSerializer):
    doctor_id = serializers.UUIDField()
    period_key = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$")
    payment_date = serializers.DateField()
    amount_rial = serializers.IntegerField(min_value=1)
    payment_method = serializers.ChoiceField(choices=DoctorCommissionPayment.Method.choices)
    tracking_reference = serializers.CharField(
        required=False, allow_blank=True, max_length=120, default=""
    )
    payment_channel_id = serializers.UUIDField(required=False, allow_null=True, default=None)
    allocation_items = serializers.ListField(
        child=serializers.DictField(), min_length=1, max_length=100
    )


class DoctorCommissionPaymentCreateView(APIView):
    serializer_class = DoctorCommissionPaymentInputSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]

    def get_permissions(self) -> list[BasePermission]:
        self.permission_code = (
            "payroll.doctor.commission.view"
            if self.request.method in {"GET", "HEAD"}
            else "payroll.doctor.commission.pay"
        )
        return [IsAuthenticated(), HasWorkforcePermission()]

    @extend_schema(operation_id="doctor_commission_payments_list", responses=PageResponseSerializer)
    def get(self, request: Request) -> Response:
        allowed = {"doctor_id", "period_key", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        queryset = DoctorCommissionPayment.objects.select_related(
            "doctor", "expense", "expense_reversal", "reverses_payment"
        ).prefetch_related("allocations")
        doctor_id = request.query_params.get("doctor_id")
        period_key = request.query_params.get("period_key")
        if doctor_id:
            try:
                queryset = queryset.filter(doctor_id=UUID(doctor_id))
            except ValueError as exc:
                raise ValidationError({"doctor_id": "Invalid UUID."}) from exc
        if period_key:
            if not re.fullmatch(r"^\d{4}-(0[1-9]|1[0-2])$", period_key):
                raise ValidationError({"period_key": "Invalid period key."})
            queryset = queryset.filter(period_key=period_key)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(
            [
                {
                    "id": str(item.pk),
                    "doctor_id": str(item.doctor_id),
                    "doctor_name": item.doctor_name_snapshot,
                    "period_key": item.period_key,
                    "payment_date": item.payment_date,
                    "amount_rial": item.amount_rial,
                    "payment_method": item.payment_method,
                    "tracking_reference": item.tracking_reference,
                    "expense_id": str(item.expense_id) if item.expense_id else None,
                    "expense_reversal_id": str(item.expense_reversal_id)
                    if item.expense_reversal_id
                    else None,
                    "reverses_payment_id": str(item.reverses_payment_id)
                    if item.reverses_payment_id
                    else None,
                    "reversal_reason": item.reversal_reason,
                    "allocations": [
                        {
                            "id": str(allocation.pk),
                            "accrual_id": str(allocation.accrual_id)
                            if allocation.accrual_id
                            else None,
                            "bucket": allocation.bucket,
                            "amount_rial": allocation.amount_rial,
                            "reverses_allocation_id": str(allocation.reverses_allocation_id)
                            if allocation.reverses_allocation_id
                            else None,
                        }
                        for allocation in item.allocations.all()
                    ],
                    "created_at": item.created_at,
                }
                for item in (page or [])
            ]
        )

    @extend_schema(
        operation_id="doctor_commission_payments_create",
        responses={201: DoctorCommissionPaymentCreatedResponseSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = DoctorCommissionPaymentInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payment, outstanding = record_doctor_commission_payment(
                actor=request.user, **serializer.validated_data
            )
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.doctor_commission.payment.recorded",
            object_type="doctor_commission_payment",
            object_id=str(payment.pk),
            after={
                "doctor_id": str(payment.doctor_id),
                "period_key": payment.period_key,
                "amount_rial": payment.amount_rial,
                "expense_id": str(payment.expense_id),
                "outstanding_allocated_rial": outstanding,
            },
        )
        return Response(
            {
                "id": str(payment.pk),
                "expense_id": str(payment.expense_id),
                "amount_rial": payment.amount_rial,
            },
            status=status.HTTP_201_CREATED,
        )


class DoctorCommissionReversalInputSerializer(StrictInputSerializer):
    reversal_date = serializers.DateField()
    amount_rial = serializers.IntegerField(min_value=1)
    reason = serializers.CharField(min_length=3, max_length=500)
    allocation_items = serializers.ListField(
        child=serializers.DictField(), min_length=1, max_length=100
    )


class DoctorCommissionPaymentReversalView(APIView):
    serializer_class = DoctorCommissionReversalInputSerializer
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    permission_code = "payroll.doctor.commission.reverse"

    @extend_schema(
        operation_id="doctor_commission_payment_reverse",
        responses={201: DoctorCommissionPaymentReversedResponseSerializer},
    )
    @transaction.atomic
    def post(self, request: Request, payment_id: UUID) -> Response:
        serializer = DoctorCommissionReversalInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            payment = reverse_doctor_commission_payment(
                actor=request.user, payment_id=payment_id, **serializer.validated_data
            )
        except ValueError as exc:
            raise ValidationError({"detail": str(exc)}) from exc
        _audit(
            request,
            action="workforce.doctor_commission.payment.reversed",
            object_type="doctor_commission_payment",
            object_id=str(payment.pk),
            after={
                "original_payment_id": str(payment.reverses_payment_id),
                "doctor_id": str(payment.doctor_id),
                "amount_rial": payment.amount_rial,
                "reason": payment.reversal_reason,
                "expense_reversal_id": str(payment.expense_reversal_id)
                if payment.expense_reversal_id
                else None,
            },
        )
        return Response(
            {
                "id": str(payment.pk),
                "reverses_payment_id": str(payment.reverses_payment_id),
                "expense_reversal_id": str(payment.expense_reversal_id),
                "amount_rial": payment.amount_rial,
            },
            status=status.HTTP_201_CREATED,
        )
