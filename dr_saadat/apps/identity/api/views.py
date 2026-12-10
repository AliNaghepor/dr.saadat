"""Session-based authentication endpoints for clinic users."""

from typing import Any

from django.contrib.auth import (
    authenticate,
    login,
    logout,
    password_validation,
    update_session_auth_hash,
)
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import ensure_csrf_cookie
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.authentication import BaseAuthentication, SessionAuthentication
from rest_framework.exceptions import AuthenticationFailed, Throttled
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.identity.api.serializers import (
    AuthenticatedUserSerializer,
    CSRFTokenResponseSerializer,
    LoginRequestSerializer,
    LoginResponseSerializer,
    PasswordChangeRequestSerializer,
    PermissionsResponseSerializer,
)
from dr_saadat.apps.identity.infrastructure.login_throttle import (
    clear_login_throttle,
    get_login_throttle_wait,
    record_login_failure,
)
from dr_saadat.apps.identity.application_reception import RECEPTION_DENIED, is_reception
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode


def _user_permissions(user: Any) -> list[str]:
    """Return active clinic permission codes effective for this account."""
    active_codes = PermissionCode.objects.filter(is_active=True)
    if user.is_superuser:
        return list(active_codes.order_by("code").values_list("code", flat=True))

    try:
        profile = user.identity_profile
    except IdentityProfile.DoesNotExist:
        return []

    codes = PermissionCode.objects.filter(
        is_active=True,
        roles__profiles=profile,
        roles__is_active=True,
    )
    if is_reception(user):
        codes = codes.exclude(code__in=RECEPTION_DENIED)
    return list(codes.order_by("code").values_list("code", flat=True).distinct())


def _user_payload(user: Any) -> dict[str, object]:
    """Build the deliberately limited public representation of an authenticated user."""
    try:
        profile = user.identity_profile
    except IdentityProfile.DoesNotExist:
        profile = None

    roles = (
        list(profile.roles.filter(is_active=True).order_by("code").values_list("code", flat=True))
        if profile is not None
        else []
    )
    return {
        "username": user.get_username(),
        "is_superuser": bool(user.is_superuser),
        "account_status": profile.account_status if profile is not None else "active",
        "must_change_password": bool(profile and profile.must_change_password),
        "roles": roles,
        "permissions": _user_permissions(user),
    }


@method_decorator(ensure_csrf_cookie, name="dispatch")
class CSRFTokenView(APIView):
    """Issue a CSRF cookie and return its masked token for browser clients."""

    authentication_classes: list[type[BaseAuthentication]] = []
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="identity_csrf_token",
        tags=["Identity"],
        summary="Obtain a CSRF token before login",
        responses={200: CSRFTokenResponseSerializer},
    )
    def get(self, request: Request) -> Response:
        return Response({"csrf_token": get_token(request._request)})


class LoginView(APIView):
    """Authenticate credentials and establish a rotated Django session."""

    authentication_classes: list[type[BaseAuthentication]] = []
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="identity_login",
        tags=["Identity"],
        summary="Sign in with a clinic username and password",
        request=LoginRequestSerializer,
        responses={200: LoginResponseSerializer, 400: None, 401: None, 429: None},
    )
    def post(self, request: Request) -> Response:
        SessionAuthentication().enforce_csrf(request)
        serializer = LoginRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        username = serializer.validated_data["username"]
        wait = get_login_throttle_wait(request._request, username)
        if wait is not None:
            raise Throttled(wait=wait)

        user = authenticate(
            request=request._request,
            username=username,
            password=serializer.validated_data["password"],
        )
        if user is None:
            newly_locked = record_login_failure(request._request, username)
            record_event(
                action="identity.login.failed",
                module="identity",
                outcome="failure",
                description="Credential authentication failed.",
                request=request._request,
            )
            if newly_locked:
                record_event(
                    action="identity.login.throttled",
                    module="identity",
                    outcome="failure",
                    description="Login attempt rate limit reached.",
                    request=request._request,
                )
            raise AuthenticationFailed("Invalid username or password.")

        clear_login_throttle(request._request, username)
        login(request._request, user)
        record_event(
            actor=user,
            action="identity.login.succeeded",
            module="identity",
            object_type="user",
            object_id=str(user.pk),
            after_data={"username": user.get_username()},
            request=request._request,
        )
        return Response({"user": _user_payload(user), "csrf_token": get_token(request._request)})


class PasswordChangeView(APIView):
    """Require the current password and clear the first-login restriction."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="identity_password_change",
        tags=["Identity"],
        summary="Change the authenticated user's password",
        request=PasswordChangeRequestSerializer,
        responses={204: None, 400: None},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = PasswordChangeRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if request.user.pk is None:
            raise AuthenticationFailed()
        user = User.objects.select_for_update().get(pk=request.user.pk)
        profile = IdentityProfile.objects.select_for_update().filter(user=user).first()
        if (
            not user.is_active
            or user.password != request.user.password
            or (profile is not None and profile.is_locked)
        ):
            raise AuthenticationFailed()
        current_password = serializer.validated_data["current_password"]
        new_password = serializer.validated_data["new_password"]

        if not user.check_password(current_password):
            raise serializers.ValidationError(
                {"current_password": ["رمز فعلی صحیح نیست."]}
            )
        if user.check_password(new_password):
            raise serializers.ValidationError(
                {"new_password": ["رمز جدید باید با رمز فعلی متفاوت باشد."]}
            )

        try:
            password_validation.validate_password(new_password, user=user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": list(exc.messages)}) from exc

        user.set_password(new_password)
        user.save(update_fields=["password"])
        if profile is not None and profile.must_change_password:
            profile.must_change_password = False
            profile.save(update_fields=["must_change_password"])
        update_session_auth_hash(request._request, user)
        record_event(
            actor=user,
            action="identity.password.changed",
            module="identity",
            object_type="user",
            object_id=str(user.pk),
            after_data={"must_change_password": False},
            request=request._request,
        )
        return Response(status=204)


class LogoutView(APIView):
    """Invalidate the current server-side session."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="identity_logout",
        tags=["Identity"],
        summary="Sign out and invalidate the current session",
        request=None,
        responses={204: None},
    )
    def post(self, request: Request) -> Response:
        record_event(
            actor=request.user,
            action="identity.logout",
            module="identity",
            object_type="user",
            object_id=str(request.user.pk),
            request=request._request,
        )
        logout(request._request)
        return Response(status=204)


class CurrentUserView(APIView):
    """Return the authenticated user's safe identity and effective permissions."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="identity_current_user",
        tags=["Identity"],
        summary="Get the current authenticated user",
        responses={200: AuthenticatedUserSerializer},
    )
    def get(self, request: Request) -> Response:
        return Response(_user_payload(request.user))


class CurrentPermissionsView(APIView):
    """Return the current user's active clinic permission codes."""

    permission_classes = [IsAuthenticated]

    @extend_schema(
        operation_id="identity_current_permissions",
        tags=["Identity"],
        summary="Get effective clinic permission codes",
        responses={200: PermissionsResponseSerializer},
    )
    def get(self, request: Request) -> Response:
        return Response({"permissions": _user_permissions(request.user)})
