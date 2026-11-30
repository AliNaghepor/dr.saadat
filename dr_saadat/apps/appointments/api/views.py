"""Permission-checked appointment endpoints."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import Http404
from django.utils.dateparse import parse_date
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.appointments.api.serializers import (
    AppointmentCreateSerializer,
    AppointmentHistorySerializer,
    AppointmentReadSerializer,
    AppointmentUpdateSerializer,
    appointment_read_context,
)
from dr_saadat.apps.appointments.application.commands import (
    AppointmentReferenceUnavailable,
    AppointmentStateConflict,
    AppointmentTimeConflict,
    cancel_appointment,
    create_appointment,
    update_appointment,
)
from dr_saadat.apps.appointments.application.schedule_rules import AppointmentScheduleConflict
from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.core.domain.jalali import parse_jalali_date
from dr_saadat.apps.patients.application.appointment_references import (
    visible_appointment_patient_ids,
)


class HasAppointmentPermission(BasePermission):
    """Require the explicit permission declared by an appointment endpoint."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permission", "")
        return bool(required) and request.user.has_perm(required)


def _visible_appointments(user: Any) -> QuerySet[Appointment]:
    queryset = Appointment.objects.all()
    if not user.has_perm("patients.archive"):
        visible_patient_ids = visible_appointment_patient_ids()
        queryset = queryset.filter(
            Q(patient_id__isnull=True) | Q(patient_id__in=visible_patient_ids)
        )
    return queryset


def _get_appointment(appointment_id: UUID, *, user: Any) -> Appointment:
    appointment = _visible_appointments(user).filter(pk=appointment_id).first()
    if appointment is None:
        raise Http404
    return appointment


class AppointmentListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    serializer_class = AppointmentCreateSerializer

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "appointments.read" if self.request.method in {"GET", "HEAD"} else "appointments.create"
        )
        return super().get_permissions()

    @extend_schema(operation_id="appointments_list")
    def get(self, request: Request) -> Response:
        allowed = {
            "date",
            "date_jalali",
            "doctor_id",
            "patient_id",
            "status",
            "followup_status",
            "page",
            "page_size",
        }
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        if "date" in request.query_params and "date_jalali" in request.query_params:
            raise ValidationError({"date": "Provide only one date calendar representation."})
        queryset = _visible_appointments(request.user)
        if "date_jalali" in request.query_params:
            try:
                appointment_date = parse_jalali_date(request.query_params["date_jalali"])
            except ValueError as exc:
                raise ValidationError({"date_jalali": "Enter a valid Jalali date."}) from exc
            queryset = queryset.filter(appointment_date=appointment_date)
        if "date" in request.query_params:
            appointment_date = parse_date(request.query_params["date"])
            if appointment_date is None:
                raise ValidationError({"date": "Use ISO date format YYYY-MM-DD."})
            queryset = queryset.filter(appointment_date=appointment_date)
        if "doctor_id" in request.query_params:
            try:
                doctor_id = UUID(request.query_params["doctor_id"])
            except ValueError as exc:
                raise ValidationError({"doctor_id": "Enter a valid UUID."}) from exc
            queryset = queryset.filter(doctor_id=doctor_id)
        if "patient_id" in request.query_params:
            try:
                patient_id = UUID(request.query_params["patient_id"])
            except ValueError as exc:
                raise ValidationError({"patient_id": "Enter a valid UUID."}) from exc
            queryset = queryset.filter(patient_id=patient_id)
        if "status" in request.query_params:
            value = request.query_params["status"]
            if value not in Appointment.Status.values:
                raise ValidationError({"status": "Unsupported appointment status."})
            queryset = queryset.filter(status=value)
        if "followup_status" in request.query_params:
            value = request.query_params["followup_status"]
            if value not in Appointment.FollowupStatus.values:
                raise ValidationError({"followup_status": "Unsupported follow-up status."})
            queryset = queryset.filter(followup_status=value)

        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        items = list(page or [])
        serializer = AppointmentReadSerializer(
            items, many=True, context=appointment_read_context(items)
        )
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(operation_id="appointments_create", request=AppointmentCreateSerializer)
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = AppointmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("patient_id") is not None and not request.user.has_perm(
            "patients.read"
        ):
            raise PermissionDenied("You do not have permission to book an existing patient.")
        try:
            appointment = create_appointment(actor=request.user, values=serializer.validated_data)
        except AppointmentReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        except AppointmentTimeConflict as exc:
            raise Conflict(str(exc)) from exc
        except AppointmentScheduleConflict as exc:
            raise Conflict(str(exc)) from exc
        record_event(
            actor=request.user,
            action="appointments.created",
            module="appointments",
            object_type="appointment",
            object_id=str(appointment.pk),
            after_data={
                "appointment_number": appointment.appointment_number,
                "doctor_id": str(appointment.doctor_id),
                "patient_id": str(appointment.patient_id) if appointment.patient_id else None,
                "appointment_date": appointment.appointment_date.isoformat(),
                "start_time": appointment.start_time.isoformat(),
                "status": appointment.status,
            },
            request=request._request,
        )
        return Response(AppointmentReadSerializer(appointment).data, status=status.HTTP_201_CREATED)


