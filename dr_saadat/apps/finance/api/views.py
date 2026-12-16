"""Permission-checked API for clinic payment channels, patient tenders and expenses."""

from collections.abc import Sequence
from datetime import date
from typing import Any
from uuid import UUID

from django.http import Http404, HttpResponse
from django.utils.dateparse import parse_date
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.core.application.idempotency import idempotent_command
from dr_saadat.apps.finance.api.permissions import HasFinancePermissions
from dr_saadat.apps.finance.api.serializers import (
    CashboxAdjustmentCreateSerializer,
    CashboxBalanceSerializer,
    CashboxMovementListResponseSerializer,
    CashboxMovementReadSerializer,
    ClinicExpenseCreateSerializer,
    ClinicExpenseListResponseSerializer,
    ClinicExpenseReadSerializer,
    ClinicExpenseReversalCreateSerializer,
    ClinicExpenseReversalReadSerializer,
    ClinicReportResponseSerializer,
    PatientPaymentListResponseSerializer,
    PatientPaymentReadSerializer,
    PatientReceiptCreateSerializer,
    PaymentBreakdownReportSerializer,
    PaymentChannelCreateSerializer,
    PaymentChannelListResponseSerializer,
    PaymentChannelReadSerializer,
)
from dr_saadat.apps.finance.application.cashbox import (
    CashboxDuplicateSource,
    CashboxInputInvalid,
    CashboxReferenceUnavailable,
    correct_cash_patient_payment,
    create_payment_channel,
    deactivate_payment_channel,
    get_cashbox_balance,
    list_cashbox_movements,
    list_clinic_expenses,
    list_patient_payment_tenders,
    list_payment_channels,
    record_cashbox_adjustment,
    record_clinic_expense,
    reverse_clinic_expense,
)
from dr_saadat.apps.finance.application.clinic_reports import (
    REPORT_SECTIONS,
    SECTION_PERMISSIONS,
    ClinicReportInputInvalid,
    build_clinic_report,
    clinic_report_csv,
)
from dr_saadat.apps.finance.application.ledger import (
    LedgerDuplicateSource,
    LedgerInputInvalid,
    LedgerReferenceUnavailable,
    ZeroReceiptDuplicateSource,
    ZeroReceiptInputInvalid,
)
from dr_saadat.apps.finance.application.receipt_settlement import record_patient_receipt
from dr_saadat.apps.finance.application.reports import (
    FinanceReportInputInvalid,
    get_payment_breakdown_report,
)
from dr_saadat.apps.finance.models import ClinicExpense


