"""Private patient-document upload, listing and download endpoints."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.documents.api.permissions import HasDocumentPermissions
from dr_saadat.apps.documents.api.serializers import (
    PatientDocumentPageSerializer,
    PatientDocumentReadSerializer,
    PatientDocumentUploadResultSerializer,
    PatientDocumentUploadSerializer,
)
from dr_saadat.apps.documents.application.uploads import (
    InvalidDocumentSource,
    create_patient_document,
)
from dr_saadat.apps.documents.models import PatientDocument
from dr_saadat.apps.documents.storage import (
    DocumentScannerUnavailable,
    InfectedDocument,
    InvalidDocument,
    document_storage,
)
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession


class DocumentScannerUnavailableAPI(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "The required document security scanner is unavailable."
    default_code = "document_scanner_unavailable"


def _source_permission(source_type: str) -> str | None:
    if source_type == PatientDocument.SourceType.TREATMENT_SESSION:
        return "treatments.read"
    if source_type == PatientDocument.SourceType.APPOINTMENT:
        return "appointments.read"
    if source_type == PatientDocument.SourceType.INSURANCE_REFERRAL:
        return "insurance.referrals.read"
    return None


def _require_source_permission(user: Any, source_type: str) -> None:
    required = _source_permission(source_type)
    if required and not user.has_perm(required):
        raise PermissionDenied("You do not have permission to access this document source.")


def _reception_source_scope(patient: Patient) -> Q:
    # A binary document cannot safely be redacted item by item. Any session
    # containing a restricted item is therefore unavailable to reception.
    restricted = TreatmentItem.objects.filter(
        session__patient_id=patient.pk,
    ).filter(Q(hidden_from_reception=True) | Q(insurance_only=True))
    sessions = TreatmentSession.objects.filter(patient_id=patient.pk).exclude(
        pk__in=restricted.values("session_id")
    )
    appointments = Appointment.objects.filter(
        patient_id=patient.pk, appointment_date__gte=timezone.localdate()
    )
    return (
        ~Q(
            source_type__in=(
                PatientDocument.SourceType.TREATMENT_SESSION,
                PatientDocument.SourceType.APPOINTMENT,
            )
        )
        | Q(
            source_type=PatientDocument.SourceType.TREATMENT_SESSION,
            source_id__in=sessions.values("pk"),
        )
        | Q(
            source_type=PatientDocument.SourceType.APPOINTMENT,
            source_id__in=appointments.values("pk"),
        )
    )


def _require_reception_source(
    patient: Patient, user: Any, source_type: str, source_id: Any
) -> None:
    if not is_reception(user):
        return
    if source_type == PatientDocument.SourceType.TREATMENT_SESSION:
        allowed = TreatmentSession.objects.filter(pk=source_id, patient_id=patient.pk).exists()
        restricted = (
            TreatmentItem.objects.filter(session_id=source_id)
            .filter(Q(hidden_from_reception=True) | Q(insurance_only=True))
            .exists()
        )
        if not allowed or restricted:
            raise Http404
    elif source_type == PatientDocument.SourceType.APPOINTMENT:
        if not Appointment.objects.filter(
            pk=source_id, patient_id=patient.pk, appointment_date__gte=timezone.localdate()
        ).exists():
            raise Http404


def _patient_documents_for_user(*, patient: Patient, user: Any) -> Any:
    queryset = PatientDocument.objects.filter(patient=patient)
    if not user.has_perm("treatments.read"):
        queryset = queryset.exclude(source_type=PatientDocument.SourceType.TREATMENT_SESSION)
    if not user.has_perm("appointments.read"):
        queryset = queryset.exclude(source_type=PatientDocument.SourceType.APPOINTMENT)
    if not user.has_perm("insurance.referrals.read"):
        queryset = queryset.exclude(source_type=PatientDocument.SourceType.INSURANCE_REFERRAL)
    if is_reception(user):
        queryset = queryset.filter(_reception_source_scope(patient))
    return queryset


class PatientDocumentListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasDocumentPermissions]

    def get_permissions(self) -> Any:
        self.required_permissions = (
            ("documents.read", "patients.read")
            if self.request.method in {"GET", "HEAD"}
            else ("documents.create", "patients.read")
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="patient_documents_list",
        responses=PatientDocumentPageSerializer,
    )
    def get(self, request: Request, patient_id: UUID) -> Response:
        patient = get_object_or_404(Patient, pk=patient_id)
        documents = _patient_documents_for_user(patient=patient, user=request.user)
        paginator = BoundedPageNumberPagination()
        page: Sequence[Any] | None = paginator.paginate_queryset(documents, request, view=self)
        page_items = page if page is not None else []
        serializer = PatientDocumentReadSerializer(page_items, many=True)
        return paginator.get_paginated_response(serializer.data)

    @extend_schema(
        operation_id="patient_documents_create",
        request=PatientDocumentUploadSerializer,
        responses={status.HTTP_201_CREATED: PatientDocumentUploadResultSerializer},
    )
    def post(self, request: Request, patient_id: UUID) -> Response:
        patient = get_object_or_404(Patient, pk=patient_id)
        serializer = PatientDocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        source_type = values["source_type"]
        _require_source_permission(request.user, source_type)
        _require_reception_source(patient, request.user, source_type, values.get("source_id"))
        try:
            document, event = create_patient_document(
                patient=patient,
                actor=request.user,
                uploaded_file=values["file"],
                category=values["category"],
                source_type=source_type,
                source_id=values.get("source_id"),
                request=request._request,
            )
        except InvalidDocumentSource as exc:
            raise ValidationError({"source_id": str(exc)}) from exc
        except InfectedDocument as exc:
            raise ValidationError({"file": str(exc)}) from exc
        except InvalidDocument as exc:
            raise ValidationError({"file": str(exc)}) from exc
        except DocumentScannerUnavailable as exc:
            raise DocumentScannerUnavailableAPI() from exc

        return Response(
            {**PatientDocumentReadSerializer(document).data, "tracking_code": event.tracking_code},
            status=status.HTTP_201_CREATED,
        )


class PatientDocumentDownloadView(APIView):
    permission_classes = [IsAuthenticated, HasDocumentPermissions]
    required_permissions = ("documents.download", "patients.read")

    @extend_schema(
        operation_id="patient_documents_download",
        responses={status.HTTP_200_OK: OpenApiTypes.BINARY},
    )
    def get(self, request: Request, patient_id: UUID, document_id: UUID) -> FileResponse:
        patient = get_object_or_404(Patient, pk=patient_id)
        document = get_object_or_404(
            PatientDocument,
            pk=document_id,
            patient=patient,
        )
        _require_source_permission(request.user, document.source_type)
        _require_reception_source(patient, request.user, document.source_type, document.source_id)

        if document.scan_status != PatientDocument.ScanStatus.CLEAN and document.scan_status != (
            PatientDocument.ScanStatus.NOT_SCANNED
        ):
            raise Http404

        storage = document_storage()
        if not storage.exists(document.storage_key):
            raise Http404

        record_event(
            actor=request.user,
            action="documents.patient_document.downloaded",
            module="documents",
            object_type="patient_document",
            object_id=str(document.pk),
            after_data={
                "patient_id": str(patient.pk),
                "source_type": document.source_type,
                "size_bytes": document.size_bytes,
                "sha256": document.sha256,
            },
            request=request._request,
        )
        response = FileResponse(
            storage.open(document.storage_key, "rb"),
            as_attachment=True,
            filename=document.original_filename,
            content_type="application/octet-stream",
        )
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        response["Content-Security-Policy"] = "sandbox"
        return response
