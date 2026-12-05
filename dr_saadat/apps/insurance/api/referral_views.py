"""Permission-checked API endpoints for patient insurance referrals."""

from collections.abc import Sequence
from typing import Any
from uuid import UUID

from django.db import IntegrityError
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.insurance.api.permissions import HasInsurancePermissions
from dr_saadat.apps.insurance.api.referral_serializers import (
    InsuranceReferralCreateSerializer,
    InsuranceReferralReadSerializer,
    InsuranceReferralSendSerializer,
    InsuranceReferralStatusHistorySerializer,
)
from dr_saadat.apps.insurance.application.referrals import (
    ReferralReferenceUnavailable,
    ReferralStateConflict,
    create_referral,
    set_referral_sent,
)
from dr_saadat.apps.insurance.models import InsuranceReferral


class InsuranceReferralListCreateView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    serializer_class = InsuranceReferralReadSerializer
    required_permission = ""

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "insurance.referrals.create"
            if self.request.method == "POST"
            else "insurance.referrals.read"
        )
        return super().get_permissions()

    @extend_schema(
        operation_id="insurance_referrals_list",
        responses=InsuranceReferralReadSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to read patient records.")
        allowed = {"patient_id", "insurer_id", "contract_id"}
        unknown = set(request.query_params) - allowed
        if unknown:
            raise ValidationError({"query": f"Unsupported filters: {', '.join(sorted(unknown))}."})
        queryset = InsuranceReferral.objects.select_related("insurer", "contract__insurer").all()
        if request.query_params.get("patient_id"):
            queryset = queryset.filter(patient_id=request.query_params["patient_id"])
        insurer_id = request.query_params.get("insurer_id")
        if insurer_id:
            try:
                insurer_uuid = UUID(insurer_id)
            except ValueError as exc:
                raise ValidationError({"insurer_id": "Enter a valid UUID."}) from exc
            queryset = queryset.filter(insurer_id=insurer_uuid)
        contract_id = request.query_params.get("contract_id")
        if contract_id:
            try:
                contract_uuid = UUID(contract_id)
            except ValueError as exc:
                raise ValidationError({"contract_id": "Enter a valid UUID."}) from exc
            queryset = queryset.filter(contract_id=contract_uuid)
        return Response(InsuranceReferralReadSerializer(queryset, many=True).data)

    @extend_schema(
        operation_id="insurance_referrals_create",
        request=InsuranceReferralCreateSerializer,
        responses={201: InsuranceReferralReadSerializer},
    )
    def post(self, request: Request) -> Response:
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to create patient-linked records.")
        serializer = InsuranceReferralCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            referral = create_referral(values=serializer.validated_data, actor=request.user)
        except ReferralReferenceUnavailable as exc:
            raise ValidationError(str(exc)) from exc
        except IntegrityError as exc:
            raise Conflict("This referral number already exists for the selected insurer.") from exc
        snapshot = InsuranceReferralReadSerializer(referral).data
        record_event(
            actor=request.user,
            action="insurance.referral.created",
            module="insurance",
            object_type="insurance_referral",
            object_id=str(referral.pk),
            before_data=None,
            after_data=dict(snapshot),
            request=request._request,
        )
        return Response(snapshot, status=status.HTTP_201_CREATED)


class InsuranceReferralDetailView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = "insurance.referrals.read"

    def get_permissions(self) -> Sequence[Any]:
        action = self.request.path.rstrip("/").rsplit("/", 1)[-1]
        if self.request.method == "GET":
            self.required_permission = "insurance.referrals.read"
        elif action == "revert":
            self.required_permission = "insurance.referrals.revert"
        else:
            self.required_permission = "insurance.referrals.submit"
        return super().get_permissions()

    def _get(self, referral_id: UUID) -> InsuranceReferral:
        referral = (
            InsuranceReferral.objects.select_related("insurer", "contract__insurer")
            .filter(pk=referral_id)
            .first()
        )
        if referral is None:
            raise Http404
        return referral

    @extend_schema(
        operation_id="insurance_referrals_retrieve",
        responses=InsuranceReferralReadSerializer,
    )
    def get(self, request: Request, referral_id: UUID) -> Response:
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to read patient records.")
        referral = self._get(referral_id)
        return Response(InsuranceReferralReadSerializer(referral).data)

    @extend_schema(
        operation_id="insurance_referrals_detail_submit",
        request=InsuranceReferralSendSerializer,
        responses=InsuranceReferralReadSerializer,
    )
    def post(self, request: Request, referral_id: UUID) -> Response:
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to access patient-linked records.")
        serializer = InsuranceReferralSendSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        action = request.path.rstrip("/").rsplit("/", 1)[-1]
        sent = action == "submit"
        if not sent:
            if not request.user.has_perm("insurance.referrals.revert"):
                raise PermissionDenied("You do not have permission to revert referral submission.")
        before = InsuranceReferralReadSerializer(self._get(referral_id)).data
        try:
            referral = set_referral_sent(
                referral_id,
                sent=sent,
                actor=request.user,
                note=serializer.validated_data.get("note", ""),
            )
        except ReferralStateConflict as exc:
            raise Conflict(str(exc)) from exc
        if referral is None:
            raise Http404
        after = InsuranceReferralReadSerializer(referral).data
        record_event(
            actor=request.user,
            action=(
                "insurance.referral.submitted" if sent else "insurance.referral.submission_reverted"
            ),
            module="insurance",
            object_type="insurance_referral",
            object_id=str(referral.pk),
            before_data=dict(before),
            after_data=dict(after),
            request=request._request,
        )
        return Response(after)


class InsuranceReferralSubmitView(InsuranceReferralDetailView):
    @extend_schema(
        operation_id="insurance_referrals_submit_retrieve",
        responses=InsuranceReferralReadSerializer,
    )
    def get(self, request: Request, referral_id: UUID) -> Response:
        return super().get(request, referral_id)

    @extend_schema(
        operation_id="insurance_referrals_submit",
        request=InsuranceReferralSendSerializer,
        responses=InsuranceReferralReadSerializer,
    )
    def post(self, request: Request, referral_id: UUID) -> Response:
        return super().post(request, referral_id)


class InsuranceReferralRevertView(InsuranceReferralDetailView):
    @extend_schema(
        operation_id="insurance_referrals_revert_retrieve",
        responses=InsuranceReferralReadSerializer,
    )
    def get(self, request: Request, referral_id: UUID) -> Response:
        return super().get(request, referral_id)

    @extend_schema(
        operation_id="insurance_referrals_revert",
        request=InsuranceReferralSendSerializer,
        responses=InsuranceReferralReadSerializer,
    )
    def post(self, request: Request, referral_id: UUID) -> Response:
        return super().post(request, referral_id)


class InsuranceReferralHistoryView(APIView):
    permission_classes = (IsAuthenticated, HasInsurancePermissions)
    required_permission = "insurance.referrals.read"
    serializer_class = InsuranceReferralStatusHistorySerializer

    @extend_schema(
        operation_id="insurance_referrals_history",
        responses=InsuranceReferralStatusHistorySerializer(many=True),
    )
    def get(self, request: Request, referral_id: UUID) -> Response:
        if not request.user.has_perm("patients.read"):
            raise PermissionDenied("You do not have permission to read patient records.")
        if not InsuranceReferral.objects.filter(pk=referral_id).exists():
            raise Http404
        history = InsuranceReferral.objects.get(pk=referral_id).status_history.select_related(
            "changed_by"
        )
        return Response(InsuranceReferralStatusHistorySerializer(history, many=True).data)