def _parse_integer_query(
    request: Request,
    *,
    name: str,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    raw_value = request.query_params.get(name)
    if raw_value is None:
        return default
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValidationError({name: "Enter a valid integer."}) from exc
    if value < minimum or value > maximum:
        raise ValidationError({name: f"Value must be between {minimum} and {maximum}."})
    return value


def _parse_uuid_query(request: Request, *, name: str) -> UUID | None:
    raw_value = request.query_params.get(name)
    if raw_value is None:
        return None
    try:
        return UUID(raw_value)
    except ValueError as exc:
        raise ValidationError({name: "Enter a valid UUID."}) from exc


def _parse_date_query(request: Request, *, name: str) -> date | None:
    raw_value = request.query_params.get(name)
    if raw_value is None:
        return None
    parsed = parse_date(raw_value)
    if parsed is None:
        raise ValidationError({name: "Use an ISO date in YYYY-MM-DD format."})
    return parsed


class PaymentChannelListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasFinancePermissions]
    serializer_class = PaymentChannelReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "finance.payment_channel.manage"
            if self.request.method == "POST"
            else "finance.payment_channel.view"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="finance_payment_channels_list",
        responses={200: PaymentChannelListResponseSerializer},
    )
    def get(self, request: Request) -> Response:
        allowed = {"active_only", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        active_only = request.query_params.get("active_only", "true")
        if active_only not in {"true", "false"}:
            raise ValidationError({"active_only": "Use true or false."})
        queryset = list_payment_channels(
            actor=request.user,
            active_only=active_only == "true",
        )
        paginator = BoundedPageNumberPagination()
        page: list[Any] | None = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(PaymentChannelReadSerializer(page, many=True).data)

    @extend_schema(
        operation_id="finance_payment_channels_create",
        request=PaymentChannelCreateSerializer,
        responses={201: PaymentChannelReadSerializer},
    )
    @idempotent_command("finance.payment_channel_list_create")
    def post(self, request: Request) -> Response:
        serializer = PaymentChannelCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            channel = create_payment_channel(
                name=values["name"],
                channel_type=values["channel_type"],
                terminal_identifier=values.get("terminal_identifier", ""),
                bank_name=values.get("bank_name", ""),
                notes=values.get("notes", ""),
                actor=request.user,
                request=request._request,
            )
        except CashboxInputInvalid as exc:
            raise ValidationError({"payment_channel": str(exc)}) from exc
        return Response(
            PaymentChannelReadSerializer(channel).data,
            status=status.HTTP_201_CREATED,
        )


class PaymentChannelDeactivateView(APIView):
    permission_classes = [IsAuthenticated, HasFinancePermissions]
    serializer_class = PaymentChannelReadSerializer
    required_permission = "finance.payment_channel.manage"

    @extend_schema(
        operation_id="finance_payment_channels_deactivate",
        responses={200: PaymentChannelReadSerializer},
    )
    @idempotent_command("finance.payment_channel_deactivate")
    def post(self, request: Request, channel_id: UUID) -> Response:
        if request.data:
            raise ValidationError({"body": "This endpoint does not accept a request body."})
        try:
            channel = deactivate_payment_channel(
                channel_id=channel_id,
                actor=request.user,
                request=request._request,
            )
        except CashboxReferenceUnavailable as exc:
            raise Http404 from exc
        return Response(PaymentChannelReadSerializer(channel).data)


class PatientPaymentListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasFinancePermissions]
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "finance.patient_payment.record"
            if self.request.method == "POST"
            else "finance.patient_payment.view"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="finance_patient_payments_list",
        responses={200: PatientPaymentListResponseSerializer},
    )
    def get(self, request: Request) -> Response:
        allowed = {
            "patient_id",
            "date_from",
            "date_to",
            "tender_type",
            "payment_channel_id",
            "bank_account_channel_id",
            "limit",
            "offset",
        }
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        limit = _parse_integer_query(
            request,
            name="limit",
            default=50,
            minimum=1,
            maximum=100,
        )
        offset = _parse_integer_query(
            request,
            name="offset",
            default=0,
            minimum=0,
            maximum=1_000_000,
        )
        patient_id = _parse_uuid_query(request, name="patient_id")
        if patient_id is not None and not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to read patient records.")
        try:
            result = list_patient_payment_tenders(
                actor=request.user,
                patient_id=patient_id,
                date_from=_parse_date_query(request, name="date_from"),
                date_to=_parse_date_query(request, name="date_to"),
                tender_type=request.query_params.get("tender_type"),
                payment_channel_id=_parse_uuid_query(
                    request,
                    name="payment_channel_id",
                ),
                bank_account_channel_id=_parse_uuid_query(
                    request,
                    name="bank_account_channel_id",
                ),
                limit=limit,
                offset=offset,
            )
        except CashboxInputInvalid as exc:
            raise ValidationError({"filters": str(exc)}) from exc
        entries = result["entries"]
        next_offset = offset + len(entries)
        payload = {
            "count": result["total_count"],
            "limit": limit,
            "offset": offset,
            "next_offset": next_offset if next_offset < result["total_count"] else None,
            "results": entries,
        }
        return Response(PatientPaymentListResponseSerializer(payload).data)

    @extend_schema(
        operation_id="finance_patient_payments_create",
        request=PatientReceiptCreateSerializer,
        responses={201: PatientPaymentReadSerializer},
    )
    @idempotent_command("finance.patient_payment.create")
    def post(self, request: Request) -> Response:
        serializer = PatientReceiptCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            result = record_patient_receipt(
                discount_amount_rial=values["discount_amount_rial"],
                discount_reason=values.get("discount_reason", ""),
                patient_id=values["patient_id"],
                cash_amount_rial=values["cash_amount_rial"],
                card_amount_rial=values["card_amount_rial"],
                transfer_amount_rial=values.get("transfer_amount_rial", 0),
                salary_amount_rial=values.get("salary_amount_rial", 0),
                payment_channel_id=values.get("payment_channel_id"),
                tracking_number=values.get("tracking_number", ""),
                bank_account_channel_id=values.get("bank_account_channel_id"),
                payment_reference=values.get("payment_reference", ""),
                source_key=values["source_key"],
                description=values.get("description", "Patient payment"),
                actor=request.user,
                request=request._request,
            )
        except (CashboxInputInvalid, LedgerInputInvalid, ZeroReceiptInputInvalid) as exc:
            raise ValidationError({"payment": str(exc)}) from exc
        except CashboxReferenceUnavailable as exc:
            raise ValidationError({"payment_destination": str(exc)}) from exc
        except LedgerReferenceUnavailable as exc:
            raise Http404 from exc
        except (CashboxDuplicateSource, LedgerDuplicateSource, ZeroReceiptDuplicateSource) as exc:
            raise Conflict(str(exc)) from exc

        entry, tender, movement = result["entry"], result["tender"], result["movement"]
        zero = result.get("zero")
        discount = result.get("discount")
        assert tender is not None or zero is not None
        payload = {
            "ledger_entry_id": str(entry.pk) if entry else None,
            "tracking_serial": tender.tracking_serial if tender else None,
            "patient_id": values["patient_id"],
            "amount_rial": entry.amount_rial if entry else 0,
            "cash_amount_rial": tender.cash_amount_rial if tender else 0,
            "card_amount_rial": tender.card_amount_rial if tender else 0,
            "transfer_amount_rial": tender.transfer_amount_rial if tender else 0,
            "salary_amount_rial": tender.salary_amount_rial if tender else 0,
            "payment_channel_id": tender.payment_channel_id if tender else None,
            "tracking_number": tender.tracking_number if tender else "",
            "bank_account_channel_id": tender.bank_account_id if tender else None,
            "payment_reference": tender.payment_reference if tender else "",
            "cashbox_movement_id": str(movement.pk) if movement else None,
            "created_at": tender.created_at
            if tender
            else (zero.created_at if zero is not None else None),
        }
        if discount is not None:
            payload.update(
                discount_ledger_entry_id=discount.pk, discount_amount_rial=discount.amount_rial
            )
        if zero is not None:
            payload["zero_receipt_id"] = zero.pk
        return Response(
            PatientPaymentReadSerializer(payload).data,
            status=status.HTTP_201_CREATED,
        )


