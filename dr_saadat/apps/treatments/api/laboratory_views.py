"""Laboratory order workflow with explicit operation permissions."""

from typing import Any
from uuid import UUID

from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import CharField, Count, Q
from django.db.models.functions import Cast
from django.http import Http404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from persiantools.jdatetime import JalaliDate
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.patients.api.permissions import HasPatientPermissions
from dr_saadat.apps.patients.application.references import lock_patient
from dr_saadat.apps.patients.domain.normalization import normalize_text
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import LaboratoryOrder
from dr_saadat.apps.workforce.models import Doctor

FDI = tuple(
    quadrant * 10 + number
    for quadrant in range(1, 9)
    for number in range(1, 9 if quadrant <= 4 else 6)
)


class LaboratoryFieldsSerializer(StrictSerializer):
    work_types = serializers.ListField(
        child=serializers.CharField(max_length=250),
        required=False,
        allow_empty=False,
        max_length=20,
    )
    tooth_numbers = serializers.ListField(
        child=serializers.ChoiceField(choices=FDI), required=False, max_length=52
    )
    shade = serializers.CharField(required=False, allow_blank=True, max_length=30)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        for field in ("work_types", "tooth_numbers"):
            if field in attrs:
                values = [normalize_text(str(value)) for value in attrs[field]]
                if len(values) != len(set(values)) or not all(values):
                    errors: dict[str, str] = {field: "Duplicate or empty selections."}
                    raise serializers.ValidationError(errors)
        if "work_types" in attrs:
            attrs["work_description"] = "، ".join(attrs["work_types"])[:250]
        return attrs


class LaboratoryOrderCreateSerializer(LaboratoryFieldsSerializer):
    patient_id = serializers.UUIDField()
    laboratory_name = serializers.CharField(max_length=200)
    work_description = serializers.CharField(max_length=250, required=False)
    sent_on = serializers.DateField()
    expected_on = serializers.DateField()
    note = serializers.CharField(max_length=2000, required=False, allow_blank=True)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        if "work_description" not in attrs:
            raise serializers.ValidationError({"work_types": "At least one work type is required."})
        if attrs["sent_on"] > timezone.localdate():
            raise serializers.ValidationError({"sent_on": "Dispatch cannot be in the future."})
        if attrs["expected_on"] < attrs["sent_on"]:
            raise serializers.ValidationError({"expected_on": "Expected date precedes dispatch."})
        return attrs


class LaboratoryOrderUpdateSerializer(LaboratoryFieldsSerializer):
    laboratory_name = serializers.CharField(max_length=200, required=False)
    sent_on = serializers.DateField(required=False)
    updated_at = serializers.DateTimeField()
    expected_on = serializers.DateField(required=False)
    note = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    status = serializers.ChoiceField(choices=("received", "cancelled"), required=False)
    received_on = serializers.DateField(required=False)
    reason = serializers.CharField(max_length=500, required=False)

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        attrs = super().validate(attrs)
        if not (set(attrs) - {"updated_at", "reason"}):
            raise serializers.ValidationError("At least one change is required.")
        if (attrs.get("status") == "received") != ("received_on" in attrs):
            raise serializers.ValidationError("Receiving requires a receipt date.")
        if "status" in attrs and set(attrs) - {"updated_at", "status", "reason", "received_on"}:
            raise serializers.ValidationError("A status change cannot also edit order details.")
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
            "work_types",
            "tooth_numbers",
            "shade",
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


def _board_rows(rows: list[LaboratoryOrder]) -> list[dict[str, Any]]:
    patients = Patient.objects.in_bulk({row.patient_id for row in rows})
    doctors = Doctor.objects.in_bulk(
        {patient.primary_doctor_id for patient in patients.values() if patient.primary_doctor_id}
    )
    ids = [str(row.pk) for row in rows]
    history: dict[str, list[dict[str, Any]]] = {}
    for event in (
        AuditEvent.objects.filter(object_type="laboratory_order", object_id__in=ids)
        .only("object_id", "action", "tracking_code", "occurred_at", "after_data", "description")
        .order_by("occurred_at", "pk")
    ):
        result = event.after_data or {}
        kind = (
            "created"
            if event.action.endswith(".created")
            else result.get("status")
            if result.get("status") in {"received", "cancelled"}
            else "edited"
        )
        history.setdefault(event.object_id, []).append(
            {
                "kind": kind,
                "occurred_at": event.occurred_at.isoformat(),
                "tracking_code": event.tracking_code,
                "reason": event.description if kind == "cancelled" else "",
            }
        )
    output = []
    data = LaboratoryOrderReadSerializer(rows, many=True).data
    for row, item in zip(rows, data, strict=True):
        patient = patients.get(row.patient_id)
        doctor = (
            doctors.get(patient.primary_doctor_id)
            if patient and patient.primary_doctor_id
            else None
        )
        events = history.get(str(row.pk), [])
        first = next(
            (event["tracking_code"] for event in events if event["kind"] == "created"), None
        )
        output.append(
            {
                **item,
                "order_reference": first,
                "history": events,
                "patient": {
                    "id": str(patient.pk),
                    "name": f"{patient.first_name} {patient.last_name}",
                    "file_number": patient.file_number,
                    "national_id": patient.national_id,
                    "alternate_identifier": patient.alternate_identifier,
                    "mobile": patient.mobile,
                    "landline": patient.landline,
                    "birth_date": patient.birth_date.isoformat() if patient.birth_date else None,
                    "doctor": f"{doctor.first_name} {doctor.last_name}" if doctor else "",
                }
                if patient
                else None,
            }
        )
    return output


