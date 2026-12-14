"""Permission-checked patient and medical-history endpoints."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, cast
from uuid import UUID

from django.db import IntegrityError, connection, transaction
from django.db.models import Case, IntegerField, Q, QuerySet, Value, When
from django.db.models.functions import Concat, Length
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema, inline_serializer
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
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.organizations.application.assign_patient_organization import (
    get_patient_organization_history,
    synchronize_patient_organization,
)
from dr_saadat.apps.patients.api.permissions import HasPatientPermissions
from dr_saadat.apps.patients.api.serializers import (
    PatientAllergyReadSerializer,
    PatientAssignmentDoctorSerializer,
    PatientConditionReadSerializer,
    PatientCreateSerializer,
    PatientMedicalUpdateSerializer,
    PatientMedicationReadSerializer,
    PatientOptionSerializer,
    PatientReadSerializer,
    PatientUpdateSerializer,
)
from dr_saadat.apps.patients.application.patient_numbers import create_patient
from dr_saadat.apps.patients.application.primary_doctor import (
    PrimaryDoctorUnavailable,
    get_primary_doctor_history,
    synchronize_primary_doctor,
)
from dr_saadat.apps.patients.domain.normalization import normalize_phone, normalize_text
from dr_saadat.apps.patients.models import (
    Patient,
    PatientAllergy,
    PatientCondition,
    PatientMedication,
    PatientOption,
)
from dr_saadat.apps.workforce.application.doctors import (
    active_doctors_for_patient_assignment,
    get_doctor_summaries,
)


def _patient_queryset() -> QuerySet[Patient]:
    """Return all patient records; patient archiving is not a product capability."""
    return Patient.objects.all()


def _get_patient(patient_id: UUID) -> Patient:
    return get_object_or_404(
        Patient.objects.select_related("organization"),
        pk=patient_id,
    )


class PatientAssignmentDoctorListView(APIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PatientAssignmentDoctorSerializer

    @extend_schema(operation_id="patients_assignment_doctors")
    def get(self, request: Request) -> Response:
        actor = request.user
        can_reassign = not is_reception(actor) and actor.has_perms(
            ["patients.read", "patients.update", "patients.assign_primary_doctor"]
        )
        if not (actor.has_perm("patients.create") or can_reassign):
            raise PermissionDenied("You do not have permission to choose a primary doctor.")
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(
            active_doctors_for_patient_assignment(), request, view=self
        )
        return paginator.get_paginated_response(
            PatientAssignmentDoctorSerializer(page, many=True).data
        )


class PatientListCreateView(APIView):
    serializer_class = PatientReadSerializer
    permission_classes = [IsAuthenticated, HasPatientPermissions]

    def get_permissions(self) -> Any:
        self.required_permissions: tuple[str, ...] = (
            ("patients.read",) if self.request.method in {"GET", "HEAD"} else ("patients.create",)
        )
        return super().get_permissions()

    @extend_schema(operation_id="patients_list")
    def get(self, request: Request) -> Response:
        allowed = {"q", "gender", "ordering", "page", "page_size", "match"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )

        queryset: QuerySet[Patient] = Patient.objects.select_related("organization")
        query = request.query_params.get("q", "")
        normalized_query = normalize_text(query)
        match_mode = request.query_params.get("match", "")
        if match_mode not in {"", "first"}:
            raise ValidationError({"match": "Unsupported patient match mode."})
        first_match = match_mode == "first"
        if first_match and not normalized_query:
            raise ValidationError({"q": "A search term is required."})
        exact_file_regex = None
        if (
            normalized_query.isascii()
            and normalized_query.isdecimal()
            and len(normalized_query) <= 32
        ):
            exact_file_regex = rf"^0*{normalized_query.lstrip('0') or '0'}$"
        exact_identity = Q()
        exact_name = Q()
        if first_match:
            queryset = queryset.annotate(
                full_name_for_search=Concat("first_name", Value(" "), "last_name"),
            )
            exact_identity = Q(national_id=normalized_query) | Q(
                alternate_identifier__iexact=normalized_query
            )
            phone = normalize_phone(query)
            if phone and phone.lstrip("+").isascii() and phone.lstrip("+").isdigit():
                exact_identity |= Q(mobile=phone) | Q(landline=phone)
            exact_name = Q(full_name_for_search__iexact=normalized_query)
        if normalized_query:
            for term in normalized_query.split():
                matches = Q(search_document__icontains=term) | Q(landline__icontains=term)
                if exact_file_regex:
                    matches |= Q(file_number__regex=exact_file_regex)
                if first_match:
                    matches |= exact_identity | exact_name
                queryset = queryset.filter(matches)
        gender = request.query_params.get("gender")
        if gender:
            if gender not in Patient.Gender.values:
                raise ValidationError({"gender": "Unsupported gender filter."})
            queryset = queryset.filter(gender=gender)

        ordering = request.query_params.get("ordering", "file_number")
        ordering_field = ordering[1:] if ordering.startswith("-") else ordering
        allowed_ordering = {"file_number", "first_name", "last_name", "created_at"}
        if ordering_field not in allowed_ordering:
            raise ValidationError({"ordering": "Unsupported patient ordering field."})
        if first_match:
            # Exact identifiers precede substring matches. For equally matching
            # patients, take the earliest file number regardless of list sorting.
            priorities = []
            if exact_file_regex:
                priorities.append(When(file_number__regex=exact_file_regex, then=Value(0)))
            priorities.extend(
                [
                    When(exact_identity, then=Value(1)),
                    When(exact_name, then=Value(2)),
                ]
            )
            queryset = queryset.annotate(
                first_match_rank=Case(*priorities, default=Value(3), output_field=IntegerField()),
                file_number_length=Length("file_number"),
            ).order_by("first_match_rank", "file_number_length", "file_number", "pk")[:1]
        elif ordering_field == "file_number":
            queryset = queryset.annotate(file_number_length=Length("file_number"))
            prefix = "-" if ordering.startswith("-") else ""
            # Older records may still have zero-padded file numbers. Give the
            # exact displayed number priority before paginating broad matches.
            priority = []
            if exact_file_regex:
                queryset = queryset.annotate(
                    exact_file_match=Case(
                        When(file_number__regex=exact_file_regex, then=Value(0)),
                        default=Value(1),
                        output_field=IntegerField(),
                    ),
                )
                priority.append("exact_file_match")
            queryset = queryset.order_by(*priority, prefix + "file_number_length", ordering, "pk")
        else:
            queryset = queryset.order_by(ordering, "pk")

        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        page_items: list[Patient] = page if page is not None else []
        doctor_summaries = get_doctor_summaries(
            patient.primary_doctor_id
            for patient in page_items
            if patient.primary_doctor_id is not None
        )
        serializer = PatientReadSerializer(
            page_items, many=True, context={"doctor_summaries": doctor_summaries}
        )
        rows = serializer.data
        # Patient-list access alone does not grant access to insurance referrals.
        if page_items and request.user.has_perm("insurance.referrals.read"):
            from dr_saadat.apps.insurance.application.referrals import current_insurer_names

            insurer_names = current_insurer_names(
                [item.pk for item in page_items], timezone.localdate()
            )
            for row, patient in zip(rows, page_items, strict=True):
                row["insurer_name"] = insurer_names.get(patient.pk)
        # Last visit is a demographic directory summary, not appointment history.
        if request.user.has_perm("appointments.read"):
            from django.db.models import Max

            from dr_saadat.apps.appointments.models import Appointment

            visits = dict(
                Appointment.objects.filter(
                    patient_id__in=[p.pk for p in page_items],
                    status=Appointment.Status.ATTENDED,
                    appointment_date__lte=timezone.localdate(),
                )
                .values("patient_id")
                .annotate(last=Max("appointment_date"))
                .values_list("patient_id", "last")
            )
            for row, patient in zip(rows, page_items, strict=True):
                row["last_visit"] = visits[patient.pk].isoformat() if patient.pk in visits else None
        return paginator.get_paginated_response(rows)

    @extend_schema(
        operation_id="patients_create",
        request=PatientCreateSerializer,
        responses={201: PatientReadSerializer},
    )
    def post(self, request: Request) -> Response:
        submitted = request.data
        if (
            isinstance(submitted, Mapping)
            and "initial_medical" in submitted
            and not request.user.has_perms(
                ("patients.read", "patients.update", "clinical.confidential.read")
            )
        ):
            raise PermissionDenied("You do not have permission to enter medical history.")
        serializer = PatientCreateSerializer(data=submitted)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                values = dict(serializer.validated_data)
                initial_medical = values.pop("initial_medical", None)
                patient = create_patient(actor=request.user, values=values)
                synchronize_patient_organization(
                    patient=patient, actor=request.user, previous_organization_id=None
                )
                synchronize_primary_doctor(
                    patient=patient, actor=request.user, previous_doctor_id=None
                )
                record_event(
                    actor=request.user,
                    action="patients.patient.created",
                    module="patients",
                    object_type="patient",
                    object_id=str(patient.pk),
                    after_data={
                        "file_number": patient.file_number,
                        "primary_doctor_id": (
                            str(patient.primary_doctor_id) if patient.primary_doctor_id else None
                        ),
                    },
                    request=request._request,
                )
                if initial_medical:
                    _save_patient_medical(patient, initial_medical, request)
        except PrimaryDoctorUnavailable as exc:
            raise ValidationError(
                {"primary_doctor_id": "The selected doctor is no longer active."}
            ) from exc
        except IntegrityError as exc:
            raise Conflict("The patient identity or generated file number already exists.") from exc
        return Response(
            {"id": str(patient.pk), "file_number": patient.file_number},
            status=status.HTTP_201_CREATED,
        )


class PatientDetailView(APIView):
    serializer_class = PatientReadSerializer
    permission_classes = [IsAuthenticated, HasPatientPermissions]

    def get_permissions(self) -> Any:
        if self.request.method in {"GET", "HEAD"}:
            self.required_permissions: tuple[str, ...] = ("patients.read",)
        else:
            self.required_permissions = ("patients.update", "patients.read")
        return super().get_permissions()

    @extend_schema(operation_id="patients_retrieve", responses=PatientReadSerializer)
    def get(self, request: Request, patient_id: UUID) -> Response:
        data = PatientReadSerializer(_get_patient(patient_id)).data
        if request.user.has_perm("finance.patient_summary.read") or request.user.has_perm(
            "finance.reports"
        ):
            from dr_saadat.apps.finance.application.patient_summary import patient_summary

            data["financial_summary"] = patient_summary(patient_id)
        return Response(data)

    @extend_schema(
        operation_id="patients_update",
        request=PatientUpdateSerializer,
        responses=PatientReadSerializer,
    )
    def patch(self, request: Request, patient_id: UUID) -> Response:
        event = None
        if (
            isinstance(request.data, Mapping)
            and "medical_update" in request.data
            and not (
                request.user.has_perm("clinical.confidential.read")
                and request.user.has_perm("patients.read")
            )
        ):
            raise PermissionDenied("You do not have permission to enter medical history.")
        try:
            with transaction.atomic():
                patient = _patient_queryset().select_for_update().filter(pk=patient_id).first()
                if patient is None:
                    raise Http404
                expected_version = request.headers.get("X-DR-Patient-Version")
                if expected_version is not None and expected_version not in {
                    PatientReadSerializer(patient).data["updated_at"],
                    patient.updated_at.isoformat(),
                }:
                    raise Conflict(
                        "اطلاعات پرونده توسط کاربر دیگری تغییر کرده است. فرم را دوباره باز کنید."
                    )
                previous_organization_id = patient.organization_id
                previous_doctor_id = patient.primary_doctor_id
                before_values = PatientReadSerializer(patient).data
                serializer = PatientUpdateSerializer(patient, data=request.data, partial=True)
                serializer.is_valid(raise_exception=True)
                request_fields = request.data.keys() if isinstance(request.data, dict) else ()
                changed_fields = sorted(set(request_fields) & set(serializer.fields.keys()))
                if "primary_doctor_id" in serializer.validated_data and (
                    is_reception(request.user)
                    or not request.user.has_perm("patients.assign_primary_doctor")
                ):
                    raise PermissionDenied("You do not have permission to assign a primary doctor.")
                if not expected_version and set(changed_fields) - {
                    "primary_doctor_id",
                    "organization_id",
                }:
                    raise Conflict("برای ویرایش مشخصات، نسخه پرونده را دوباره دریافت کنید.")
                values = dict(serializer.validated_data)
                medical = values.pop("medical_update", None)
                patient = serializer.update(
                    patient, {**values, "updated_by": cast(Any, request.user)}
                )
                synchronize_patient_organization(
                    patient=patient,
                    actor=request.user,
                    previous_organization_id=previous_organization_id,
                )
                synchronize_primary_doctor(
                    patient=patient, actor=request.user, previous_doctor_id=previous_doctor_id
                )
                updated_values = PatientReadSerializer(patient).data
                changed_fields = [
                    field
                    for field in changed_fields
                    if field != "medical_update"
                    and before_values.get(field) != updated_values.get(field)
                ]
                if changed_fields and not medical:
                    event = record_event(
                        actor=request.user,
                        action="patients.patient.updated",
                        tracking_prefix="DOC"
                        if set(changed_fields)
                        <= {
                            "physical_pre_treatment_photo_received",
                            "physical_post_treatment_photo_received",
                            "physical_cbct_received",
                        }
                        else "PAT",
                        module="patients",
                        object_type="patient",
                        object_id=str(patient.pk),
                        before_data={
                            "organization_id": previous_organization_id,
                            "primary_doctor_id": (
                                str(previous_doctor_id) if previous_doctor_id else None
                            ),
                        },
                        after_data={
                            "changed_fields": changed_fields,
                            "organization_id": patient.organization_id,
                            "primary_doctor_id": (
                                str(patient.primary_doctor_id)
                                if patient.primary_doctor_id
                                else None
                            ),
                        },
                        request=request._request,
                    )
                if medical:
                    event = _save_patient_medical(
                        patient, medical, request, profile_fields=changed_fields
                    )
        except PrimaryDoctorUnavailable as exc:
            raise ValidationError(
                {"primary_doctor_id": "The selected doctor is no longer active."}
            ) from exc
        except IntegrityError as exc:
            raise Conflict("The patient identity already exists.") from exc
        data = PatientReadSerializer(patient).data
        if event is not None:
            data["operation_id"] = str(event.event_id)
            data["tracking_code"] = event.tracking_code
        return Response(data)


def _save_patient_medical(
    patient: Patient,
    values: dict[str, Any],
    request: Request,
    *,
    profile_fields: list[str] | None = None,
) -> AuditEvent | None:
    """Apply validated medical sections inside the caller's transaction."""
    actor = cast(Any, request.user)
    counts: dict[str, int] = {}

    absent = set(values.get("confirmed_absent", patient.confirmed_absent))
    for key, model in (
        ("allergies", PatientAllergy),
        ("conditions", PatientCondition),
        ("medications", PatientMedication),
    ):
        if key not in absent:
            continue
        if key in values and values[key] and "confirmed_absent" not in values:
            absent.discard(key)
        elif values.get(key) or (
            key not in values and model.objects.filter(patient=patient, is_active=True).exists()
        ):
            raise ValidationError({key: "وجود سابقه با گزینه ندارد سازگار نیست."})
    patient.confirmed_absent = sorted(absent)
    receipt_fields = (
        "has_opg",
        "physical_pre_treatment_photo_received",
        "physical_post_treatment_photo_received",
        "physical_cbct_received",
    )
    if values:
        patient.updated_by = actor
        update_fields = ["updated_by", "updated_at", "confirmed_absent"]
        for field in receipt_fields:
            if field in values:
                setattr(patient, field, values[field])
                update_fields.append(field)
        patient.save(update_fields=update_fields)

    if "allergies" in values:
        PatientAllergy.objects.filter(patient=patient, is_active=True).update(
            is_active=False, updated_at=timezone.now()
        )
        for item in values["allergies"]:
            PatientAllergy.objects.create(patient=patient, created_by=actor, **item)
        counts["allergies"] = len(values["allergies"])

    if "conditions" in values:
        PatientCondition.objects.filter(patient=patient, is_active=True).update(
            is_active=False, updated_at=timezone.now()
        )
        for item in values["conditions"]:
            PatientCondition.objects.create(patient=patient, created_by=actor, **item)
        counts["conditions"] = len(values["conditions"])

    if "medications" in values:
        PatientMedication.objects.filter(patient=patient, is_active=True).update(
            is_active=False, updated_at=timezone.now()
        )
        for item in values["medications"]:
            PatientMedication.objects.create(patient=patient, created_by=actor, **item)
        counts["medications"] = len(values["medications"])

    if values:
        return record_event(
            actor=request.user,
            action="patients.medical.updated",
            tracking_prefix="PAT",
            module="patients",
            object_type="patient",
            object_id=str(patient.pk),
            after_data={
                "updated_sections": sorted(values.keys()),
                "active_counts": counts,
                **({"profile_changed_fields": profile_fields} if profile_fields else {}),
            },
            request=request._request,
        )
    return None


