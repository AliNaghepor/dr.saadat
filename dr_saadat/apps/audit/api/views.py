from datetime import datetime

from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.api.serializers import AuditEventPageSerializer, AuditEventSerializer
from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.clinic.application.timezone import clinic_make_aware
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.identity.application_reception import is_reception


class HasAuditReadPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        return bool(request.user.has_perm("audit.read"))


def _parse_bound(value: str, *, parameter: str) -> datetime:
    parsed = parse_datetime(value)
    if parsed is None:
        raise ValidationError({parameter: "Use an ISO-8601 datetime."})
    try:
        parsed = clinic_make_aware(parsed) if parsed.tzinfo is None else parsed
    except ValueError as exc:
        raise ValidationError({parameter: str(exc)}) from exc
    return parsed


class AuditEventListView(APIView):
    permission_classes = [IsAuthenticated, HasAuditReadPermission]

    @extend_schema(
        operation_id="audit_events_list",
        tags=["Audit"],
        responses=AuditEventPageSerializer,
    )
    def get(self, request: Request) -> Response:
        allowed = {
            "page",
            "page_size",
            "user_id",
            "action",
            "module",
            "record_type",
            "record_id",
            "tracking_code",
            "from",
            "to",
        }
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})

        queryset = AuditEvent.objects.select_related("actor").all()
        if is_reception(request.user):
            # Bound the visible universe before applying any filters or pagination.
            recent = AuditEvent.objects.filter(actor_id=request.user.pk).order_by(
                "-occurred_at", "-pk"
            )
            queryset = queryset.filter(pk__in=recent.values("pk")[:10])
        user_id = request.query_params.get("user_id")
        if user_id:
            try:
                parsed_user_id = int(user_id)
            except ValueError as exc:
                raise ValidationError({"user_id": "Must be an integer."}) from exc
            if parsed_user_id < 1:
                raise ValidationError({"user_id": "Must be a positive integer."})
            queryset = queryset.filter(actor_id=parsed_user_id)

        for parameter, field in (
            ("action", "action"),
            ("module", "module"),
            ("record_type", "object_type"),
            ("record_id", "object_id"),
            ("tracking_code", "tracking_code"),
        ):
            value = request.query_params.get(parameter)
            if value:
                queryset = queryset.filter(**{field: value})

        start_value = request.query_params.get("from")
        end_value = request.query_params.get("to")
        if start_value:
            queryset = queryset.filter(occurred_at__gte=_parse_bound(start_value, parameter="from"))
        if end_value:
            queryset = queryset.filter(occurred_at__lte=_parse_bound(end_value, parameter="to"))
        if start_value and end_value:
            if _parse_bound(start_value, parameter="from") > _parse_bound(
                end_value, parameter="to"
            ):
                raise ValidationError({"to": "Must be greater than or equal to from."})

        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        data = AuditEventSerializer(page, many=True).data
        if is_reception(request.user):
            # A personal activity log must not disclose internal snapshots.
            for row in data:
                row["before_data"] = None
                row["after_data"] = None
                row["description"] = ""
        return paginator.get_paginated_response(data)