def _laboratory_board(request: Request) -> Response:
    today = timezone.localdate()
    jalali_today = JalaliDate(today)
    month_start = JalaliDate(jalali_today.year, jalali_today.month, 1).to_gregorian()
    q = normalize_text(request.query_params.get("q", "")[:250])
    rows = LaboratoryOrder.objects.all()
    if q:
        patient_filter = Patient.objects.all()
        for term in q.split():
            patient_filter = patient_filter.filter(
                Q(search_document__icontains=term) | Q(landline__icontains=term)
            )
        same_reference = AuditEvent.objects.filter(
            object_type="laboratory_order",
            action="laboratory.order.created",
            tracking_code__iexact=q,
        ).values("object_id")
        rows = rows.annotate(string_id=Cast("pk", CharField())).filter(
            Q(patient_id__in=patient_filter.values("pk"))
            | Q(work_description__icontains=q)
            | Q(string_id__in=same_reference)
            | Q(string_id__istartswith=q.removeprefix("lab-"))
        )
    if lab := request.query_params.get("laboratory"):
        rows = rows.filter(laboratory_name=lab)
    if work := request.query_params.get("work"):
        rows = rows.filter(Q(work_types__contains=[work]) | Q(work_types=[], work_description=work))
    for key, lookup in (("from", "sent_on__gte"), ("to", "sent_on__lte")):
        if value := request.query_params.get(key):
            rows = rows.filter(**{lookup: serializers.DateField().run_validation(value)})
    sent = Q(status="sent")
    facets = {
        "waiting": sent & Q(expected_on__gte=today),
        "today": sent & Q(expected_on=today),
        "overdue": sent & Q(expected_on__lt=today),
        "received": Q(status="received", received_on__gte=month_start, received_on__lte=today),
        "sent": sent,
        "cancelled": Q(status="cancelled"),
    }
    counts = rows.aggregate(
        total=Count("pk"),
        **{key: Count("pk", filter=facets[key]) for key in ("waiting", "today", "overdue")},
    )
    if view := request.query_params.get("view"):
        if view not in facets:
            raise ValidationError({"view": "Invalid order filter."})
        rows = rows.filter(facets[view])
    paginator = BoundedPageNumberPagination()
    page = paginator.paginate_queryset(rows.order_by("-sent_on", "-created_at", "pk"), request)
    result = paginator.get_paginated_response(_board_rows(list(page or [])))
    all_rows = LaboratoryOrder.objects.order_by()
    result.data.update(
        {
            "counts": counts,
            "clinic_today": today.isoformat(),
            "laboratories": list(
                all_rows.values_list("laboratory_name", flat=True)
                .distinct()
                .order_by("laboratory_name")[:200]
            ),
            "work_types": sorted(
                {
                    work
                    for types, description in all_rows.values_list(
                        "work_types", "work_description"
                    ).distinct()[:1000]
                    for work in (types or [description])
                }
            ),
        }
    )
    return result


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
            "board",
            "q",
            "laboratory",
            "work",
            "from",
            "to",
            "view",
        }
        if unknown:
            raise ValidationError({"query": "Unsupported filters."})
        if request.query_params.get("board") == "true":
            return _laboratory_board(request)
        if set(request.query_params) & {
            "board",
            "q",
            "laboratory",
            "work",
            "from",
            "to",
            "view",
        }:
            raise ValidationError({"query": "Board filters require board=true."})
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
        event = record_event(
            tracking_prefix="LAB",
            action="laboratory.order.created",
            module="treatments",
            actor=request.user,
            object_type="laboratory_order",
            object_id=str(order.pk),
            request=request._request,
            after_data=dict(data),
        )
        data["tracking_code"] = event.tracking_code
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
        sent_on = values.get("sent_on", order.sent_on)
        if sent_on > timezone.localdate():
            raise ValidationError({"sent_on": "Dispatch cannot be in the future."})
        if values.get("expected_on", order.expected_on) < sent_on:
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
        event = record_event(
            tracking_prefix="LAB",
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
        data["tracking_code"] = event.tracking_code
        return Response(data)
