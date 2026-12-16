"""Treatment, treatment history, and patient dental chart API views."""

from collections.abc import Sequence
from datetime import date
from typing import Any, cast
from uuid import UUID

from django.db import transaction
from django.db.models import Prefetch
from django.http import Http404
from django.utils import timezone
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
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.patients.application.references import is_visible_patient
from dr_saadat.apps.treatments.api.serializers import (
    DentalNotationPreferenceSerializer,
    PatientToothChartItemSerializer,
    PatientToothStatusHistorySerializer,
    PatientToothStatusReadSerializer,
    PatientToothStatusUpdateSerializer,
    PatientToothSurfaceStatusHistorySerializer,
    PatientToothSurfaceStatusReadSerializer,
    PatientToothSurfaceStatusUpdateSerializer,
    ToothReadSerializer,
    TreatmentItemCreateSerializer,
    TreatmentItemHistorySerializer,
    TreatmentItemReadSerializer,
    TreatmentItemUpdateSerializer,
    TreatmentSessionHistoryResponseSerializer,
    TreatmentSessionHistorySerializer,
    TreatmentSessionPageSerializer,
    TreatmentSessionReadSerializer,
    TreatmentSessionUpdateSerializer,
    TreatmentSessionWithInitialItemSerializer,
)
from dr_saadat.apps.treatments.application.commands import (
    TreatmentInputInvalid,
    TreatmentReferenceUnavailable,
    TreatmentStateConflict,
    create_treatment_item,
    create_treatment_session,
    reverse_completed_treatment,
    update_patient_tooth_status,
    update_patient_tooth_surface_status,
    update_treatment_item,
    update_treatment_session,
)
from dr_saadat.apps.treatments.models import (
    DentalNotationPreference,
    PatientToothStatus,
    PatientToothStatusHistory,
    PatientToothSurfaceStatus,
    PatientToothSurfaceStatusHistory,
    Tooth,
    TreatmentItem,
    TreatmentItemTooth,
    TreatmentSession,
)
from dr_saadat.apps.workdays.application.commands import assert_workday_open
from dr_saadat.apps.workforce.application.doctors import lock_active_doctor


class HasTreatmentPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        permission = getattr(view, "required_permission", "treatments.read")
        return bool(request.user and request.user.has_perm(permission))


def _require_patient_read(request: Request) -> None:
    if not request.user.has_perm("patients.read"):
        raise PermissionDenied("You do not have permission to read patient records.")


def _notation_for(user: Any) -> str:
    return (
        DentalNotationPreference.objects.filter(user=user)
        .values_list("notation", flat=True)
        .first()
        or DentalNotationPreference.Notation.FDI
    )


def _can_view_insurance_only(request: Request) -> bool:
    return request.user.has_perm("treatments.insurance_only.read")


def _create_initial_or_additional_item(
    request: Request,
    session_id: UUID,
    values: dict[str, Any],
    *,
    performed: bool = False,
) -> TreatmentItem:
    if values.get("insurance_only"):
        if not request.user.has_perm("treatments.insurance_only.create"):
            raise PermissionDenied(
                "You do not have permission to create insurance-only treatments."
            )
        if not _can_view_insurance_only(request):
            raise PermissionDenied("You also need permission to read insurance-only treatments.")
    try:
        item = create_treatment_item(
            session_id, values=dict(values), actor=request.user, performed=performed
        )
    except TreatmentReferenceUnavailable as exc:
        raise ValidationError(str(exc)) from exc
    except TreatmentInputInvalid as exc:
        raise ValidationError(str(exc)) from exc
    except TreatmentStateConflict as exc:
        raise Conflict(str(exc)) from exc
    if item is None:
        raise Http404
    record_event(
        actor=request.user,
        action="treatments.item.created",
        module="treatments",
        object_type="treatment_item",
        object_id=str(item.pk),
        before_data=None,
        after_data=_item_audit_data(item),
        request=request._request,
    )
    return item


