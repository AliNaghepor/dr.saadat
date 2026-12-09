"""One-time licensed installation setup; never an account-recovery endpoint."""

import hmac
import os

from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.authentication import BaseAuthentication, SessionAuthentication
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.clinic.license_views import _activation_key
from dr_saadat.apps.clinic.models import ClinicProfile, Installation
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.identity.api.management_serializers import StrictSerializer
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role

User = get_user_model()


class SetupStatusSerializer(serializers.Serializer):
    state = serializers.ChoiceField(choices=("pending", "login", "recovery_required"))


class InitialSetupSerializer(StrictSerializer):
    clinic_name = serializers.CharField(max_length=200)
    responsible_doctor_name = serializers.CharField(max_length=200)
    address = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    phone_number = serializers.CharField(max_length=32, allow_blank=True, required=False)
    username = serializers.CharField(max_length=150, validators=[UnicodeUsernameValidator()])
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    password = serializers.CharField(
        min_length=8, max_length=128, trim_whitespace=False, write_only=True
    )


def _setup_state(installation: Installation | None) -> str:
    if installation is None:
        return "recovery_required"
    has_users = User.objects.exists()
    if installation.setup_state == "pending":
        if has_users or Role.objects.filter(code="manager", is_active=False).exists():
            return "recovery_required"
        if ClinicProfile.objects.filter(installation=installation).exists():
            return "pending"
        return "recovery_required"
    return "login" if has_users else "recovery_required"


def _require_setup_authority(request: Request) -> None:
    try:
        expected = _activation_key(os.environ.get("DR_INITIAL_SETUP_TOKEN", ""))
        supplied = _activation_key(request.headers.get("X-DR-Setup-Token", ""))
    except ValueError as exc:
        raise PermissionDenied("Initial setup authorization required.") from exc
    if not hmac.compare_digest(expected, supplied):
        raise PermissionDenied("Initial setup authorization required.")


class SetupStatusView(APIView):
    # The production license middleware runs before these views.
    authentication_classes: list[type[BaseAuthentication]] = []
    permission_classes = [AllowAny]

    @extend_schema(responses=SetupStatusSerializer)
    def get(self, request: Request) -> Response:
        return Response(
            {"state": _setup_state(Installation.objects.first())},
            headers={"Cache-Control": "no-store"},
        )


class InitialSetupView(APIView):
    authentication_classes: list[type[BaseAuthentication]] = []
    permission_classes = [AllowAny]

    @extend_schema(request=InitialSetupSerializer, responses={201: None})
    def post(self, request: Request) -> Response:
        SessionAuthentication().enforce_csrf(request)
        _require_setup_authority(request)
        serializer = InitialSetupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        try:
            with transaction.atomic():
                installation = Installation.objects.select_for_update().first()
                if installation is None or _setup_state(installation) != "pending":
                    raise Conflict("Initial setup is not available.")
                clinic = ClinicProfile.objects.select_for_update().get(installation=installation)
                user = User(
                    username=values["username"],
                    first_name=values["first_name"],
                    last_name=values["last_name"],
                    is_active=True,
                    is_staff=False,
                    is_superuser=False,
                )
                password_validation.validate_password(values["password"], user=user)
                user.full_clean(exclude=["password"])
                user.set_password(values["password"])
                user.save()
                profile = IdentityProfile.objects.create(user=user)
                # Finance migrations seed the manager role before first-run setup.
                role, _ = Role.objects.get_or_create(
                    code="manager", defaults={"name": "مدیر مطب"}
                )
                # Clinic manager is not a Django superuser or machine administrator.
                role.permissions.set(PermissionCode.objects.filter(is_active=True))
                profile.roles.add(role)

                clinic.name = values["clinic_name"]
                clinic.responsible_doctor_name = values["responsible_doctor_name"]
                clinic.address = values.get("address", "")
                clinic.phone_number = values.get("phone_number", "")
                clinic.full_clean()
                clinic.save()
                installation.setup_state = "complete"
                installation.save(update_fields=["setup_state"])
                record_event(
                    actor=user,
                    action="clinic.initial_setup.completed",
                    module="clinic",
                    object_type="installation",
                    object_id=str(installation.installation_id),
                    request=request._request,
                )
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                exc.message_dict if hasattr(exc, "message_dict") else {"password": exc.messages}
            ) from exc
        except IntegrityError as exc:
            raise Conflict("Initial setup conflicts with existing data.") from exc
        return Response(status=201, headers={"Cache-Control": "no-store"})