class PatientPaymentCorrectionView(APIView):
    permission_classes = [IsAuthenticated, HasFinancePermissions]
    required_permission = "finance.patient_payment.history"

    def post(self, request: Request, ledger_entry_id: UUID) -> Response:
        from rest_framework import serializers

        class CorrectionInput(serializers.Serializer):
            replacement_amount_rial = serializers.IntegerField(
                min_value=0, max_value=9223372036854775807
            )
            reason = serializers.CharField(min_length=3, max_length=500)

        serializer = CorrectionInput(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = correct_cash_patient_payment(
                ledger_entry_id=ledger_entry_id,
                actor=request.user,
                request=request._request,
                **serializer.validated_data,
            )
        except CashboxReferenceUnavailable as exc:
            raise Http404 from exc
        except (CashboxInputInvalid, LedgerInputInvalid) as exc:
            raise ValidationError({"payment": str(exc)}) from exc
        except (CashboxDuplicateSource, LedgerDuplicateSource) as exc:
            raise Conflict(str(exc)) from exc
        return Response(result)


class CashboxSummaryView(APIView):
    permission_classes = [IsAuthenticated, HasFinancePermissions]
    required_permission = "finance.cashbox.view"

    @extend_schema(
        operation_id="finance_cashbox_summary",
        responses={200: CashboxBalanceSerializer},
    )
    def get(self, request: Request) -> Response:
        if request.query_params:
            raise ValidationError({"query": "This endpoint does not accept query parameters."})
        return Response(get_cashbox_balance(actor=request.user))


class CashboxMovementListView(APIView):
    permission_classes = [IsAuthenticated, HasFinancePermissions]
    required_permission = "finance.cashbox.view"

    @extend_schema(
        operation_id="finance_cashbox_movements_list",
        responses={200: CashboxMovementListResponseSerializer},
    )
    def get(self, request: Request) -> Response:
        allowed = {
            "date_from",
            "date_to",
            "direction",
            "movement_type",
            "limit",
            "offset",
        }
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        limit = _parse_integer_query(
            request,
            name="limit",
            default=50,
            minimum=1,
            maximum=100,
        )
        offset = _parse_integer_query(
            request,
            name="offset",
            default=0,
            minimum=0,
            maximum=1_000_000,
        )
        try:
            result = list_cashbox_movements(
                actor=request.user,
                date_from=_parse_date_query(request, name="date_from"),
                date_to=_parse_date_query(request, name="date_to"),
                direction=request.query_params.get("direction"),
                movement_type=request.query_params.get("movement_type"),
                limit=limit,
                offset=offset,
            )
        except CashboxInputInvalid as exc:
            raise ValidationError({"filters": str(exc)}) from exc
        entries = result["entries"]
        next_offset = offset + len(entries)
        payload = {
            "count": result["total_count"],
            "limit": limit,
            "offset": offset,
            "next_offset": next_offset if next_offset < result["total_count"] else None,
            "results": entries,
        }
        return Response(CashboxMovementListResponseSerializer(payload).data)


class CashboxAdjustmentCreateView(APIView):
    permission_classes = [IsAuthenticated, HasFinancePermissions]
    required_permission = "finance.cashbox.adjust"

    @extend_schema(
        operation_id="finance_cashbox_adjustment_create",
        request=CashboxAdjustmentCreateSerializer,
        responses={201: CashboxMovementReadSerializer},
    )
    @idempotent_command("finance.cashbox.adjustment.create")
    def post(self, request: Request) -> Response:
        serializer = CashboxAdjustmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            movement = record_cashbox_adjustment(
                direction=values["direction"],
                amount_rial=values["amount_rial"],
                reason=values["reason"],
                source_key=values["source_key"],
                opening_balance=values.get("opening_balance", False),
                actor=request.user,
                request=request._request,
            )
        except CashboxInputInvalid as exc:
            raise ValidationError({"cashbox": str(exc)}) from exc
        except CashboxDuplicateSource as exc:
            raise Conflict(str(exc)) from exc
        return Response(
            CashboxMovementReadSerializer(movement).data,
            status=status.HTTP_201_CREATED,
        )


class ClinicExpenseListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasFinancePermissions]
    serializer_class = ClinicExpenseReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "finance.expense.create" if self.request.method == "POST" else "finance.expense.view"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="finance_expenses_list",
        responses={200: ClinicExpenseListResponseSerializer},
    )
    def get(self, request: Request) -> Response:
        allowed = {
            "date_from",
            "date_to",
            "category",
            "payment_method",
            "limit",
            "offset",
        }
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        limit = _parse_integer_query(
            request,
            name="limit",
            default=50,
            minimum=1,
            maximum=100,
        )
        offset = _parse_integer_query(
            request,
            name="offset",
            default=0,
            minimum=0,
            maximum=1_000_000,
        )
        try:
            result = list_clinic_expenses(
                actor=request.user,
                date_from=_parse_date_query(request, name="date_from"),
                date_to=_parse_date_query(request, name="date_to"),
                category=request.query_params.get("category"),
                payment_method=request.query_params.get("payment_method"),
                limit=limit,
                offset=offset,
            )
        except CashboxInputInvalid as exc:
            raise ValidationError({"filters": str(exc)}) from exc
        entries = result["entries"]
        next_offset = offset + len(entries)
        payload = {
            "count": result["total_count"],
            "limit": limit,
            "offset": offset,
            "next_offset": next_offset if next_offset < result["total_count"] else None,
            "results": entries,
            "page_gross_amount_rial": result["page_gross_amount_rial"],
            "page_reversed_amount_rial": result["page_reversed_amount_rial"],
            "page_net_amount_rial": result["page_net_amount_rial"],
        }
        return Response(ClinicExpenseListResponseSerializer(payload).data)

    @extend_schema(
        operation_id="finance_expenses_create",
        request=ClinicExpenseCreateSerializer,
        responses={201: ClinicExpenseReadSerializer},
    )
    @idempotent_command("finance.expense.create")
    def post(self, request: Request) -> Response:
        serializer = ClinicExpenseCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            expense, movement = record_clinic_expense(
                expense_date=values["expense_date"],
                category=values["category"],
                description=values["description"],
                amount_rial=values["amount_rial"],
                payment_method=values["payment_method"],
                payment_channel_id=values.get("payment_channel_id"),
                payment_reference=values.get("payment_reference", ""),
                source_key=values["source_key"],
                payee=values.get("payee", ""),
                actor=request.user,
                request=request._request,
            )
        except CashboxInputInvalid as exc:
            raise ValidationError({"expense": str(exc)}) from exc
        except CashboxReferenceUnavailable as exc:
            raise ValidationError({"payment_channel_id": str(exc)}) from exc
        except CashboxDuplicateSource as exc:
            raise Conflict(str(exc)) from exc
        payload = dict(ClinicExpenseReadSerializer(expense).data)
        payload["cashbox_movement_id"] = str(movement.pk) if movement else None
        return Response(payload, status=status.HTTP_201_CREATED)


