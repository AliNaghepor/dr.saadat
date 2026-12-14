"""Permission-checked appointment endpoints."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Case, Count, Q, QuerySet, When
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
    AppointmentCancelSerializer,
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
from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.clinic.application.timezone import clinic_localdate, clinic_localtime
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.core.application.idempotency import idempotent_command
from dr_saadat.apps.patients.application.appointment_references import patient_exists
from dr_saadat.apps.workdays.application.commands import WorkdayStateConflict


class HasAppointmentPermission(BasePermission):
    """Require the explicit permission declared by an appointment endpoint."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permission", "")
        return bool(required) and request.user.has_perm(required)


def _visible_appointments() -> QuerySet[Appointment]:
    """Return appointments without archive-based patient filtering."""
    return Appointment.objects.all()


def _appointment_scope(user: Any) -> QuerySet[Appointment]:
    from dr_saadat.apps.identity.application_reception import is_reception

    rows = _visible_appointments()
    if is_reception(user):
        rows = rows.filter(appointment_date__gte=timezone.localdate())
    return rows


def _get_appointment(appointment_id: UUID, user: Any) -> Appointment:
    appointment = _appointment_scope(user).filter(pk=appointment_id).first()
    if appointment is None:
        raise Http404
    return appointment


def _serialize_appointment(appointment: Appointment, viewer: Any) -> dict[str, Any]:
    return AppointmentReadSerializer(
        appointment, context=appointment_read_context([appointment], viewer=viewer)
    ).data


class AppointmentCalendarCountQuery(serializers.Serializer):
    doctor_id = serializers.UUIDField()
    from_date = serializers.DateField()
    through_date = serializers.DateField()

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        length = (attrs["through_date"] - attrs["from_date"]).days + 1
        if not 1 <= length <= 31:
            raise ValidationError({"through_date": "Choose a range of 1–31 days."})
        return attrs


class AppointmentCalendarCountView(APIView):
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    required_permission = "appointments.read"

    @extend_schema(
        operation_id="appointments_calendar_counts",
        parameters=[AppointmentCalendarCountQuery],
        responses=inline_serializer(
            "AppointmentCalendarCounts",
            fields={
                "results": inline_serializer(
                    "AppointmentCalendarCount",
                    fields={
                        "date": serializers.DateField(),
                        "count": serializers.IntegerField(min_value=1),
                    },
                    many=True,
                ),
            },
        ),
    )
    def get(self, request: Request) -> Response:
        query = AppointmentCalendarCountQuery(data=request.query_params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data
        rows = (
            _appointment_scope(request.user)
            .filter(
                doctor_id=filters["doctor_id"],
                appointment_date__range=(filters["from_date"], filters["through_date"]),
            )
            .exclude(status__in=(Appointment.Status.CANCELLED, Appointment.Status.RESCHEDULED))
            .values("appointment_date")
            .annotate(count=Count("pk"))
            .order_by("appointment_date")
        )
        return Response(
            {
                "results": [
                    {"date": row["appointment_date"].isoformat(), "count": row["count"]}
                    for row in rows
                ]
            }
        )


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
        queryset = _appointment_scope(request.user)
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
            today = timezone.localdate()
            queryset = queryset.filter(patient_id=patient_id).order_by(
                Case(When(appointment_date__gte=today, then=0), default=1),
                Case(When(appointment_date__gte=today, then="appointment_date")),
                "-appointment_date",
                "start_time",
                "pk",
            )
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
            items, many=True, context=appointment_read_context(items, viewer=request.user)
        )
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(operation_id="appointments_create", request=AppointmentCreateSerializer)
    @idempotent_command("appointments.create")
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
            raise Conflict(code=exc.public_reason) from exc
        except WorkdayStateConflict as exc:
            raise Conflict(code="appointment_workday_closed") from exc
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
                "followup_status": appointment.followup_status,
            },
            request=request._request,
        )
        return Response(
            _serialize_appointment(appointment, request.user), status=status.HTTP_201_CREATED
        )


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
        appointment = _get_appointment(appointment_id, request.user)
        return Response(_serialize_appointment(appointment, request.user))

    @extend_schema(operation_id="appointments_update", request=AppointmentUpdateSerializer)
    @transaction.atomic
    def patch(self, request: Request, appointment_id: UUID) -> Response:
        _get_appointment(appointment_id, request.user)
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
            raise Conflict(code=exc.public_reason) from exc
        except WorkdayStateConflict as exc:
            raise Conflict(code="appointment_workday_closed") from exc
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
        return Response(_serialize_appointment(appointment, request.user))