class AppointmentDetailView(APIView):
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    serializer_class = AppointmentReadSerializer

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "appointments.read" if self.request.method in {"GET", "HEAD"} else "appointments.update"
        )
        return super().get_permissions()

    @extend_schema(operation_id="appointments_retrieve")
    def get(self, request: Request, appointment_id: UUID) -> Response:
        appointment = _get_appointment(appointment_id, user=request.user)
        return Response(AppointmentReadSerializer(appointment).data)

    @extend_schema(operation_id="appointments_update", request=AppointmentUpdateSerializer)
    @transaction.atomic
    def patch(self, request: Request, appointment_id: UUID) -> Response:
        _get_appointment(appointment_id, user=request.user)
        serializer = AppointmentUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        try:
            result = update_appointment(
                appointment_id=appointment_id, actor=request.user, values=values
            )
        except AppointmentReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        except AppointmentStateConflict as exc:
            raise Conflict(str(exc)) from exc
        except AppointmentTimeConflict as exc:
            raise Conflict(str(exc)) from exc
        except AppointmentScheduleConflict as exc:
            raise Conflict(str(exc)) from exc
        if result is None:
            raise Http404
        appointment, before = result
        record_event(
            actor=request.user,
            action="appointments.updated",
            module="appointments",
            object_type="appointment",
            object_id=str(appointment.pk),
            before_data=before,
            after_data={
                "appointment_date": appointment.appointment_date.isoformat(),
                "start_time": appointment.start_time.isoformat(),
                "duration_minutes": appointment.duration_minutes,
                "status": appointment.status,
                "followup_status": appointment.followup_status,
                "changed_fields": sorted(values),
            },
            request=request._request,
        )
        return Response(AppointmentReadSerializer(appointment).data)


class AppointmentCancelView(APIView):
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    required_permission = "appointments.cancel"

    @extend_schema(operation_id="appointments_cancel")
    @transaction.atomic
    def post(self, request: Request, appointment_id: UUID) -> Response:
        _get_appointment(appointment_id, user=request.user)
        try:
            result = cancel_appointment(appointment_id=appointment_id, actor=request.user)
        except AppointmentStateConflict as exc:
            raise Conflict(str(exc)) from exc
        if result is None:
            raise Http404
        cancelled, previous_status = result
        if previous_status != Appointment.Status.CANCELLED:
            record_event(
                actor=request.user,
                action="appointments.cancelled",
                module="appointments",
                object_type="appointment",
                object_id=str(cancelled.pk),
                before_data={"status": previous_status},
                after_data={"status": cancelled.status},
                request=request._request,
            )
        return Response(AppointmentReadSerializer(cancelled).data)


class AppointmentHistoryView(APIView):
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    required_permission = "appointments.read"

    @extend_schema(operation_id="appointments_history")
    def get(self, request: Request, appointment_id: UUID) -> Response:
        appointment = _get_appointment(appointment_id, user=request.user)
        history = appointment.history.select_related("changed_by").all()
        return Response(AppointmentHistorySerializer(history, many=True).data)
