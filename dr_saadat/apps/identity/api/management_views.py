"""Permission-checked user and role administration endpoints."""

from typing import Any

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.identity.api.management_serializers import (
    PasswordResetSerializer,
    RoleCreateSerializer,
    RoleAssignmentSerializer,
    RoleUpdateSerializer,
    UserCreateSerializer,
    UserUpdateSerializer,
)
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role

User = get_user_model()


class HasClinicPermission(BasePermission):
    """Require one stable clinic permission code on the authenticated account."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        code = getattr(view, "required_permission", None)
        return bool(code and request.user.has_perm(code))


class ManagementPagination(PageNumberPagination):
    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 50


def _user_payload(user: Any) -> dict[str, Any]:
    try:
        profile = user.identity_profile
    except IdentityProfile.DoesNotExist:
        profile = None
    roles = (
        list(profile.roles.order_by("code").values_list("code", flat=True))
        if profile is not None
        else []
    )
    return {
        "id": user.pk,
        "username": user.get_username(),
        "first_name": user.first_name,
        "last_name": user.last_name,
        "is_active": user.is_active,
        "is_locked": bool(profile and profile.is_locked),
        "account_status": profile.account_status if profile else "active",
        "date_joined": user.date_joined,
        "last_login": user.last_login,
        "roles": roles,
    }


def _get_managed_user(user_id: int) -> Any:
    try:
        return User.objects.select_related("identity_profile").get(pk=user_id)
    except User.DoesNotExist as exc:
        raise Http404 from exc


def _require_role_management(request: Request) -> None:
    if not request.user.has_perm("roles.manage"):
        raise PermissionDenied("Role-management permission is required to assign roles.")


def _set_password(user: Any, raw_password: str) -> None:
    try:
        password_validation.validate_password(raw_password, user=user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({"password": list(exc.messages)}) from exc
    user.set_password(raw_password)
    user.save(update_fields=["password"])


class UserListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "users.manage"

    @extend_schema(operation_id="identity_admin_users_list", tags=["Identity administration"])
    def get(self, request: Request) -> Response:
        queryset = User.objects.order_by("username", "pk")
        paginator = ManagementPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        return paginator.get_paginated_response([_user_payload(user) for user in page])

    @extend_schema(operation_id="identity_admin_users_create", tags=["Identity administration"])
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        raw_password = values.pop("password")
        user = User.objects.create_user(**values)
        IdentityProfile.objects.create(user=user)
        _set_password(user, raw_password)
        return Response(_user_payload(user), status=201)


class UserDetailView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "users.manage"

    @extend_schema(operation_id="identity_admin_user_detail", tags=["Identity administration"])
    def get(self, request: Request, user_id: int) -> Response:
        return Response(_user_payload(_get_managed_user(user_id)))

    @extend_schema(operation_id="identity_admin_user_update", tags=["Identity administration"])
    def patch(self, request: Request, user_id: int) -> Response:
        user = _get_managed_user(user_id)
        serializer = UserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(user, field, value)
        if serializer.validated_data:
            user.save(update_fields=list(serializer.validated_data))
        return Response(_user_payload(user))


class UserRoleAssignmentView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "roles.manage"

    @extend_schema(operation_id="identity_admin_user_roles_replace", tags=["Identity administration"])
    @transaction.atomic
    def put(self, request: Request, user_id: int) -> Response:
        user = _get_managed_user(user_id)
        if user.is_superuser:
            raise serializers.ValidationError("Superuser permissions are managed by Django.")
        serializer = RoleAssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile, _ = IdentityProfile.objects.select_for_update().get_or_create(user=user)
        roles = Role.objects.filter(
            pk__in=serializer.validated_data["role_ids"],
            is_active=True,
        )
        profile.roles.set(roles)
        return Response(_user_payload(user))


class UserPasswordResetView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "users.manage"

    @extend_schema(operation_id="identity_admin_user_password_reset", tags=["Identity administration"])
    def post(self, request: Request, user_id: int) -> Response:
        user = _get_managed_user(user_id)
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _set_password(user, serializer.validated_data["password"])
        return Response(status=204)


class UserStatusView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "users.manage"

    @extend_schema(operation_id="identity_admin_user_status", tags=["Identity administration"])
    @transaction.atomic
    def post(self, request: Request, user_id: int, action: str) -> Response:
        user = _get_managed_user(user_id)
        if user.pk == request.user.pk:
            raise serializers.ValidationError("You cannot change your own account status.")
        if user.is_superuser:
            raise serializers.ValidationError("A superuser account cannot be changed here.")
        try:
            profile = IdentityProfile.objects.select_for_update().get(user=user)
        except IdentityProfile.DoesNotExist as exc:
            raise serializers.ValidationError("The user has no clinic identity profile.") from exc

        if action == "lock":
            profile.lock_account()
        elif action == "unlock":
            profile.is_locked = False
            profile.save(update_fields=["is_locked", "locked_at"])
        elif action == "deactivate":
            profile.deactivate_account()
        elif action == "activate":
            profile.activate_account()
        else:
            raise Http404
        user.refresh_from_db()
        return Response(_user_payload(user))


class RoleListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "roles.manage"

    @extend_schema(operation_id="identity_admin_roles_list", tags=["Identity administration"])
    def get(self, request: Request) -> Response:
        queryset = Role.objects.prefetch_related("permissions").order_by("code", "pk")
        paginator = ManagementPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        data = [
            {
                "id": role.pk,
                "code": role.code,
                "name": role.name,
                "is_active": role.is_active,
                "permissions": list(
                    role.permissions.order_by("code").values_list("code", flat=True)
                ),
            }
            for role in page
        ]
        return paginator.get_paginated_response(data)

    @extend_schema(operation_id="identity_admin_roles_create", tags=["Identity administration"])
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = RoleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        permission_ids = values.pop("permission_ids", [])
        role = Role.objects.create(**values)
        role.permissions.set(permission_ids)
        return Response(self._payload(role), status=201)

    @staticmethod
    def _payload(role: Role) -> dict[str, Any]:
        return {
            "id": role.pk,
            "code": role.code,
            "name": role.name,
            "is_active": role.is_active,
            "permissions": list(
                role.permissions.order_by("code").values_list("code", flat=True)
            ),
        }


class RoleDetailView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "roles.manage"

    @staticmethod
    def _get_role(role_id: int) -> Role:
        try:
            return Role.objects.get(pk=role_id)
        except Role.DoesNotExist as exc:
            raise Http404 from exc

    @extend_schema(operation_id="identity_admin_role_detail", tags=["Identity administration"])
    def get(self, request: Request, role_id: int) -> Response:
        return Response(RoleListCreateView._payload(self._get_role(role_id)))

    @extend_schema(operation_id="identity_admin_role_update", tags=["Identity administration"])
    @transaction.atomic
    def patch(self, request: Request, role_id: int) -> Response:
        role = self._get_role(role_id)
        serializer = RoleUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        permission_ids = values.pop("permission_ids", None)
        for field, value in values.items():
            setattr(role, field, value)
        if values:
            role.save(update_fields=list(values))
        if permission_ids is not None:
            role.permissions.set(permission_ids)
        return Response(RoleListCreateView._payload(role))


class PermissionCatalogView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "roles.manage"

    @extend_schema(operation_id="identity_admin_permission_catalog", tags=["Identity administration"])
    def get(self, request: Request) -> Response:
        permissions = PermissionCode.objects.filter(is_active=True).order_by("code")
        return Response(
            [
                {"id": item.pk, "code": item.code, "description": item.description}
                for item in permissions
            ]
        )