class AppointmentCancelView(APIView):
    serializer_class = AppointmentReadSerializer
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    required_permission = "appointments.cancel"

    @extend_schema(
        operation_id="appointments_cancel",
        request=AppointmentCancelSerializer,
        responses=AppointmentReadSerializer,
    )
    @transaction.atomic
    @idempotent_command("appointments.appointment_cancel")
    def post(self, request: Request, appointment_id: UUID) -> Response:
        _get_appointment(appointment_id, request.user)
        serializer = AppointmentCancelSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            result = cancel_appointment(
                appointment_id=appointment_id,
                actor=request.user,
                reason=serializer.validated_data.get("reason", ""),
            )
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
        return Response(_serialize_appointment(cancelled, request.user))


class AppointmentHistoryView(APIView):
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    required_permission = "appointments.read"

    @extend_schema(
        operation_id="appointments_history",
        responses=AppointmentHistorySerializer(many=True),
    )
    def get(self, request: Request, appointment_id: UUID) -> Response:
        appointment = _get_appointment(appointment_id, request.user)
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
    @idempotent_command("appointments.reschedule")
    @transaction.atomic
    def post(self, request: Request, appointment_id: UUID) -> Response:
        if not request.user.has_perm("appointments.read"):
            raise PermissionDenied("You do not have permission to read appointment details.")
        _get_appointment(appointment_id, request.user)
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
            raise Conflict(code=exc.public_reason) from exc
        except WorkdayStateConflict as exc:
            raise Conflict(code="appointment_workday_closed") from exc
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
                "appointment": _serialize_appointment(original, request.user),
                "replacement": _serialize_appointment(replacement, request.user),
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
    @idempotent_command("appointments.appointment_patient_link")
    def post(self, request: Request, appointment_id: UUID) -> Response:
        if not request.user.has_perm("appointments.read"):
            raise PermissionDenied("You do not have permission to read appointment details.")
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to read patient records.")
        _get_appointment(appointment_id, request.user)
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
        return Response(_serialize_appointment(appointment, request.user))


class PatientUpcomingAppointmentsView(APIView):
    permission_classes = [IsAuthenticated, HasAppointmentPermission]
    required_permission = "appointments.read"

    @extend_schema(
        operation_id="patient_upcoming_appointments",
        parameters=[
            OpenApiParameter(
                "from_date",
                str,
                description="Include appointments on or after this ISO Gregorian date.",
            )
        ],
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
        allowed = {"from_date", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        if not patient_exists(patient_id):
            raise Http404
        today = clinic_localdate()
        current_time = clinic_localtime().replace(tzinfo=None).time()
        appointments = (
            _visible_appointments()
            .filter(
                patient_id=patient_id,
                status__in=[Appointment.Status.SCHEDULED, Appointment.Status.CONFIRMED],
            )
            .order_by("appointment_date", "start_time", "pk")
        )
        if "from_date" in request.query_params:
            raw_date = request.query_params["from_date"]
            try:
                from_date = parse_date(raw_date)
            except ValueError as exc:
                raise ValidationError({"from_date": "Use ISO date format YYYY-MM-DD."}) from exc
            if from_date is None or from_date.isoformat() != raw_date:
                raise ValidationError({"from_date": "Use ISO date format YYYY-MM-DD."})
            appointments = appointments.filter(appointment_date__gte=max(from_date, today))
        else:
            appointments = appointments.filter(
                Q(appointment_date__gt=today)
                | Q(appointment_date=today, start_time__gt=current_time)
            )
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(appointments, request, view=self)
        items = list(page or [])
        serializer = AppointmentReadSerializer(
            items, many=True, context=appointment_read_context(items, viewer=request.user)
        )
        return paginator.get_paginated_response(serializer.data)
