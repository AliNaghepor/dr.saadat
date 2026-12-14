"""Permission-checked workday status, close and reopen endpoints."""

from datetime import date
from typing import Any, NoReturn

from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.identity.models import IdentityProfile
from dr_saadat.apps.workdays.api.serializers import (
    WorkdayCloseResponseSerializer,
    WorkdayCloseSerializer,
    WorkdayReadSerializer,
    WorkdayReopenResponseSerializer,
    WorkdayReopenSerializer,
)
from dr_saadat.apps.workdays.application.commands import (
    WorkdayInputInvalid,
    WorkdayNotFound,
    WorkdayStateConflict,
    close_workday,
    get_or_create_workday,
    prepare_workday_close,
    reopen_workday,
)
from dr_saadat.apps.workdays.models import Workday, WorkdayCloseSnapshot


class HasWorkdayPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permission", "")
        if not required or not request.user.has_perm(required):
            return False
        user_id = request.user.pk
        if user_id is None:
            return False
        profile = IdentityProfile.objects.filter(user_id=user_id).only("is_locked").first()
        return profile is None or not profile.is_locked


def _iso_date(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ValidationError({"business_date": "Use an ISO date (YYYY-MM-DD)."}) from exc


def _snapshot_payload(snapshot: WorkdayCloseSnapshot | None) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    return {
        "id": str(snapshot.pk),
        "version": snapshot.version,
        "totals": snapshot.totals,
        "sha256": snapshot.totals_sha256,
        "captured_at": snapshot.captured_at,
    }


def _handle_workday_error(exc: Exception) -> NoReturn:
    if isinstance(exc, WorkdayNotFound):
        raise Http404 from exc
    if isinstance(exc, WorkdayStateConflict):
        from dr_saadat.apps.core.api.exceptions import Conflict

        raise Conflict(str(exc)) from exc
    if isinstance(exc, WorkdayInputInvalid):
        raise ValidationError({"workday": str(exc)}) from exc
    if isinstance(exc, PermissionDenied):
        raise exc
    raise exc


class WorkdayCurrentView(APIView):
    serializer_class = WorkdayReadSerializer
    permission_classes = (IsAuthenticated, HasWorkdayPermission)
    required_permission = "workday.date.view"

    @extend_schema(operation_id="workday_current_read", responses=WorkdayReadSerializer)
    def get(self, request: Request) -> Response:
        workday = get_or_create_workday()
        snapshot = workday.snapshots.order_by("-version").first()
        return Response(
            {
                "id": str(workday.pk),
                "business_date": workday.business_date,
                "state": workday.state,
                "opened_at": workday.opened_at,
                "closed_at": workday.closed_at,
                "closed_by_label_snapshot": workday.closed_by_label_snapshot,
                "reopen_reason": workday.reopen_reason,
                "latest_snapshot": _snapshot_payload(snapshot),
            }
        )


class WorkdayDetailView(APIView):
    serializer_class = WorkdayReadSerializer
    permission_classes = (IsAuthenticated, HasWorkdayPermission)
    required_permission = "workday.date.view"

    @extend_schema(operation_id="workday_date_read", responses=WorkdayReadSerializer)
    def get(self, request: Request, business_date: str) -> Response:
        target = _iso_date(business_date)
        workday = Workday.objects.filter(business_date=target).first()
        if workday is None:
            raise Http404
        snapshot = workday.snapshots.order_by("-version").first()
        return Response(
            {
                "id": str(workday.pk),
                "business_date": workday.business_date,
                "state": workday.state,
                "opened_at": workday.opened_at,
                "closed_at": workday.closed_at,
                "closed_by_label_snapshot": workday.closed_by_label_snapshot,
                "reopened_by": workday.reopened_by_id,
                "reopen_reason": workday.reopen_reason,
                "latest_snapshot": _snapshot_payload(snapshot),
            }
        )


class WorkdayCloseView(APIView):
    serializer_class = WorkdayCloseSerializer
    permission_classes = (IsAuthenticated, HasWorkdayPermission)
    required_permission = "workday.close"

    @extend_schema(
        operation_id="workday_close",
        request=WorkdayCloseSerializer,
        responses=WorkdayCloseResponseSerializer,
    )
    def post(self, request: Request) -> Response:
        serializer = WorkdayCloseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        business_date = values.get("business_date")
        try:
            prepare_workday_close(actor=request.user, business_date=business_date)
            with transaction.atomic():
                workday, snapshot = close_workday(
                    actor=request.user,
                    business_date=business_date,
                    cash_counted_rial=values.get("cash_counted_rial"),
                    cash_variance_reason=values.get("cash_variance_reason", ""),
                )
                record_event(
                    action="workday.closed",
                    module="workdays",
                    actor=request.user,
                    object_type="workday",
                    object_id=str(workday.pk),
                    after_data={
                        "business_date": workday.business_date.isoformat(),
                        "snapshot_version": snapshot.version,
                        "totals_sha256": snapshot.totals_sha256,
                        "cashbox_counted_rial": snapshot.totals.get("cashbox_counted_rial"),
                        "cashbox_variance_rial": snapshot.totals.get("cashbox_variance_rial"),
                        "cashbox_reconciliation_status": snapshot.totals.get(
                            "cashbox_reconciliation_status", "not_counted"
                        ),
                    },
                    request=request._request,
                )
        except (WorkdayInputInvalid, WorkdayStateConflict, PermissionDenied) as exc:
            _handle_workday_error(exc)
        return Response(
            {
                "business_date": workday.business_date,
                "state": workday.state,
                "snapshot": _snapshot_payload(snapshot),
            },
            status=status.HTTP_200_OK,
        )


class WorkdayReopenView(APIView):
    serializer_class = WorkdayReopenSerializer
    permission_classes = (IsAuthenticated, HasWorkdayPermission)
    required_permission = "workday.reopen"

    @extend_schema(
        operation_id="workday_reopen",
        request=WorkdayReopenSerializer,
        responses=WorkdayReopenResponseSerializer,
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = WorkdayReopenSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            workday = reopen_workday(
                actor=request.user,
                business_date=values["business_date"],
                reason=values["reason"],
            )
        except (
            WorkdayInputInvalid,
            WorkdayStateConflict,
            WorkdayNotFound,
            PermissionDenied,
        ) as exc:
            _handle_workday_error(exc)
        record_event(
            action="workday.reopened",
            module="workdays",
            actor=request.user,
            object_type="workday",
            object_id=str(workday.pk),
            after_data={
                "business_date": workday.business_date.isoformat(),
                "reason": workday.reopen_reason,
                "latest_snapshot_version": workday.snapshots.order_by("-version")
                .values_list("version", flat=True)
                .first(),
            },
            request=request._request,
        )
        return Response(
            {
                "business_date": workday.business_date,
                "state": workday.state,
                "reason": workday.reopen_reason,
            }
        )