def _visible_sessions(
    *,
    include_insurance_only: bool = True,
    include_item_history: bool = False,
    recent_item_ids: Any = None,
    include_hidden: bool = True,
) -> Any:
    """Return sessions with item prefetching scoped to the caller's data permissions."""
    from django.db.models import OuterRef, Subquery, Value
    from django.db.models.functions import Concat

    from dr_saadat.apps.workforce.models import Doctor

    doctors = Doctor.objects.filter(pk=OuterRef("doctor_id")).annotate(
        display=Concat("first_name", Value(" "), "last_name")
    )
    items = TreatmentItem.objects.annotate(
        doctor_name=Subquery(doctors.values("display")[:1])
    ).prefetch_related("tooth_links__tooth")
    if include_item_history:
        items = items.prefetch_related("history__changed_by")
    if not include_insurance_only:
        items = items.filter(insurance_only=False)
    if not include_hidden:
        items = items.filter(hidden_from_reception=False)
    sessions = TreatmentSession.objects.select_related("created_by", "updated_by")
    if not include_hidden:
        from django.db.models import Exists, Q

        all_items = TreatmentItem.objects.filter(session_id=OuterRef("pk"))
        visible_items = all_items.filter(hidden_from_reception=False, insurance_only=False)
        sessions = sessions.annotate(
            has_items=Exists(all_items),
            has_visible_items=Exists(visible_items),
        ).filter(Q(has_items=False) | Q(has_visible_items=True))
    if recent_item_ids is not None:
        items = items.filter(pk__in=recent_item_ids)
        sessions = sessions.filter(
            pk__in=TreatmentItem.objects.filter(pk__in=recent_item_ids).values("session_id")
        )
    return sessions.prefetch_related(Prefetch("items", queryset=items))


def _get_session(
    session_id: UUID,
    *,
    include_insurance_only: bool = True,
    include_item_history: bool = False,
    include_hidden: bool = True,
) -> TreatmentSession:
    session = (
        _visible_sessions(
            include_insurance_only=include_insurance_only,
            include_item_history=include_item_history,
            include_hidden=include_hidden,
        )
        .filter(pk=session_id)
        .first()
    )
    if session is None:
        raise Http404
    return session


def _session_audit_data(session: TreatmentSession) -> dict[str, Any]:
    return {
        "session_number": session.session_number,
        "patient_id": str(session.patient_id),
        "appointment_id": str(session.appointment_id) if session.appointment_id else None,
        "session_date": session.session_date.isoformat(),
        "status": session.status,
        "note": session.note,
    }


def _item_audit_data(item: TreatmentItem) -> dict[str, Any]:
    return dict(TreatmentItemReadSerializer(item).data)


class TreatmentSessionListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasTreatmentPermission)

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "treatments.read"
            if self.request.method in {"GET", "HEAD", "OPTIONS"}
            else "treatments.create"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="treatments_list_sessions",
        responses=TreatmentSessionPageSerializer,
    )
    def get(self, request: Request) -> Response:
        _require_patient_read(request)
        allowed = {"patient_id", "session_date", "status", "page", "page_size"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )

        patient_value = request.query_params.get("patient_id")
        recent_item_ids = None
        if is_reception(request.user) and not patient_value:
            recent_item_ids = (
                TreatmentItem.objects.filter(insurance_only=False, hidden_from_reception=False)
                .order_by("-created_at", "-pk")
                .values("pk")[:10]
            )
        sessions = _visible_sessions(
            include_insurance_only=_can_view_insurance_only(request),
            recent_item_ids=recent_item_ids,
            include_hidden=not is_reception(request.user),
        )
        if patient_value:
            try:
                patient_id = UUID(patient_value)
            except ValueError as exc:
                raise ValidationError({"patient_id": "A valid patient UUID is required."}) from exc
            if not is_visible_patient(patient_id):
                raise Http404
            sessions = sessions.filter(patient_id=patient_id)

        date_value = request.query_params.get("session_date")
        if date_value:
            try:
                session_date = date.fromisoformat(date_value)
            except ValueError as exc:
                raise ValidationError({"session_date": "Use YYYY-MM-DD."}) from exc
            sessions = sessions.filter(session_date=session_date)

        status_value = request.query_params.get("status")
        if status_value:
            valid_statuses = {value for value, _ in TreatmentSession.Status.choices}
            if status_value not in valid_statuses:
                raise ValidationError({"status": "Unsupported treatment session status."})
            sessions = sessions.filter(status=status_value)

        paginator = BoundedPageNumberPagination()
        page: list[TreatmentSession] | None = paginator.paginate_queryset(
            sessions, request, view=self
        )
        serializer = TreatmentSessionReadSerializer(
            page or [], many=True, context={"request": request}
        )
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(
        operation_id="treatments_create_session",
        request=TreatmentSessionWithInitialItemSerializer,
        responses={201: TreatmentSessionReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        _require_patient_read(request)
        serializer = TreatmentSessionWithInitialItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        item_values = values.get("initial_item")
        day = values.get("session_date", timezone.localdate())
        try:
            if item_values is not None:
                # Match item creation's lock order (workday, doctor, patient).
                assert_workday_open(day)
                if not lock_active_doctor(item_values["doctor_id"]):
                    raise TreatmentReferenceUnavailable("پزشک معالج پیدا نشد یا غیرفعال است.")
            session = create_treatment_session(
                patient_id=values["patient_id"],
                appointment_id=values.get("appointment_id"),
                session_date=day,
                note=values.get("note", ""),
                actor=request.user,
            )
        except TreatmentReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc

        after = _session_audit_data(session)
        event = record_event(
            actor=request.user,
            action="treatments.session.created",
            tracking_prefix="TRT",
            module="treatments",
            object_type="treatment_session",
            object_id=str(session.pk),
            before_data=None,
            after_data=after,
            request=request._request,
        )
        if item_values is not None:
            _create_initial_or_additional_item(request, session.pk, item_values, performed=True)
        data = TreatmentSessionReadSerializer(session, context={"request": request}).data
        data["tracking_code"] = event.tracking_code
        return Response(data, status=status.HTTP_201_CREATED)


class TreatmentSessionDetailView(APIView):
    permission_classes = (IsAuthenticated, HasTreatmentPermission)

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "treatments.read"
            if self.request.method in {"GET", "HEAD", "OPTIONS"}
            else "treatments.update"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="treatments_retrieve_session",
        responses=TreatmentSessionReadSerializer,
    )
    def get(self, request: Request, session_id: UUID) -> Response:
        _require_patient_read(request)
        session = _get_session(
            session_id,
            include_insurance_only=_can_view_insurance_only(request),
            include_hidden=not is_reception(request.user),
        )
        return Response(TreatmentSessionReadSerializer(session, context={"request": request}).data)

    @extend_schema(
        operation_id="treatments_update_session",
        request=TreatmentSessionUpdateSerializer,
        responses=TreatmentSessionReadSerializer,
    )
    @transaction.atomic
    def patch(self, request: Request, session_id: UUID) -> Response:
        _require_patient_read(request)
        session = _get_session(
            session_id,
            include_insurance_only=_can_view_insurance_only(request),
            include_hidden=not is_reception(request.user),
        )
        serializer = TreatmentSessionUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get(
            "status"
        ) == TreatmentSession.Status.COMPLETED and not request.user.has_perm("treatments.approve"):
            raise PermissionDenied("You do not have permission to approve treatment sessions.")
        before = _session_audit_data(session)
        try:
            updated = update_treatment_session(
                session_id, values=serializer.validated_data, actor=request.user
            )
        except TreatmentReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        except TreatmentStateConflict as exc:
            raise Conflict(str(exc)) from exc
        if updated is None:
            raise Http404
        record_event(
            actor=request.user,
            action="treatments.session.updated",
            module="treatments",
            object_type="treatment_session",
            object_id=str(updated.pk),
            before_data=before,
            after_data=_session_audit_data(updated),
            request=request._request,
        )
        updated_session = _get_session(
            updated.pk,
            include_insurance_only=_can_view_insurance_only(request),
            include_hidden=not is_reception(request.user),
        )
        return Response(
            TreatmentSessionReadSerializer(updated_session, context={"request": request}).data
        )


class TreatmentItemListCreateView(APIView):
    serializer_class = TreatmentItemReadSerializer
    permission_classes = (IsAuthenticated, HasTreatmentPermission)

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "treatments.read"
            if self.request.method in {"GET", "HEAD", "OPTIONS"}
            else "treatments.create"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="treatments_list_items", responses=TreatmentItemReadSerializer(many=True)
    )
    def get(self, request: Request, session_id: UUID) -> Response:
        _require_patient_read(request)
        session = _get_session(
            session_id,
            include_insurance_only=_can_view_insurance_only(request),
            include_hidden=not is_reception(request.user),
        )
        items = session.items.select_related("session").prefetch_related("tooth_links__tooth")
        if not _can_view_insurance_only(request):
            items = items.filter(insurance_only=False)
        if is_reception(request.user):
            items = items.filter(hidden_from_reception=False)
        return Response(
            TreatmentItemReadSerializer(items, many=True, context={"request": request}).data
        )

    @extend_schema(
        operation_id="treatments_create_item",
        request=TreatmentItemCreateSerializer,
        responses={201: TreatmentItemReadSerializer},
    )
    @transaction.atomic
    def post(self, request: Request, session_id: UUID) -> Response:
        _require_patient_read(request)
        _get_session(session_id)
        serializer = TreatmentItemCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = _create_initial_or_additional_item(request, session_id, serializer.validated_data)
        return Response(
            TreatmentItemReadSerializer(item, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class TreatmentItemDetailView(APIView):
    permission_classes = (IsAuthenticated, HasTreatmentPermission)
    required_permission = "treatments.update"

    def post(self, request: Request, item_id: UUID) -> Response:
        """Explicit manager-only reversal, separate from ordinary editing."""
        _require_patient_read(request)
        items = TreatmentItem.objects.select_related("session")
        if not _can_view_insurance_only(request):
            items = items.filter(insurance_only=False)
        if is_reception(request.user):
            items = items.filter(hidden_from_reception=False)
        item = items.filter(pk=item_id).first()
        if item is None:
            raise Http404
        _get_session(
            item.session_id,
            include_insurance_only=_can_view_insurance_only(request),
            include_hidden=not is_reception(request.user),
        )
        if not isinstance(request.data, dict) or set(request.data) != {"reason"}:
            raise ValidationError({"reason": "علت حذف درمان الزامی است."})
        reason = request.data["reason"]
        if not isinstance(reason, str):
            raise ValidationError({"reason": "علت حذف باید متن باشد."})
        before = _item_audit_data(item)
        try:
            with transaction.atomic():
                updated = reverse_completed_treatment(item_id, reason=reason, actor=request.user)
                if before["status"] != updated.status:
                    record_event(
                        actor=request.user,
                        action="treatments.item.reversed",
                        module="treatments",
                        object_type="treatment_item",
                        object_id=str(updated.pk),
                        before_data=before,
                        after_data={**_item_audit_data(updated), "reversal_reason": reason.strip()},
                        request=request._request,
                    )
        except (TreatmentReferenceUnavailable, TreatmentInputInvalid) as exc:
            raise ValidationError(str(exc)) from exc
        except TreatmentStateConflict as exc:
            raise Conflict(str(exc)) from exc
        return Response(TreatmentItemReadSerializer(updated, context={"request": request}).data)

    @extend_schema(
        operation_id="treatments_update_item",
        request=TreatmentItemUpdateSerializer,
        responses=TreatmentItemReadSerializer,
    )
    @transaction.atomic
    def patch(self, request: Request, item_id: UUID) -> Response:
        _require_patient_read(request)
        items = TreatmentItem.objects.select_related("session").prefetch_related(
            "tooth_links__tooth"
        )
        if not _can_view_insurance_only(request):
            items = items.filter(insurance_only=False)
        if is_reception(request.user):
            items = items.filter(hidden_from_reception=False)
        item = items.filter(pk=item_id).first()
        if item is None:
            raise Http404
        _get_session(
            item.session_id,
            include_insurance_only=_can_view_insurance_only(request),
            include_hidden=not is_reception(request.user),
        )
        serializer = TreatmentItemUpdateSerializer(instance=item, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        if serializer.validated_data.get("insurance_only") is True:
            if not request.user.has_perm("treatments.insurance_only.create"):
                raise PermissionDenied(
                    "You do not have permission to enable insurance-only treatment."
                )
            if not _can_view_insurance_only(request):
                raise PermissionDenied(
                    "You also need permission to read insurance-only treatments."
                )
        if serializer.validated_data.get(
            "status"
        ) == TreatmentItem.Status.COMPLETED and not request.user.has_perm("treatments.approve"):
            raise PermissionDenied("You do not have permission to approve treatment items.")
        before = _item_audit_data(item)
        try:
            updated = update_treatment_item(
                item_id, values=serializer.validated_data, actor=request.user
            )
        except TreatmentReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        except TreatmentStateConflict as exc:
            raise Conflict(str(exc)) from exc
        if updated is None:
            raise Http404
        record_event(
            actor=request.user,
            action="treatments.item.updated",
            module="treatments",
            object_type="treatment_item",
            object_id=str(updated.pk),
            before_data=before,
            after_data=_item_audit_data(updated),
            request=request._request,
        )
        return Response(TreatmentItemReadSerializer(updated, context={"request": request}).data)


class TreatmentSessionHistoryView(APIView):
    serializer_class = TreatmentSessionHistoryResponseSerializer
    permission_classes = (IsAuthenticated, HasTreatmentPermission)
    required_permission = "treatments.history.read"

    @extend_schema(
        operation_id="treatments_session_history",
        responses=TreatmentSessionHistoryResponseSerializer,
    )
    def get(self, request: Request, session_id: UUID) -> Response:
        _require_patient_read(request)
        can_view_insurance_only = _can_view_insurance_only(request)
        session = _get_session(
            session_id,
            include_insurance_only=can_view_insurance_only,
            include_item_history=True,
            include_hidden=not is_reception(request.user),
        )
        session_history = TreatmentSessionHistorySerializer(
            session.history.select_related("changed_by"), many=True
        ).data
        item_history = []
        items = sorted(session.items.all(), key=lambda item: (item.created_at, str(item.pk)))
        for item in items:
            history_records = list(item.history.all())
            if not can_view_insurance_only and any(
                (record.before_data or {}).get("insurance_only") is True
                or (record.after_data or {}).get("insurance_only") is True
                for record in history_records
            ):
                continue
            history = TreatmentItemHistorySerializer(history_records, many=True).data
            item_history.append({"treatment_item_id": str(item.pk), "history": history})
        return Response({"session_history": session_history, "item_history": item_history})


class ToothCatalogView(APIView):
    serializer_class = ToothReadSerializer
    permission_classes = (IsAuthenticated, HasTreatmentPermission)
    required_permission = "treatments.read"

    @extend_schema(operation_id="treatments_list_teeth", responses=ToothReadSerializer(many=True))
    def get(self, request: Request) -> Response:
        notation = _notation_for(request.user)
        serializer = ToothReadSerializer(
            Tooth.objects.all(), many=True, context={"notation": notation}
        )
        return Response(serializer.data)


class DentalNotationPreferenceView(APIView):
    serializer_class = DentalNotationPreferenceSerializer
    permission_classes = (IsAuthenticated,)

    def get(self, request: Request) -> Response:
        return Response({"notation": _notation_for(request.user)})

    @transaction.atomic
    def put(self, request: Request) -> Response:
        serializer = DentalNotationPreferenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preference, _ = DentalNotationPreference.objects.update_or_create(
            user=cast(Any, request.user),
            defaults={"notation": serializer.validated_data["notation"]},
        )
        record_event(
            actor=request.user,
            action="identity.dental_notation.updated",
            module="identity",
            object_type="user",
            object_id=str(request.user.pk),
            after_data={"notation": preference.notation},
            request=request._request,
        )
        return Response({"notation": preference.notation})


class PatientToothChartView(APIView):
    serializer_class = PatientToothChartItemSerializer
    permission_classes = (IsAuthenticated, HasTreatmentPermission)
    required_permission = "treatments.tooth_chart.read"

    @extend_schema(
        operation_id="treatments_patient_tooth_chart",
        responses=PatientToothChartItemSerializer(many=True),
    )
    def get(self, request: Request, patient_id: UUID) -> Response:
        _require_patient_read(request)
        if not is_visible_patient(patient_id):
            raise Http404
        notation = _notation_for(request.user)
        statuses = {
            record.tooth_id: record
            for record in PatientToothStatus.objects.filter(patient_id=patient_id).select_related(
                "tooth"
            )
        }
        surface_statuses: dict[Any, list[dict[str, Any]]] = {}
        for surface_record in (
            PatientToothSurfaceStatus.objects.filter(patient_id=patient_id)
            .select_related("tooth")
            .order_by("tooth__fdi_code", "surface_code")
        ):
            surface_statuses.setdefault(surface_record.tooth_id, []).append(
                {
                    "surface_code": surface_record.surface_code,
                    "status": surface_record.status,
                    "recorded_on": surface_record.recorded_on,
                    "note": surface_record.note,
                }
            )
        chart = []
        for tooth in Tooth.objects.all():
            record = statuses.get(tooth.pk)
            chart.append(
                {
                    "fdi_code": tooth.fdi_code,
                    "palmer_code": tooth.palmer_code,
                    "display_code": (
                        tooth.palmer_code
                        if notation == DentalNotationPreference.Notation.PALMER
                        else tooth.fdi_code
                    ),
                    "display_notation": notation,
                    "tooth_name": tooth.tooth_name,
                    "dentition": tooth.dentition,
                    "quadrant": tooth.quadrant,
                    "position": tooth.position,
                    "status": record.status if record else "unrecorded",
                    "recorded_on": record.recorded_on if record else None,
                    "note": record.note if record else "",
                    "surfaces": surface_statuses.get(tooth.pk, []),
                }
            )
        return Response(PatientToothChartItemSerializer(chart, many=True).data)


class PatientToothStatusView(APIView):
    permission_classes = (IsAuthenticated, HasTreatmentPermission)
    required_permission = "treatments.tooth_chart.manage"

    @extend_schema(
        operation_id="treatments_update_patient_tooth_status",
        request=PatientToothStatusUpdateSerializer,
        responses=PatientToothStatusReadSerializer,
    )
    @transaction.atomic
    def patch(self, request: Request, patient_id: UUID, fdi_code: str) -> Response:
        _require_patient_read(request)
        if not is_visible_patient(patient_id):
            raise Http404
        if not Tooth.objects.filter(fdi_code=fdi_code).exists():
            raise Http404
        serializer = PatientToothStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            record = update_patient_tooth_status(
                patient_id=patient_id,
                fdi_code=fdi_code,
                status=values["status"],
                recorded_on=values.get("recorded_on", timezone.localdate()),
                note=values.get("note", ""),
                actor=request.user,
            )
        except TreatmentReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        history_entry = (
            PatientToothStatusHistory.objects.filter(patient_id=patient_id, tooth=record.tooth)
            .order_by("-changed_at", "-id")
            .first()
        )
        if history_entry is None:
            raise RuntimeError("Patient tooth status history was not recorded.")
        record_event(
            actor=request.user,
            action="treatments.patient_tooth_status.updated",
            module="treatments",
            object_type="patient_tooth_status",
            object_id=str(record.pk),
            before_data=history_entry.before_data,
            after_data=history_entry.after_data,
            request=request._request,
        )
        return Response(PatientToothStatusReadSerializer(record).data)


class PatientToothSurfaceStatusView(APIView):
    permission_classes = (IsAuthenticated, HasTreatmentPermission)
    required_permission = "treatments.tooth_chart.manage"

    @extend_schema(
        operation_id="treatments_update_patient_tooth_surface_status",
        request=PatientToothSurfaceStatusUpdateSerializer,
        responses=PatientToothSurfaceStatusReadSerializer,
    )
    @transaction.atomic
    def patch(
        self, request: Request, patient_id: UUID, fdi_code: str, surface_code: str
    ) -> Response:
        _require_patient_read(request)
        if not is_visible_patient(patient_id):
            raise Http404
        if not Tooth.objects.filter(fdi_code=fdi_code).exists():
            raise Http404
        if surface_code not in TreatmentItemTooth.Surface.values:
            raise Http404
        serializer = PatientToothSurfaceStatusUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            record = update_patient_tooth_surface_status(
                patient_id=patient_id,
                fdi_code=fdi_code,
                surface_code=surface_code,
                status=values["status"],
                recorded_on=values.get("recorded_on", timezone.localdate()),
                note=values.get("note", ""),
                actor=request.user,
            )
        except TreatmentReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        except TreatmentInputInvalid as exc:
            raise ValidationError(str(exc)) from exc
        history_entry = (
            PatientToothSurfaceStatusHistory.objects.filter(
                patient_id=patient_id, tooth=record.tooth, surface_code=surface_code
            )
            .order_by("-changed_at", "-id")
            .first()
        )
        if history_entry is None:
            raise RuntimeError("Patient tooth surface status history was not recorded.")
        record_event(
            actor=request.user,
            action="treatments.patient_tooth_surface_status.updated",
            module="treatments",
            object_type="patient_tooth_surface_status",
            object_id=str(record.pk),
            before_data=history_entry.before_data,
            after_data={
                **history_entry.after_data,
                "fdi_code": fdi_code,
                "surface_code": surface_code,
            },
            request=request._request,
        )
        return Response(PatientToothSurfaceStatusReadSerializer(record).data)


class PatientToothSurfaceStatusHistoryView(APIView):
    serializer_class = PatientToothSurfaceStatusHistorySerializer
    permission_classes = (IsAuthenticated, HasTreatmentPermission)
    required_permission = "treatments.history.read"

    @extend_schema(
        operation_id="treatments_patient_tooth_surface_status_history",
        responses=PatientToothSurfaceStatusHistorySerializer(many=True),
    )
    def get(self, request: Request, patient_id: UUID, fdi_code: str, surface_code: str) -> Response:
        _require_patient_read(request)
        if not is_visible_patient(patient_id):
            raise Http404
        tooth = Tooth.objects.filter(fdi_code=fdi_code).first()
        if tooth is None or surface_code not in TreatmentItemTooth.Surface.values:
            raise Http404
        history = PatientToothSurfaceStatusHistory.objects.filter(
            patient_id=patient_id, tooth=tooth, surface_code=surface_code
        ).select_related("tooth", "changed_by")
        return Response(PatientToothSurfaceStatusHistorySerializer(history, many=True).data)


class PatientToothStatusHistoryView(APIView):
    serializer_class = PatientToothStatusHistorySerializer
    permission_classes = (IsAuthenticated, HasTreatmentPermission)
    required_permission = "treatments.history.read"

    @extend_schema(
        operation_id="treatments_patient_tooth_status_history",
        responses=PatientToothStatusHistorySerializer(many=True),
    )
    def get(self, request: Request, patient_id: UUID, fdi_code: str) -> Response:
        _require_patient_read(request)
        if not is_visible_patient(patient_id):
            raise Http404
        tooth = Tooth.objects.filter(fdi_code=fdi_code).first()
        if tooth is None:
            raise Http404
        history = PatientToothStatusHistory.objects.filter(
            patient_id=patient_id, tooth=tooth
        ).select_related("tooth", "changed_by")
        return Response(PatientToothStatusHistorySerializer(history, many=True).data)
