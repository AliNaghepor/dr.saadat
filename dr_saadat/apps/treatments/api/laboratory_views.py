"""Laboratory order workflow with explicit operation permissions."""

from typing import Any
from uuid import UUID

from django.contrib.auth.models import User
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.patients.api.permissions import HasPatientPermissions
from dr_saadat.apps.patients.application.references import lock_patient
from dr_saadat.apps.treatments.models import LaboratoryOrder


class LaboratoryOrderCreateSerializer(StrictSerializer):
    patient_id = serializers.UUIDField()
    laboratory_name = serializers.CharField(max_length=200)
    work_description = serializers.CharField(max_length=250)
    sent_on = serializers.DateField()
    expected_on = serializers.DateField()
    note = serializers.CharField(max_length=2000, required=False, allow_blank=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if attrs["sent_on"] > timezone.localdate():
            raise serializers.ValidationError({"sent_on": "Dispatch cannot be in the future."})
        if attrs["expected_on"] < attrs["sent_on"]:
            raise serializers.ValidationError({"expected_on": "Expected date precedes dispatch."})
        return attrs


class LaboratoryOrderUpdateSerializer(StrictSerializer):
    updated_at = serializers.DateTimeField()
    expected_on = serializers.DateField(required=False)
    note = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=("received", "cancelled"), required=False)
    received_on = serializers.DateField(required=False)
    reason = serializers.CharField(max_length=500, required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        if not (set(attrs) - {"updated_at", "reason"}):
            raise serializers.ValidationError("At least one change is required.")
        if (attrs.get("status") == "received") != ("received_on" in attrs):
            raise serializers.ValidationError("Receiving requires a receipt date.")
        if attrs.get("status") == "cancelled" and not attrs.get("reason"):
            raise serializers.ValidationError({"reason": "Cancellation requires a reason."})
        if "reason" in attrs and attrs.get("status") != "cancelled":
            raise serializers.ValidationError({"reason": "Reason is only used for cancellation."})
        return attrs


class LaboratoryOrderReadSerializer(serializers.ModelSerializer):
    is_overdue = serializers.SerializerMethodField()
    overdue_days = serializers.SerializerMethodField()

    class Meta:
        model = LaboratoryOrder
        fields = (
            "id",
            "patient_id",
            "laboratory_name",
            "work_description",
            "sent_on",
            "expected_on",
            "received_on",
            "status",
            "note",
            "created_at",
            "updated_at",
            "is_overdue",
            "overdue_days",
        )

    def get_is_overdue(self, obj: LaboratoryOrder) -> bool:
        return obj.status == LaboratoryOrder.Status.SENT and obj.expected_on < timezone.localdate()

    def get_overdue_days(self, obj: LaboratoryOrder) -> int:
        return (timezone.localdate() - obj.expected_on).days if self.get_is_overdue(obj) else 0


class LaboratoryOrderPageSerializer(serializers.Serializer):
    count = serializers.IntegerField()
    next = serializers.CharField(allow_null=True)
    previous = serializers.CharField(allow_null=True)
    results = LaboratoryOrderReadSerializer(many=True)


class LaboratoryOrderListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]

    def get_permissions(self) -> list[Any]:
        self.required_permissions = (
            "patients.read",
            "treatments.lab.create" if self.request.method == "POST" else "treatments.lab.read",
        )
        return list(super().get_permissions())

    @extend_schema(operation_id="laboratory_orders_list", responses=LaboratoryOrderPageSerializer)
    def get(self, request: Request) -> Response:
        unknown = set(request.query_params) - {
            "patient_id",
            "status",
            "overdue",
            "page",
            "page_size",
        }
        if unknown:
            raise ValidationError({"query": "Unsupported filters."})
        rows = LaboratoryOrder.objects.all()
        if value := request.query_params.get("patient_id"):
            try:
                rows = rows.filter(patient_id=UUID(value))
            except ValueError as exc:
                raise ValidationError({"patient_id": "Invalid patient UUID."}) from exc
        if value := request.query_params.get("status"):
            if value not in LaboratoryOrder.Status.values:
                raise ValidationError({"status": "Invalid order status."})
            rows = rows.filter(status=value)
        overdue = request.query_params.get("overdue")
        if overdue is not None:
            if overdue not in {"true", "false"}:
                raise ValidationError({"overdue": "Expected true or false."})
            filters = {
                "status": LaboratoryOrder.Status.SENT,
                "expected_on__lt": timezone.localdate(),
            }
            rows = rows.filter(**filters) if overdue == "true" else rows.exclude(**filters)
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(rows, request, view=self)
        return paginator.get_paginated_response(LaboratoryOrderReadSerializer(page, many=True).data)

    @extend_schema(
        operation_id="laboratory_orders_create",
        request=LaboratoryOrderCreateSerializer,
        responses={201: LaboratoryOrderReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        form = LaboratoryOrderCreateSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        if not lock_patient(form.validated_data["patient_id"]):
            raise Http404
        if not isinstance(request.user, User):
            raise PermissionDenied()
        order = LaboratoryOrder.objects.create(
            **form.validated_data,
            created_by=request.user,
            updated_by=request.user,
        )
        data = LaboratoryOrderReadSerializer(order).data
        record_event(
            action="laboratory.order.created",
            module="treatments",
            actor=request.user,
            object_type="laboratory_order",
            object_id=str(order.pk),
            request=request._request,
            after_data=dict(data),
        )
        return Response(data, status=status.HTTP_201_CREATED)


class LaboratoryOrderDetailView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]

    def get_permissions(self) -> list[Any]:
        self.required_permissions = ("patients.read", "treatments.lab.read")
        return list(super().get_permissions())

    @extend_schema(operation_id="laboratory_orders_detail", responses=LaboratoryOrderReadSerializer)
    def get(self, request: Request, order_id: UUID) -> Response:
        order = LaboratoryOrder.objects.filter(pk=order_id).first()
        if order is None:
            raise Http404
        return Response(LaboratoryOrderReadSerializer(order).data)

    @extend_schema(
        operation_id="laboratory_orders_update",
        request=LaboratoryOrderUpdateSerializer,
        responses=LaboratoryOrderReadSerializer,
    )
    @transaction.atomic
    def patch(self, request: Request, order_id: UUID) -> Response:
        form = LaboratoryOrderUpdateSerializer(data=request.data)
        form.is_valid(raise_exception=True)
        values = dict(form.validated_data)
        requested_status = values.get("status")
        permission = (
            "treatments.lab.cancel" if requested_status == "cancelled" else "treatments.lab.update"
        )
        if not request.user.has_perm(permission):
            raise PermissionDenied()
        if requested_status == "cancelled" and set(values) - {"updated_at", "status", "reason"}:
            raise ValidationError("Cancellation cannot change other order details.")
        order = LaboratoryOrder.objects.select_for_update().filter(pk=order_id).first()
        if order is None:
            raise Http404
        if order.updated_at != values.pop("updated_at"):
            raise Conflict("The order has changed. Reload and retry.")
        if order.status != LaboratoryOrder.Status.SENT:
            raise Conflict("A received or cancelled order cannot be modified.")
        if values.get("expected_on", order.expected_on) < order.sent_on:
            raise ValidationError({"expected_on": "Expected date precedes dispatch."})
        if (
            "received_on" in values
            and not order.sent_on <= values["received_on"] <= timezone.localdate()
        ):
            raise ValidationError({"received_on": "Invalid receipt date."})
        before = dict(LaboratoryOrderReadSerializer(order).data)
        reason = values.pop("reason", "")
        for field, value in values.items():
            setattr(order, field, value)
        if not isinstance(request.user, User):
            raise PermissionDenied()
        order.updated_by = request.user
        order.save(update_fields=(*values.keys(), "updated_by", "updated_at"))
        data = LaboratoryOrderReadSerializer(order).data
        record_event(
            action="laboratory.order.updated",
            module="treatments",
            actor=request.user,
            object_type="laboratory_order",
            object_id=str(order.pk),
            request=request._request,
            before_data=before,
            after_data=dict(data),
            description=reason,
        )
        return Response(data)