class PatientMedicalView(APIView):
    serializer_class = PatientMedicalUpdateSerializer
    permission_classes = [IsAuthenticated, HasPatientPermissions]

    def get_permissions(self) -> Any:
        self.required_permissions: tuple[str, ...] = (
            ("patients.read", "clinical.confidential.read")
            if self.request.method in {"GET", "HEAD"}
            else ("patients.read", "patients.update", "clinical.confidential.read")
        )
        return super().get_permissions()

    @extend_schema(operation_id="patients_medical_retrieve")
    def get(self, request: Request, patient_id: UUID) -> Response:
        patient = _get_patient(patient_id)
        return Response(
            {
                "has_opg": patient.has_opg,
                "physical_pre_treatment_photo_received": patient.physical_pre_treatment_photo_received,
                "physical_post_treatment_photo_received": patient.physical_post_treatment_photo_received,
                "physical_cbct_received": patient.physical_cbct_received,
                "confirmed_absent": patient.confirmed_absent,
                "version": patient.updated_at.isoformat(),
                "allergies": PatientAllergyReadSerializer(
                    PatientAllergy.objects.filter(patient=patient, is_active=True), many=True
                ).data,
                "conditions": PatientConditionReadSerializer(
                    PatientCondition.objects.filter(patient=patient, is_active=True), many=True
                ).data,
                "medications": PatientMedicationReadSerializer(
                    PatientMedication.objects.filter(patient=patient, is_active=True), many=True
                ).data,
            }
        )

    @extend_schema(operation_id="patients_medical_update", request=PatientMedicalUpdateSerializer)
    @transaction.atomic
    def put(self, request: Request, patient_id: UUID) -> Response:
        patient = _patient_queryset().select_for_update().filter(pk=patient_id).first()
        if patient is None:
            raise Http404
        version = request.headers.get("X-DR-Patient-Version")
        serializer = PatientMedicalUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if version != patient.updated_at.isoformat():
            raise Conflict(
                "سوابق بیمار تغییر کرده است یا نسخه پرونده ارسال نشده است. پرونده را دوباره باز کنید."
            )
        values = cast(dict[str, Any], serializer.validated_data)
        event = _save_patient_medical(patient, values, request)
        response = self.get(request, patient_id)
        if event is not None:
            response.data["operation_id"] = str(event.event_id)
            response.data["tracking_code"] = event.tracking_code
        return response


