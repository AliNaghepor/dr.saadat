from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.organizations.api.serializers import OrganizationSerializer
from dr_saadat.apps.organizations.models import Organization

class HasOrganizationPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        code = "patients.read" if request.method in {"GET", "HEAD"} else "organizations.manage"
        return bool(request.user.has_perm(code))

class OrganizationListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasOrganizationPermission]
    serializer_class = OrganizationSerializer

    @extend_schema(operation_id="organizations_list", responses=OrganizationSerializer(many=True))
    def get(self, request: Request) -> Response:
        unknown = set(request.query_params) - {"q", "page", "page_size", "include_inactive"}
        if unknown:
            raise ValidationError({"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."})
        include_inactive = request.query_params.get("include_inactive", "false")
        if include_inactive not in {"true", "false"}:
            raise ValidationError({"include_inactive": "Use true or false."})
        qs = Organization.objects.annotate(patient_count=Count("patients"))
        if include_inactive != "true":
            qs = qs.filter(is_active=True)
        query = request.query_params.get("q", "").strip()
        if query:
            qs = qs.filter(Q(name__icontains=query) | Q(code__icontains=query))
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(qs.order_by("name", "pk"), request, view=self)
        return paginator.get_paginated_response(OrganizationSerializer(page, many=True).data)

    @extend_schema(operation_id="organizations_create", request=OrganizationSerializer, responses={201: OrganizationSerializer})
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = OrganizationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:\n            with transaction.atomic():\n                obj = serializer.save(created_by=request.user, updated_by=request.user)\n        except IntegrityError as exc:\n            raise Conflict("An organization with this name or code already exists.") from exc
        record_event(actor=request.user, action="organizations.organization.created", module="organizations", object_type="organization", object_id=str(obj.pk), after_data={"code": obj.code}, request=request._request)
        return Response(OrganizationSerializer(obj).data, status=status.HTTP_201_CREATED)

class OrganizationDetailView(APIView):
    permission_classes = [IsAuthenticated, HasOrganizationPermission]
    serializer_class = OrganizationSerializer

    @staticmethod
    def _get(pk: int) -> Organization:
        try:
            return Organization.objects.annotate(patient_count=Count("patients")).get(pk=pk)
        except Organization.DoesNotExist as exc:
            raise Http404 from exc

    @extend_schema(operation_id="organizations_retrieve", responses=OrganizationSerializer)
    def get(self, request: Request, organization_id: int) -> Response:
        return Response(OrganizationSerializer(self._get(organization_id)).data)

    @extend_schema(operation_id="organizations_update", request=OrganizationSerializer, responses=OrganizationSerializer)
    @transaction.atomic
    def patch(self, request: Request, organization_id: int) -> Response:
        obj = Organization.objects.select_for_update().filter(pk=organization_id).first()
        if obj is None:
            raise Http404
        before = {"name": obj.name, "code": obj.code, "is_active": obj.is_active}
        serializer = OrganizationSerializer(obj, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changed = sorted(serializer.validated_data)
        try:\n            with transaction.atomic():\n                obj = serializer.save(updated_by=request.user)\n        except Exception as exc:\n            if exc.__class__.__name__ != "IntegrityError":\n                raise\n            raise Conflict("An organization with this name or code already exists.") from exc
        if changed:
            record_event(actor=request.user, action="organizations.organization.updated", module="organizations", object_type="organization", object_id=str(obj.pk), before_data=before, after_data={"changed_fields": changed, "is_active": obj.is_active}, request=request._request)
        return Response(OrganizationSerializer(self._get(obj.pk)).data)
