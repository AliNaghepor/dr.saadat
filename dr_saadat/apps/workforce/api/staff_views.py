"""Permission-protected staff directory endpoints."""

from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.workforce.api.staff_serializers import StaffMemberSerializer
from dr_saadat.apps.workforce.models import StaffMember


class HasStaffDirectoryPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        if request.method in {"GET", "HEAD"}:
            return request.user.has_perm("staff.directory.view") or request.user.has_perm(
                "staff.directory.manage"
            )
        return bool(request.user.has_perm("staff.directory.manage"))


def _require_link_authority(
    request: Request, serializer: StaffMemberSerializer, staff: StaffMember | None = None
) -> None:
    if "linked_user" not in serializer.validated_data:
        return
    linked = serializer.validated_data["linked_user"]
    previous_id = staff.linked_user_id if staff is not None else None
    if (linked.pk if linked is not None else None) == previous_id:
        return
    # Linked identity controls the scope of self-service payroll reads.
    if not all(
        request.user.has_perm(code)
        for code in (
            "users.manage",
            "payroll.period.manage",
            "payroll.compensation.manage",
            "staff.shift.manage",
        )
    ):
        raise PermissionDenied(
            "Changing payroll identity linkage requires user and workforce administration."
        )


class StaffMemberListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasStaffDirectoryPermission]
    serializer_class = StaffMemberSerializer

    def get(self, request: Request) -> Response:
        allowed = {"q", "status", "position_code", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )

        queryset = StaffMember.objects.select_related("linked_user").all()
        query = request.query_params.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(full_name__icontains=query)
                | Q(phone__icontains=query)
                | Q(mobile__icontains=query)
                | Q(position_code__icontains=query)
            )
        staff_status = request.query_params.get("status", "").strip()
        if staff_status:
            valid_statuses = {choice[0] for choice in StaffMember.Status.choices}
            if staff_status not in valid_statuses:
                raise ValidationError({"status": "Unsupported staff status."})
            queryset = queryset.filter(status=staff_status)
        position_code = request.query_params.get("position_code", "").strip().lower()
        if position_code:
            queryset = queryset.filter(position_code=position_code)

        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(StaffMemberSerializer(page, many=True).data)

    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = StaffMemberSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _require_link_authority(request, serializer)
        try:
            staff_member = serializer.save(created_by=request.user, updated_by=request.user)
        except IntegrityError as exc:
            raise Conflict("The linked user is already assigned to another staff profile.") from exc

        record_event(
            actor=request.user,
            action="workforce.staff.created",
            module="workforce",
            object_type="staff_member",
            object_id=str(staff_member.pk),
            after_data={
                "full_name": staff_member.full_name,
                "position_code": staff_member.position_code,
                "status": staff_member.status,
            },
            request=request._request,
        )
        return Response(
            StaffMemberSerializer(staff_member).data,
            status=status.HTTP_201_CREATED,
        )


class StaffMemberDetailView(APIView):
    permission_classes = [IsAuthenticated, HasStaffDirectoryPermission]
    serializer_class = StaffMemberSerializer

    def get(self, request: Request, staff_id: UUID) -> Response:
        staff_member = StaffMember.objects.select_related("linked_user").filter(pk=staff_id).first()
        if staff_member is None:
            raise Http404
        return Response(StaffMemberSerializer(staff_member).data)

    @transaction.atomic
    def patch(self, request: Request, staff_id: UUID) -> Response:
        staff_member = StaffMember.objects.select_for_update().filter(pk=staff_id).first()
        if staff_member is None:
            raise Http404

        before = {
            "full_name": staff_member.full_name,
            "position_code": staff_member.position_code,
            "status": staff_member.status,
            "start_date": staff_member.start_date,
            "end_date": staff_member.end_date,
        }
        serializer = StaffMemberSerializer(staff_member, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        _require_link_authority(request, serializer, staff_member)
        changed = sorted(serializer.validated_data)
        try:
            staff_member = serializer.save(updated_by=request.user)
        except IntegrityError as exc:
            raise Conflict("The linked user is already assigned to another staff profile.") from exc

        if changed:
            record_event(
                actor=request.user,
                action="workforce.staff.updated",
                module="workforce",
                object_type="staff_member",
                object_id=str(staff_member.pk),
                before_data=before,
                after_data={
                    "changed_fields": changed,
                    "full_name": staff_member.full_name,
                    "position_code": staff_member.position_code,
                    "status": staff_member.status,
                    "start_date": staff_member.start_date,
                    "end_date": staff_member.end_date,
                },
                request=request._request,
            )
        return Response(StaffMemberSerializer(staff_member).data)