class PatientChangeLookupView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = ("patients.read", "audit.read")

    @extend_schema(operation_id="patients_change_lookup")
    def get(self, request: Request, patient_id: UUID, operation_id: str) -> Response:
        reference = operation_id.strip().upper()
        if reference.startswith(("PAT-", "DOC-")):
            criteria: dict[str, str | UUID] = {"tracking_code": reference}
        else:
            try:
                criteria = {"event_id": UUID(reference)}
            except ValueError as exc:
                raise Http404 from exc
        events = AuditEvent.objects.select_related("actor").filter(
            **criteria,
            object_type="patient",
            object_id=str(patient_id),
            module="patients",
            outcome=AuditEvent.Outcome.SUCCESS,
        )
        allowed = ["patients.patient.updated"]
        if request.user.has_perm("clinical.confidential.read"):
            allowed.append("patients.medical.updated")
        if is_reception(request.user):
            raise Http404
        event = events.filter(action__in=allowed).first()
        if (
            event is None
            and reference.startswith("DOC-")
            and request.user.has_perm("documents.read")
        ):
            event = (
                AuditEvent.objects.select_related("actor")
                .filter(
                    tracking_code=reference,
                    action="documents.patient_document.uploaded",
                    object_type="patient_document",
                    module="documents",
                    outcome=AuditEvent.Outcome.SUCCESS,
                    after_data__patient_id=str(patient_id),
                    after_data__source_type="patient",
                )
                .first()
            )
        if event is None:
            raise Http404
        details = event.after_data or {}
        fields = details.get(
            "updated_sections" if event.action == "patients.medical.updated" else "changed_fields",
            [],
        )
        profile_fields = details.get("profile_changed_fields", [])
        section = "medical" if event.action == "patients.medical.updated" else "profile"
        if section == "medical" and profile_fields:
            section = "profile_and_medical"
            fields = [*profile_fields, *fields]
        if (event.tracking_code or "").startswith("DOC-"):
            section = "documents"
            if event.action == "documents.patient_document.uploaded":
                fields = ["document_uploaded"]
        return Response(
            {
                "operation_id": str(event.event_id),
                "tracking_code": event.tracking_code,
                "section": section,
                "occurred_at": event.occurred_at.isoformat(),
                "actor": event.actor.get_username() if event.actor else None,
                "fields": fields,
            }
        )


