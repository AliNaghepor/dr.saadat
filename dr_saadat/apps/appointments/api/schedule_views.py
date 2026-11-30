"""Permission-checked APIs for doctor schedules and appointment policy."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.appointments.api.schedule_serializers import (
    AppointmentSchedulingPolicyReadSerializer,
    AppointmentSchedulingPolicySerializer,
    DoctorScheduleExceptionReadSerializer,
    DoctorScheduleExceptionSerializer,
    DoctorWeeklyScheduleReadSerializer,
    DoctorWeeklyScheduleReplaceSerializer,
)
from dr_saadat.apps.appointments.models import (
    AppointmentSchedulingPolicy,
    DoctorScheduleException,
    DoctorWeeklySchedule,
)
from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.workforce.application.doctors import get_doctor_summary, lock_doctor


class HasSchedulePermission(BasePermission):
    """Require the explicit permission declared by a schedule endpoint."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permission", "")
        return bool(required) and request.user.has_perm(required)


class DoctorWeeklyScheduleView(APIView):
    permission_classes = [IsAuthenticated, HasSchedulePermission]

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "appointments.schedule.read"
            if self.request.method in {"GET", "HEAD"}
            else "appointments.schedule.manage"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="doctor_weekly_schedule_retrieve",
        responses=DoctorWeeklyScheduleReadSerializer(many=True),
    )
    def get(self, request: Request, doctor_id: UUID) -> Response:
        if get_doctor_summary(doctor_id) is None:
            raise Http404
        schedules = DoctorWeeklySchedule.objects.filter(doctor_id=doctor_id)
        return Response(DoctorWeeklyScheduleReadSerializer(schedules, many=True).data)

    @extend_schema(
        operation_id="doctor_weekly_schedule_replace",
        request=DoctorWeeklyScheduleReplaceSerializer,
        responses=DoctorWeeklyScheduleReadSerializer(many=True),
    )
    @transaction.atomic
    def put(self, request: Request, doctor_id: UUID) -> Response:
        if not lock_doctor(doctor_id):
            raise Http404
        serializer = DoctorWeeklyScheduleReplaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        days = serializer.validated_data["days"]
        DoctorWeeklySchedule.objects.filter(doctor_id=doctor_id).delete()
        DoctorWeeklySchedule.objects.bulk_create(
            [
                DoctorWeeklySchedule(doctor_id=doctor_id, updated_by=request.user, **day)
                for day in days
            ]
        )
        record_event(
            actor=request.user,
            action="appointments.schedule.weekly_replaced",
            module="appointments",
            object_type="doctor_schedule",
            object_id=str(doctor_id),
            after_data={"days_configured": len(days)},
            request=request._request,
        )
        schedules = DoctorWeeklySchedule.objects.filter(doctor_id=doctor_id)
        return Response(DoctorWeeklyScheduleReadSerializer(schedules, many=True).data)


class DoctorScheduleExceptionListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasSchedulePermission]

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "appointments.schedule.read"
            if self.request.method in {"GET", "HEAD"}
            else "appointments.schedule.manage"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="doctor_schedule_exceptions_list",
        responses=DoctorScheduleExceptionReadSerializer(many=True),
    )
    def get(self, request: Request, doctor_id: UUID) -> Response:
        if get_doctor_summary(doctor_id) is None:
            raise Http404
        exceptions = DoctorScheduleException.objects.filter(doctor_id=doctor_id)
        return Response(DoctorScheduleExceptionReadSerializer(exceptions, many=True).data)

    @extend_schema(
        operation_id="doctor_schedule_exception_save",
        request=DoctorScheduleExceptionSerializer,
        responses=DoctorScheduleExceptionReadSerializer,
    )
    @transaction.atomic
    def post(self, request: Request, doctor_id: UUID) -> Response:
        if not lock_doctor(doctor_id):
            raise Http404
        serializer = DoctorScheduleExceptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        exception, created = DoctorScheduleException.objects.get_or_create(
            doctor_id=doctor_id,
            exception_date=values["exception_date"],
            defaults={
                **values,
                "created_by": request.user,
                "updated_by": request.user,
            },
        )
        if not created:
            for field, value in values.items():
                setattr(exception, field, value)
            exception.updated_by = request.user
            exception.save()
        record_event(
            actor=request.user,
            action="appointments.schedule.exception_saved",
            module="appointments",
            object_type="doctor_schedule_exception",
            object_id=str(exception.pk),
            after_data={
                "doctor_id": str(doctor_id),
                "exception_date": exception.exception_date.isoformat(),
                "is_working": exception.is_working,
                "created": created,
            },
            request=request._request,
        )
        return Response(
            DoctorScheduleExceptionReadSerializer(exception).data,
            status=201 if created else 200,
        )


class DoctorScheduleExceptionDeleteView(APIView):
    permission_classes = [IsAuthenticated, HasSchedulePermission]
    required_permission = "appointments.schedule.manage"

    @extend_schema(operation_id="doctor_schedule_exception_delete", responses=None)
    @transaction.atomic
    def delete(self, request: Request, doctor_id: UUID, exception_id: int) -> Response:
        if not lock_doctor(doctor_id):
            raise Http404
        exception = DoctorScheduleException.objects.filter(
            pk=exception_id, doctor_id=doctor_id
        ).first()
        if exception is None:
            raise Http404
        exception_id_value = exception.pk
        exception_date = exception.exception_date.isoformat()
        exception.delete()
        record_event(
            actor=request.user,
            action="appointments.schedule.exception_deleted",
            module="appointments",
            object_type="doctor_schedule_exception",
            object_id=str(exception_id_value),
            before_data={"doctor_id": str(doctor_id), "exception_date": exception_date},
            request=request._request,
        )
        return Response(status=204)


class AppointmentSchedulingPolicyView(APIView):
    permission_classes = [IsAuthenticated, HasSchedulePermission]

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "appointments.schedule.read"
            if self.request.method in {"GET", "HEAD"}
            else "appointments.schedule.manage"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="appointment_scheduling_policy_retrieve",
        responses=AppointmentSchedulingPolicyReadSerializer,
    )
    def get(self, request: Request) -> Response:
        policy = AppointmentSchedulingPolicy.objects.filter(pk=1).first()
        if policy is None:
            return Response(
                {
                    "allow_outside_working_hours": False,
                    "allow_on_non_working_days": False,
                    "default_duration_minutes": 1,
                    "updated_by_id": None,
                    "updated_at": None,
                }
            )
        return Response(AppointmentSchedulingPolicyReadSerializer(policy).data)

    @extend_schema(
        operation_id="appointment_scheduling_policy_update",
        request=AppointmentSchedulingPolicySerializer,
        responses=AppointmentSchedulingPolicyReadSerializer,
    )
    @transaction.atomic
    def patch(self, request: Request) -> Response:
        serializer = AppointmentSchedulingPolicySerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        AppointmentSchedulingPolicy.objects.get_or_create(
            pk=1,
            defaults={
                "allow_outside_working_hours": False,
                "allow_on_non_working_days": False,
                "default_duration_minutes": 1,
                "updated_by": request.user,
            },
        )
        policy = AppointmentSchedulingPolicy.objects.select_for_update().get(pk=1)
        for field, value in serializer.validated_data.items():
            setattr(policy, field, value)
        policy.updated_by = request.user
        policy.save()
        record_event(
            actor=request.user,
            action="appointments.schedule.policy_updated",
            module="appointments",
            object_type="appointment_scheduling_policy",
            object_id="1",
            after_data=serializer.validated_data,
            request=request._request,
        )
        return Response(AppointmentSchedulingPolicyReadSerializer(policy).data)
