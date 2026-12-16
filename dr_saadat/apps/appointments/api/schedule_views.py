"""Permission-checked APIs for clinic-wide appointment policy."""

from collections.abc import Sequence
from typing import Any, cast

from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.appointments.api.schedule_serializers import (
    AppointmentSchedulingPolicyReadSerializer,
    AppointmentSchedulingPolicySerializer,
)
from dr_saadat.apps.appointments.models import AppointmentSchedulingPolicy
from dr_saadat.apps.audit.application.record import record_event


def _authenticated_actor(request: Request) -> Any:
    if not request.user.is_authenticated:
        raise PermissionDenied
    return cast(Any, request.user)


def _policy_data(policy: AppointmentSchedulingPolicy) -> dict[str, Any]:
    return {
        "allow_on_non_working_days": policy.allow_on_non_working_days,
        "default_duration_minutes": policy.default_duration_minutes,
    }


class HasSchedulePermission(BasePermission):
    """Require the explicit permission declared by a schedule endpoint."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permission", "")
        return bool(required) and _authenticated_actor(request).has_perm(required)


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
                "allow_on_non_working_days": False,
                "default_duration_minutes": 1,
                "updated_by": _authenticated_actor(request),
            },
        )
        policy = AppointmentSchedulingPolicy.objects.select_for_update().get(pk=1)
        before_data = _policy_data(policy)
        for field, value in serializer.validated_data.items():
            setattr(policy, field, value)
        policy.updated_by = _authenticated_actor(request)
        policy.save()
        record_event(
            actor=_authenticated_actor(request),
            action="appointments.schedule.policy_updated",
            module="appointments",
            object_type="appointment_scheduling_policy",
            object_id="1",
            before_data=before_data,
            after_data=_policy_data(policy),
            request=request._request,
        )
        return Response(AppointmentSchedulingPolicyReadSerializer(policy).data)