class PatientOptionListCreateView(APIView):
    serializer_class = PatientOptionSerializer
    permission_classes = [IsAuthenticated, HasPatientPermissions]

    def get_permissions(self) -> Any:
        self.required_permissions: tuple[str, ...] = (
            ("patients.read",)
            if self.request.method in {"GET", "HEAD"}
            and not (self.request.user and self.request.user.has_perm("settings.manage"))
            else ("settings.manage",)
        )
        return super().get_permissions()

    @extend_schema(operation_id="patient_options_list")
    def get(self, request: Request) -> Response:
        allowed = {"category", "include_inactive"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": "Unsupported option query parameter."})
        include_inactive = request.query_params.get("include_inactive", "false")
        if include_inactive not in {"true", "false"}:
            raise ValidationError({"include_inactive": "مقدار این فیلتر باید true یا false باشد."})
        if include_inactive == "true" and not request.user.has_perm("settings.manage"):
            raise PermissionDenied("مدیریت گزینه‌های غیرفعال فقط برای کاربران مجاز است.")
        queryset = PatientOption.objects.all()
        if include_inactive != "true":
            queryset = queryset.filter(is_active=True)
        category = request.query_params.get("category")
        if category:
            if category not in PatientOption.Category.values:
                raise ValidationError({"category": "Unsupported option category."})
            queryset = queryset.filter(category=category)
        return Response(PatientOptionSerializer(queryset, many=True).data)

    @extend_schema(operation_id="patient_options_create", request=PatientOptionSerializer)
    @transaction.atomic
    def post(self, request: Request) -> Response:
        # Serialize validation and persistence across category/label edits.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(1935764836, 2)")
        serializer = PatientOptionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        option = serializer.save()
        record_event(
            actor=request.user,
            action="patients.option.created",
            module="patients",
            object_type="patient_option",
            object_id=str(option.pk),
            after_data={"category": option.category, "value": option.value},
            request=request._request,
        )
        return Response(PatientOptionSerializer(option).data, status=status.HTTP_201_CREATED)


class PatientOptionDetailView(APIView):
    serializer_class = PatientOptionSerializer
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = ("settings.manage",)

    @extend_schema(operation_id="patient_options_update", request=PatientOptionSerializer)
    @transaction.atomic
    def patch(self, request: Request, option_id: int) -> Response:
        # Serialize validation and persistence across category/label edits.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(1935764836, 2)")
        option = PatientOption.objects.select_for_update().filter(pk=option_id).first()
        if option is None:
            raise Http404
        serializer = PatientOptionSerializer(option, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changed_fields = sorted(serializer.validated_data.keys())
        option = serializer.save()
        if changed_fields:
            record_event(
                actor=request.user,
                action="patients.option.updated",
                module="patients",
                object_type="patient_option",
                object_id=str(option.pk),
                after_data={"changed_fields": changed_fields, "is_active": option.is_active},
                request=request._request,
            )
        return Response(PatientOptionSerializer(option).data)


class PatientOrganizationHistoryView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = ("patients.read",)

    @extend_schema(
        operation_id="patient_organization_history",
        responses=inline_serializer(
            name="PatientOrganizationHistoryItem",
            many=True,
            fields={
                "id": serializers.IntegerField(),
                "organization_id": serializers.IntegerField(),
                "organization_name": serializers.CharField(),
                "assigned_at": serializers.DateTimeField(),
                "ended_at": serializers.DateTimeField(allow_null=True),
                "changed_by_id": serializers.IntegerField(allow_null=True),
            },
        ),
    )
    def get(self, request: Request, patient_id: UUID) -> Response:
        _get_patient(patient_id)
        return Response(get_patient_organization_history(patient_id))


class PatientPrimaryDoctorHistoryView(APIView):
    permission_classes = [IsAuthenticated, HasPatientPermissions]
    required_permissions = ("patients.read", "doctors.read")

    @extend_schema(
        operation_id="patients_primary_doctor_history",
        responses=inline_serializer(
            name="PatientPrimaryDoctorHistoryItem",
            many=True,
            fields={
                "doctor_id": serializers.UUIDField(),
                "doctor_name": serializers.CharField(),
                "assigned_at": serializers.DateTimeField(),
                "ended_at": serializers.DateTimeField(allow_null=True),
                "changed_by_id": serializers.IntegerField(allow_null=True),
            },
        ),
    )
    def get(self, request: Request, patient_id: UUID) -> Response:
        _get_patient(patient_id)
        return Response(get_primary_doctor_history(patient_id))
