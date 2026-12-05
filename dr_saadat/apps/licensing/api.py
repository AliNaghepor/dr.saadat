"""Public, signature-authenticated endpoints for offline license operations."""

from django.urls import path
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.licensing.service import (
    LicensingError,
    activate_license,
    apply_license_control,
    apply_support_response,
    create_activation_request,
    create_support_challenge,
    get_license_status,
)


class SignedEnvelopeSerializer(StrictSerializer):
    token = serializers.JSONField()


class SupportChallengeSerializer(StrictSerializer):
    license_id = serializers.UUIDField()
    source_device_fingerprint = serializers.RegexField(r"^[a-f0-9]{64}$")


class SupportResponseSerializer(StrictSerializer):
    response = serializers.JSONField()


class PublicLicenseView(APIView):
    authentication_classes: list[type[BaseAuthentication]] = []
    permission_classes = [AllowAny]


class LicenseStatusView(PublicLicenseView):
    @extend_schema(
        operation_id="license_status",
        tags=["License"],
        responses=serializers.DictField(),
    )
    def get(self, request: Request) -> Response:
        return Response(get_license_status())


class ActivationRequestView(PublicLicenseView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "license_activation"

    @extend_schema(
        operation_id="license_activation_request",
        tags=["License"],
        responses=serializers.DictField(),
    )
    def post(self, request: Request) -> Response:
        try:
            return Response(create_activation_request())
        except LicensingError as exc:
            raise ValidationError({"license": str(exc)}) from exc


class LicenseActivateView(PublicLicenseView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "license_activation"

    @extend_schema(
        operation_id="license_activate",
        tags=["License"],
        request=SignedEnvelopeSerializer,
        responses=serializers.DictField(),
    )
    def post(self, request: Request) -> Response:
        serializer = SignedEnvelopeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            return Response(activate_license(serializer.validated_data["token"]))
        except LicensingError as exc:
            raise ValidationError({"license": str(exc)}) from exc


class LicenseControlView(PublicLicenseView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "license_activation"

    @extend_schema(
        operation_id="license_apply_control",
        tags=["License"],
        request=SignedEnvelopeSerializer,
        responses=serializers.DictField(),
    )
    def post(self, request: Request) -> Response:
        serializer = SignedEnvelopeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            return Response(apply_license_control(serializer.validated_data["token"]))
        except LicensingError as exc:
            raise ValidationError({"license": str(exc)}) from exc


class SupportChallengeView(PublicLicenseView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "license_support"

    @extend_schema(
        operation_id="license_create_support_challenge",
        tags=["License"],
        request=SupportChallengeSerializer,
        responses=serializers.DictField(),
    )
    def post(self, request: Request) -> Response:
        serializer = SupportChallengeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            return Response(
                create_support_challenge(
                    license_id=str(serializer.validated_data["license_id"]),
                    source_device_fingerprint=serializer.validated_data[
                        "source_device_fingerprint"
                    ],
                )
            )
        except LicensingError as exc:
            raise ValidationError({"support": str(exc)}) from exc


class SupportResponseView(PublicLicenseView):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "license_support"

    @extend_schema(
        operation_id="license_apply_support_response",
        tags=["License"],
        request=SupportResponseSerializer,
        responses=serializers.DictField(),
    )
    def post(self, request: Request) -> Response:
        serializer = SupportResponseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            return Response(apply_support_response(serializer.validated_data["response"]))
        except LicensingError as exc:
            raise ValidationError({"support": str(exc)}) from exc


urlpatterns = [
    path("status/", LicenseStatusView.as_view(), name="license-status"),
    path("activation-request/", ActivationRequestView.as_view(), name="license-activation-request"),
    path("activate/", LicenseActivateView.as_view(), name="license-activate"),
    path("controls/apply/", LicenseControlView.as_view(), name="license-control-apply"),
    path("support/challenges/", SupportChallengeView.as_view(), name="license-support-challenge"),
    path("support/responses/", SupportResponseView.as_view(), name="license-support-response"),
]
