"""Permission-checked appointment endpoints."""

import hashlib
import json
from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.contrib.auth import get_user_model
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import Http404
from django.utils import timezone
from django.utils.dateparse import parse_date
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.appointments.api.serializers import (
    AppointmentCreateSerializer,
    AppointmentHistorySerializer,
    AppointmentPatientLinkSerializer,
    AppointmentReadSerializer,
    AppointmentRescheduleSerializer,
    AppointmentUpdateSerializer,
    appointment_read_context,
)
from dr_saadat.apps.appointments.application.commands import (
    AppointmentReferenceUnavailable,
    AppointmentStateConflict,
    AppointmentTimeConflict,
    cancel_appointment,
    create_appointment,
    link_temporary_patient,
    reschedule_appointment,
    update_appointment,
)
from dr_saadat.apps.appointments.application.schedule_rules import AppointmentScheduleConflict
from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.patients.application.appointment_references import patient_exists


class HasAppointmentPermission(BasePermission):
    """Require the explicit permission declared by an appointment endpoint."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permission", "")
        return bool(required) and request.user.has_perm(required)


def _visible_appointments() -> QuerySet[Appointment]:
    """Return appointments without archive-based patient filtering."""
    return Appointment.objects.all()


def _get_appointment(appointment_id: UUID) -> Appointment:
    appointment = _visible_appointments().filter(pk=appointment_id).first()
    if appointment is None:
        raise Http404
    return appointment


def _appointment_request_hash(values: dict[str, Any]) -> str:
    payload = json.dumps(values, cls=DjangoJSONEncoder, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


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
        queryset = _visible_appointments()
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

    @extend_schema(
        operation_id="appointments_create",
        request=AppointmentCreateSerializer,
        parameters=[
            OpenApiParameter(
                name="Idempotency-Key",
                location=OpenApiParameter.HEADER,
                required=False,
                type=str,
                description=(
                    "Reuse the same key for retries of one booking. Same key with a different "
                    "validated payload returns HTTP 409."
                ),
            )
        ],
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = AppointmentCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("patient_id") is not None and not request.user.has_perm(
            "patients.read"
        ):
            raise PermissionDenied("You do not have permission to book an existing patient.")
        idempotency_key = request.headers.get("Idempotency-Key")
        request_hash = ""
        if idempotency_key is not None:
            idempotency_key = idempotency_key.strip()
            if (
                not idempotency_key
                or len(idempotency_key) > 128
                or any(ord(char) < 33 or ord(char) > 126 for char in idempotency_key)
            ):
                raise ValidationError(
                    {"Idempotency-Key": "Use 1-128 visible ASCII characters."}
                )
            request_hash = _appointment_request_hash(serializer.validated_data)
            # Serialize requests for one actor before checking the unique key. The database
            # constraint remains the final guard against duplicate bookings.
            get_user_model().objects.select_for_update().get(pk=request.user.pk)
            existing = Appointment.objects.filter(
                created_by=request.user, idempotency_key=idempotency_key
            ).first()
            if existing is not None:
                if existing.idempotency_request_hash != request_hash:
                    raise Conflict(
                        "This Idempotency-Key was already used with a different request."
                    )
                replay = Response(
                    AppointmentReadSerializer(existing).data,
                    status=status.HTTP_201_CREATED,
                )
                replay["Idempotency-Replayed"] = "true"
                return replay
        try:
            appointment = create_appointment(
                actor=request.user,
                values=serializer.validated_data,
                idempotency_key=idempotency_key or "",
                idempotency_request_hash=request_hash,
            )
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
        response = Response(
            AppointmentReadSerializer(appointment).data, status=status.HTTP_201_CREATED
        )
        if idempotency_key is not None:
            response["Idempotency-Replayed"] = "false"
        return response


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
        appointment = _get_appointment(appointment_id)
        return Response(AppointmentReadSerializer(appointment).data)

    @extend_schema(operation_id="appointments_update", request=AppointmentUpdateSerializer)
    @transaction.atomic
    def patch(self, request: Request, appointment_id: UUID) -> Response:
        _get_appointment(appointment_id)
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
                "doctor_id": str(appointment.doctor_id),
                "appointment_date": appointment.appointment_date.isoformat(),
                "start_time": appointment.start_time.isoformat(),
                "duration_minutes": appointment.duration_minutes,
                "reason": appointment.reason,
                "status": appointment.status,
                "followup_status": appointment.followup_status,
                "changed_fields": sorted(values),
            },
            request=request._request,
        )
        return Response(AppointmentReadSerializer(appointment).data)


class AppointmentCancelView(APIView):
    serializer_class = AppointmentReadSerializer
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    required_permission = "appointments.cancel"

    @extend_schema(
        operation_id="appointments_cancel",
        request=None,
        responses=AppointmentReadSerializer,
    )
    @transaction.atomic
    def post(self, request: Request, appointment_id: UUID) -> Response:
        _get_appointment(appointment_id)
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

    @extend_schema(
        operation_id="appointments_history",
        responses=AppointmentHistorySerializer(many=True),
    )
    def get(self, request: Request, appointment_id: UUID) -> Response:
        appointment = _get_appointment(appointment_id)
        history = appointment.history.select_related("changed_by").all()
        return Response(AppointmentHistorySerializer(history, many=True).data)


class AppointmentRescheduleView(APIView):
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    required_permission = "appointments.reschedule"

    @extend_schema(
        operation_id="appointments_reschedule",
        request=AppointmentRescheduleSerializer,
        responses=inline_serializer(
            name="AppointmentRescheduleResponse",
            fields={
                "appointment": AppointmentReadSerializer(),
                "replacement": AppointmentReadSerializer(),
            },
        ),
    )
    @transaction.atomic
    def post(self, request: Request, appointment_id: UUID) -> Response:
        if not request.user.has_perm("appointments.read"):
            raise PermissionDenied("You do not have permission to read appointment details.")
        _get_appointment(appointment_id)
        serializer = AppointmentRescheduleSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = reschedule_appointment(
                appointment_id=appointment_id,
                actor=request.user,
                values=dict(serializer.validated_data),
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
        original, replacement, before = result
        record_event(
            actor=request.user,
            action="appointments.rescheduled",
            module="appointments",
            object_type="appointment",
            object_id=str(original.pk),
            before_data=before,
            after_data={
                "status": original.status,
                "replacement_appointment_id": str(replacement.pk),
                "replacement_appointment_number": replacement.appointment_number,
                "replacement_date": replacement.appointment_date.isoformat(),
                "replacement_start_time": replacement.start_time.isoformat(),
                "replacement_doctor_id": str(replacement.doctor_id),
            },
            request=request._request,
        )
        return Response(
            {
                "appointment": AppointmentReadSerializer(original).data,
                "replacement": AppointmentReadSerializer(replacement).data,
            },
            status=status.HTTP_201_CREATED,
        )


class AppointmentPatientLinkView(APIView):
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    required_permission = "appointments.patient.link"

    @extend_schema(
        operation_id="appointments_link_temporary_patient",
        request=AppointmentPatientLinkSerializer,
        responses=AppointmentReadSerializer,
    )
    @transaction.atomic
    def post(self, request: Request, appointment_id: UUID) -> Response:
        if not request.user.has_perm("appointments.read"):
            raise PermissionDenied("You do not have permission to read appointment details.")
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to read patient records.")
        _get_appointment(appointment_id)
        serializer = AppointmentPatientLinkSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            appointment = link_temporary_patient(
                appointment_id=appointment_id,
                patient_id=serializer.validated_data["patient_id"],
                actor=request.user,
                note=serializer.validated_data.get("note", ""),
            )
        except AppointmentReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        except AppointmentStateConflict as exc:
            raise Conflict(str(exc)) from exc
        except AppointmentTimeConflict as exc:
            raise Conflict(str(exc)) from exc
        if appointment is None:
            raise Http404
        record_event(
            actor=request.user,
            action="appointments.temporary_patient_linked",
            module="appointments",
            object_type="appointment",
            object_id=str(appointment.pk),
            before_data={"patient_source": "temporary"},
            after_data={"patient_id": str(appointment.patient_id)},
            request=request._request,
        )
        return Response(AppointmentReadSerializer(appointment).data)


class PatientUpcomingAppointmentsView(APIView):
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    required_permission = "appointments.read"

    @extend_schema(
        operation_id="patient_upcoming_appointments",
        responses=inline_serializer(
            name="PatientUpcomingAppointmentsResponse",
            fields={
                "count": serializers.IntegerField(),
                "next": serializers.URLField(allow_null=True),
                "previous": serializers.URLField(allow_null=True),
                "results": AppointmentReadSerializer(many=True),
            },
        ),
    )
    def get(self, request: Request, patient_id: UUID) -> Response:
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to read patient records.")
        allowed = {"page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        if not patient_exists(patient_id):
            raise Http404
        today = timezone.localdate()
        current_time = timezone.localtime().replace(tzinfo=None).time()
        appointments = (
            _visible_appointments()
            .filter(
                patient_id=patient_id,
                status__in=[Appointment.Status.SCHEDULED, Appointment.Status.CONFIRMED],
            )
            .filter(
                Q(appointment_date__gt=today)
                | Q(appointment_date=today, start_time__gt=current_time)
            )
            .order_by("appointment_date", "start_time", "pk")
        )
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(appointments, request, view=self)
        items = list(page or [])
        serializer = AppointmentReadSerializer(
            items, many=True, context=appointment_read_context(items)
        )
        return paginator.get_paginated_response(serializer.data)
