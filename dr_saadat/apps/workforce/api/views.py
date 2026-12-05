from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.workforce.api.serializers import DoctorSerializer
from dr_saadat.apps.workforce.models import Doctor


class HasWorkforcePermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        if request.method in {"GET", "HEAD"}:
            if request.query_params.get("include_inactive") == "true":
                return bool(request.user.has_perm("workforce.manage"))
            return any(
                request.user.has_perm(code)
                for code in (
                    "doctors.read",
                    "workforce.manage",
                )
            )
        return bool(request.user.has_perm("workforce.manage"))


class DoctorListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    serializer_class = DoctorSerializer

    @extend_schema(operation_id="doctors_list")
    def get(self, request: Request) -> Response:
        unknown = set(request.query_params) - {"q", "page", "page_size", "include_inactive"}
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        include_inactive = request.query_params.get("include_inactive", "false")
        if include_inactive not in {"true", "false"}:
            raise ValidationError({"include_inactive": "Use true or false."})
        if include_inactive == "true" and not request.user.has_perm("workforce.manage"):
            raise PermissionDenied("Only workforce managers can view inactive doctors.")
        queryset = Doctor.objects.all()
        if include_inactive != "true":
            queryset = queryset.filter(is_active=True)
        query = request.query_params.get("q", "").strip()
        if query:
            queryset = queryset.filter(
                Q(first_name__icontains=query)
                | Q(last_name__icontains=query)
                | Q(license_number__icontains=query)
                | Q(specialty__icontains=query)
            )
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response(DoctorSerializer(page, many=True).data)

    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = DoctorSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            doctor = serializer.save(created_by=request.user, updated_by=request.user)
        except IntegrityError as exc:
            raise Conflict("This professional license number is already in use.") from exc
        record_event(
            actor=request.user,
            action="workforce.doctor.created",
            module="workforce",
            object_type="doctor",
            object_id=str(doctor.pk),
            after_data={
                "first_name": doctor.first_name,
                "last_name": doctor.last_name,
                "license_number": doctor.license_number,
            },
            request=request._request,
        )
        return Response(DoctorSerializer(doctor).data, status=status.HTTP_201_CREATED)


class DoctorDetailView(APIView):
    permission_classes = [IsAuthenticated, HasWorkforcePermission]
    serializer_class = DoctorSerializer

    @extend_schema(operation_id="doctors_retrieve")
    def get(self, request: Request, doctor_id: UUID) -> Response:
        doctor = Doctor.objects.filter(pk=doctor_id).first()
        if doctor is None or (
            not doctor.is_active and not request.user.has_perm("workforce.manage")
        ):
            raise Http404
        return Response(DoctorSerializer(doctor).data)

    @transaction.atomic
    def patch(self, request: Request, doctor_id: UUID) -> Response:
        doctor = Doctor.objects.select_for_update().filter(pk=doctor_id).first()
        if doctor is None:
            raise Http404
        before = {
            "is_active": doctor.is_active,
            "first_name": doctor.first_name,
            "last_name": doctor.last_name,
            "license_number": doctor.license_number,
        }
        serializer = DoctorSerializer(doctor, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changed = sorted(serializer.validated_data)
        try:
            doctor = serializer.save(updated_by=request.user)
        except IntegrityError as exc:
            raise Conflict("This professional license number is already in use.") from exc
        if changed:
            record_event(
                actor=request.user,
                action="workforce.doctor.updated",
                module="workforce",
                object_type="doctor",
                object_id=str(doctor.pk),
                before_data=before,
                after_data={
                    "changed_fields": changed,
                    "is_active": doctor.is_active,
                    "first_name": doctor.first_name,
                    "last_name": doctor.last_name,
                    "license_number": doctor.license_number,
                },
                request=request._request,
            )
        return Response(DoctorSerializer(doctor).data)