class ClinicExpenseReversalCreateView(APIView):
    permission_classes = [IsAuthenticated, HasFinancePermissions]
    required_permission = "finance.expense.reverse"

    @extend_schema(
        operation_id="finance_expenses_reverse",
        request=ClinicExpenseReversalCreateSerializer,
        responses={201: ClinicExpenseReversalReadSerializer},
    )
    @idempotent_command("finance.expense.reverse")
    def post(self, request: Request, expense_id: UUID) -> Response:
        if not ClinicExpense.objects.filter(pk=expense_id).exists():
            raise Http404
        serializer = ClinicExpenseReversalCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            reversal, movement = reverse_clinic_expense(
                expense_id=expense_id,
                reversal_date=values["reversal_date"],
                amount_rial=values["amount_rial"],
                reason=values["reason"],
                source_key=values["source_key"],
                actor=request.user,
                request=request._request,
            )
        except CashboxInputInvalid as exc:
            raise ValidationError({"reversal": str(exc)}) from exc
        except CashboxReferenceUnavailable as exc:
            raise Http404 from exc
        except CashboxDuplicateSource as exc:
            raise Conflict(str(exc)) from exc
        payload = {
            "id": str(reversal.pk),
            "expense_id": str(reversal.expense_id),
            "reversal_date": reversal.reversal_date,
            "amount_rial": reversal.amount_rial,
            "reason": reversal.reason,
            "cashbox_movement_id": str(movement.pk) if movement else None,
            "created_at": reversal.created_at,
        }
        return Response(
            ClinicExpenseReversalReadSerializer(payload).data,
            status=status.HTTP_201_CREATED,
        )


class PaymentBreakdownReportView(APIView):
    permission_classes = [IsAuthenticated, HasFinancePermissions]
    required_permission = "finance.reports"

    @extend_schema(
        operation_id="finance_payment_breakdown_report",
        parameters=[
            OpenApiParameter(
                name="date_from",
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Inclusive start date (YYYY-MM-DD).",
            ),
            OpenApiParameter(
                name="date_to",
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Inclusive end date (YYYY-MM-DD).",
            ),
        ],
        responses={
            200: PaymentBreakdownReportSerializer,
            400: OpenApiTypes.OBJECT,
            403: OpenApiTypes.OBJECT,
        },
    )
    def get(self, request: Request) -> Response:
        allowed = {"date_from", "date_to"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})

        date_from = _parse_date_query(request, name="date_from")
        date_to = _parse_date_query(request, name="date_to")
        try:
            payload = get_payment_breakdown_report(
                actor=request.user,
                date_from=date_from,
                date_to=date_to,
            )
        except FinanceReportInputInvalid as exc:
            raise ValidationError({"date_range": str(exc)}) from exc
        response = Response(PaymentBreakdownReportSerializer(payload).data)
        response["Cache-Control"] = "private, no-store"
        return response


class ClinicReportView(APIView):
    """Permission-aware aggregate reports and CSV exports for clinic operations."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="clinic_reports_summary",
        parameters=[
            OpenApiParameter(
                name="date_from",
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Inclusive start date (YYYY-MM-DD).",
            ),
            OpenApiParameter(
                name="date_to",
                type=OpenApiTypes.DATE,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Inclusive end date (YYYY-MM-DD).",
            ),
            OpenApiParameter(
                name="sections",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Comma-separated sections: patients,appointments,treatments,finance.",
            ),
            OpenApiParameter(
                name="export_format",
                type=OpenApiTypes.STR,
                location=OpenApiParameter.QUERY,
                required=False,
                enum=["json", "csv"],
            ),
        ],
        responses={
            200: ClinicReportResponseSerializer,
            (200, "text/csv"): OpenApiTypes.BINARY,
            400: OpenApiTypes.OBJECT,
            403: OpenApiTypes.OBJECT,
        },
    )
    def get(self, request: Request) -> Response | HttpResponse:
        allowed = {"date_from", "date_to", "sections", "export_format"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})

        output_format = request.query_params.get("export_format", "json")
        if output_format not in {"json", "csv"}:
            raise ValidationError({"export_format": "Use json or csv."})

        raw_sections = request.query_params.get("sections")
        if raw_sections is None:
            sections = tuple(
                section
                for section in REPORT_SECTIONS
                if all(
                    request.user.has_perm(permission) for permission in SECTION_PERMISSIONS[section]
                )
            )
            if not sections:
                raise PermissionDenied("No clinic report permissions are assigned.")
        else:
            sections = tuple(part.strip() for part in raw_sections.split(",") if part.strip())

        try:
            payload = build_clinic_report(
                actor=request.user,
                date_from=_parse_date_query(request, name="date_from"),
                date_to=_parse_date_query(request, name="date_to"),
                sections=sections,
            )
        except ClinicReportInputInvalid as exc:
            raise ValidationError({"report": str(exc)}) from exc
        except FinanceReportInputInvalid as exc:
            raise ValidationError({"finance": str(exc)}) from exc

        if output_format == "csv":
            return clinic_report_csv(payload)
        response = Response(ClinicReportResponseSerializer(payload).data)
        response["Cache-Control"] = "private, no-store"
        return response
