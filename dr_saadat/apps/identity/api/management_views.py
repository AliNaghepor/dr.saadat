"""Permission-checked user and role administration endpoints."""

from typing import Any

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection, transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.identity.api.management_serializers import (
    PasswordResetSerializer,
    PermissionCatalogItemSerializer,
    RoleAdminPageSerializer,
    RoleAdminSerializer,
    RoleAssignmentSerializer,
    RoleCreateSerializer,
    RoleUpdateSerializer,
    UserAdminPageSerializer,
    UserAdminSerializer,
    UserCreateSerializer,
    UserUpdateSerializer,
)
from dr_saadat.apps.identity.application_reception import (
    RECEPTION_DENIED,
    RECEPTION_ROLE_CODES,
    is_reception,
)
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role

User = get_user_model()


class HasClinicPermission(BasePermission):
    """Require one stable clinic permission code on the authenticated account."""

    def has_permission(self, request: Request, view: APIView) -> bool:
        code = getattr(view, "required_permission", None)
        return bool(code and request.user.has_perm(code))


def _lock_administration(request: Request, view: APIView) -> None:
    # Serialize changes to the role graph, including cross-account lock/reset races.
    # Re-authorize after waiting, without the session's cached profile/permissions.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(1935764836, 1)")
    if request.user.pk is None:
        raise PermissionDenied()
    actor = User.objects.select_related("identity_profile").get(pk=request.user.pk)
    profile = getattr(actor, "identity_profile", None)
    if (
        not actor.is_active
        or actor.password != request.user.password
        or (profile and (profile.is_locked or profile.must_change_password))
        or not actor.has_perm(getattr(view, "required_permission", ""))
    ):
        raise PermissionDenied(
            "دسترسی شما تغییر کرده است. دوباره وارد شوید.",
            code="administration_access_changed",
        )
    request.user = actor


def _protect_manager(user: Any) -> None:
    managers = IdentityProfile.objects.filter(
        user__is_active=True,
        is_locked=False,
        roles__code="manager",
        roles__is_active=True,
    )
    if managers.filter(user=user).exists() and not managers.exclude(user=user).exists():
        raise PermissionDenied("حداقل یک مدیر فعال باید باقی بماند.", code="last_manager")


def _user_payload(user: Any) -> dict[str, Any]:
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
        "id": user.pk,
        "username": user.get_username(),
        "first_name": user.first_name,
        "last_name": user.last_name,
        "is_active": user.is_active,
        "is_locked": bool(profile and profile.is_locked),
        "must_change_password": bool(profile and profile.must_change_password),
        "account_status": (
            profile.account_status if profile else ("active" if user.is_active else "inactive")
        ),
        "date_joined": user.date_joined,
        "last_login": user.last_login,
        "roles": roles,
    }


def _get_managed_user(user_id: int, *, for_update: bool = False) -> Any:
    try:
        users = User.objects.select_related("identity_profile")
        if for_update:
            # Lock the user before its profile, matching password changes.
            users = users.select_for_update(of=("self",))
        return users.get(pk=user_id)
    except User.DoesNotExist as exc:
        raise Http404 from exc


def _effective_clinic_permissions(user: Any) -> set[str]:
    if user.is_superuser:
        return set(PermissionCode.objects.filter(is_active=True).values_list("code", flat=True))
    try:
        profile = user.identity_profile
    except IdentityProfile.DoesNotExist:
        return set()
    return set(
        PermissionCode.objects.filter(
            is_active=True,
            roles__profiles=profile,
            roles__is_active=True,
        ).values_list("code", flat=True)
    )


def _ensure_permission_delegation(user: Any, requested_codes: set[str]) -> None:
    if user.is_superuser:
        return
    effective = _effective_clinic_permissions(user)
    if is_reception(user):
        effective -= RECEPTION_DENIED
    if not requested_codes.issubset(effective):
        raise PermissionDenied(
            "نمی‌توانید دسترسی‌ای را واگذار کنید که خودتان ندارید.", code="delegation_scope"
        )


def _ensure_manageable_target(actor: Any, target: Any) -> None:
    if actor.is_superuser:
        return
    if target.is_superuser or target.is_staff:
        raise PermissionDenied("مدیریت حساب سیستمی از داخل مطب مجاز نیست.", code="system_account")
    # Resetting a privileged user's password is equivalent to acquiring that
    # user's permissions. Apply the same boundary to other account mutations.
    if not _effective_clinic_permissions(target).issubset(_effective_clinic_permissions(actor)):
        raise PermissionDenied(
            "مدیریت حساب دارای دسترسی بالاتر از حساب شما مجاز نیست.", code="target_scope"
        )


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

    @extend_schema(
        operation_id="identity_admin_users_list",
        tags=["Identity administration"],
        responses=UserAdminPageSerializer,
    )
    def get(self, request: Request) -> Response:
        queryset = User.objects.prefetch_related("identity_profile__roles").order_by(
            "username", "pk"
        )
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self) or []
        return paginator.get_paginated_response([_user_payload(user) for user in page])

    @extend_schema(
        operation_id="identity_admin_users_create",
        tags=["Identity administration"],
        request=UserCreateSerializer,
        responses={201: UserAdminSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        _lock_administration(request, self)
        serializer = UserCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        raw_password = values.pop("password")
        user = User.objects.create_user(**values)
        IdentityProfile.objects.create(user=user, must_change_password=True)
        _set_password(user, raw_password)
        record_event(
            actor=request.user,
            action="identity.user.created",
            module="identity",
            object_type="user",
            object_id=str(user.pk),
            after_data={"username": user.get_username(), "is_active": user.is_active},
            request=request._request,
        )
        return Response(_user_payload(user), status=201)


class UserDetailView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "users.manage"

    @extend_schema(
        operation_id="identity_admin_user_detail",
        tags=["Identity administration"],
        responses=UserAdminSerializer,
    )
    def get(self, request: Request, user_id: int) -> Response:
        return Response(_user_payload(_get_managed_user(user_id)))

    @extend_schema(
        operation_id="identity_admin_user_update",
        tags=["Identity administration"],
        request=UserUpdateSerializer,
        responses=UserAdminSerializer,
    )
    @transaction.atomic
    def patch(self, request: Request, user_id: int) -> Response:
        _lock_administration(request, self)
        user = _get_managed_user(user_id, for_update=True)
        _ensure_manageable_target(request.user, user)
        before_data = {"first_name": user.first_name, "last_name": user.last_name}
        serializer = UserUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        for field, value in serializer.validated_data.items():
            setattr(user, field, value)
        if serializer.validated_data:
            user.save(update_fields=list(serializer.validated_data))
            record_event(
                actor=request.user,
                action="identity.user.updated",
                module="identity",
                object_type="user",
                object_id=str(user.pk),
                before_data=before_data,
                after_data={"first_name": user.first_name, "last_name": user.last_name},
                request=request._request,
            )
        return Response(_user_payload(user))


class UserRoleAssignmentView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "roles.manage"

    @extend_schema(
        operation_id="identity_admin_user_roles_replace",
        tags=["Identity administration"],
        request=RoleAssignmentSerializer,
        responses=UserAdminSerializer,
    )
    @transaction.atomic
    def put(self, request: Request, user_id: int) -> Response:
        _lock_administration(request, self)
        user = _get_managed_user(user_id, for_update=True)
        _ensure_manageable_target(request.user, user)
        if user.pk == request.user.pk and not request.user.is_superuser:
            raise PermissionDenied("تغییر نقش حساب خودتان مجاز نیست.", code="own_roles")
        if user.is_superuser:
            raise serializers.ValidationError("مجوزهای حساب سیستمی از این بخش قابل تغییر نیست.")
        serializer = RoleAssignmentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile, _ = IdentityProfile.objects.select_for_update().get_or_create(user=user)
        roles = Role.objects.filter(
            pk__in=serializer.validated_data["role_ids"],
            is_active=True,
        )
        requested_codes = set(
            PermissionCode.objects.filter(
                roles__in=roles,
                is_active=True,
            ).values_list("code", flat=True)
        )
        _ensure_permission_delegation(request.user, requested_codes)
        before_roles = list(profile.roles.order_by("code").values_list("code", flat=True))
        if (
            roles.filter(code="manager").exists()
            and roles.filter(code__in=RECEPTION_ROLE_CODES).exists()
        ):
            raise serializers.ValidationError(
                {"role_ids": "نقش مدیر و منشی نباید هم‌زمان به یک حساب واگذار شوند."}
            )
        if not roles.filter(code="manager").exists():
            _protect_manager(user)
        profile.roles.set(roles)
        record_event(
            actor=request.user,
            action="identity.user.roles_changed",
            module="identity",
            object_type="user",
            object_id=str(user.pk),
            before_data={"roles": before_roles},
            after_data={"roles": list(roles.order_by("code").values_list("code", flat=True))},
            request=request._request,
        )
        user.refresh_from_db()
        return Response(_user_payload(user))


class UserPasswordResetView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "users.manage"

    @extend_schema(
        operation_id="identity_admin_user_password_reset",
        tags=["Identity administration"],
        request=PasswordResetSerializer,
        responses={204: None},
    )
    @transaction.atomic
    def post(self, request: Request, user_id: int) -> Response:
        _lock_administration(request, self)
        user = _get_managed_user(user_id, for_update=True)
        _ensure_manageable_target(request.user, user)
        if user.pk == request.user.pk:
            raise PermissionDenied(
                "برای حساب خود از تغییر رمز عبور استفاده کنید.", code="own_password_reset"
            )
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _set_password(user, serializer.validated_data["password"])
        profile, _ = IdentityProfile.objects.select_for_update().get_or_create(user=user)
        profile.must_change_password = True
        profile.save(update_fields=["must_change_password"])
        record_event(
            actor=request.user,
            action="identity.user.password_reset",
            module="identity",
            object_type="user",
            object_id=str(user.pk),
            after_data={"password_reset": True},
            request=request._request,
        )
        return Response(status=204)


class UserStatusView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "users.manage"

    @extend_schema(
        operation_id="identity_admin_user_status",
        tags=["Identity administration"],
        request=None,
        responses=UserAdminSerializer,
    )
    @transaction.atomic
    def post(self, request: Request, user_id: int, action: str) -> Response:
        _lock_administration(request, self)
        user = _get_managed_user(user_id, for_update=True)
        _ensure_manageable_target(request.user, user)
        if user.pk == request.user.pk:
            raise serializers.ValidationError("تغییر وضعیت حساب خودتان مجاز نیست.")
        if user.is_superuser:
            raise serializers.ValidationError("تغییر حساب سیستمی مجاز نیست.")
        try:
            profile = IdentityProfile.objects.select_for_update().get(user=user)
        except IdentityProfile.DoesNotExist as exc:
            raise serializers.ValidationError("پروفایل کاربر در مطب یافت نشد.") from exc
        if action in {"lock", "deactivate"}:
            _protect_manager(user)
        before_status = profile.account_status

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
        profile.refresh_from_db()
        record_event(
            actor=request.user,
            action=f"identity.user.{action}",
            module="identity",
            object_type="user",
            object_id=str(user.pk),
            before_data={"account_status": before_status},
            after_data={"account_status": profile.account_status},
            request=request._request,
        )
        return Response(_user_payload(user))


class RoleListCreateView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "roles.manage"

    @extend_schema(
        operation_id="identity_admin_roles_list",
        tags=["Identity administration"],
        responses=RoleAdminPageSerializer,
    )
    def get(self, request: Request) -> Response:
        queryset = Role.objects.prefetch_related("permissions").order_by("code", "pk")
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(queryset, request, view=self) or []
        data = [
            {
                "id": role.pk,
                "code": role.code,
                "name": role.name,
                "is_active": role.is_active,
                "permissions": list(
                    role.permissions.filter(is_active=True)
                    .order_by("code")
                    .values_list("code", flat=True)
                ),
            }
            for role in page
        ]
        return paginator.get_paginated_response(data)

    @extend_schema(
        operation_id="identity_admin_roles_create",
        tags=["Identity administration"],
        request=RoleCreateSerializer,
        responses={201: RoleAdminSerializer},
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        _lock_administration(request, self)
        serializer = RoleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        permission_ids = values.pop("permission_ids", [])
        requested_codes = set(
            PermissionCode.objects.filter(
                pk__in=permission_ids,
                is_active=True,
            ).values_list("code", flat=True)
        )
        _ensure_permission_delegation(request.user, requested_codes)
        role = Role.objects.create(**values)
        role.permissions.set(permission_ids)
        record_event(
            actor=request.user,
            action="identity.role.created",
            module="identity",
            object_type="role",
            object_id=str(role.pk),
            after_data={"code": role.code, "permissions": sorted(requested_codes)},
            request=request._request,
        )
        return Response(self._payload(role), status=201)

    @staticmethod
    def _payload(role: Role) -> dict[str, Any]:
        return {
            "id": role.pk,
            "code": role.code,
            "name": role.name,
            "is_active": role.is_active,
            "permissions": list(
                role.permissions.filter(is_active=True)
                .order_by("code")
                .values_list("code", flat=True)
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

    @extend_schema(
        operation_id="identity_admin_role_detail",
        tags=["Identity administration"],
        responses=RoleAdminSerializer,
    )
    def get(self, request: Request, role_id: int) -> Response:
        return Response(RoleListCreateView._payload(self._get_role(role_id)))

    @extend_schema(
        operation_id="identity_admin_role_update",
        tags=["Identity administration"],
        request=RoleUpdateSerializer,
        responses=RoleAdminSerializer,
    )
    @transaction.atomic
    def patch(self, request: Request, role_id: int) -> Response:
        _lock_administration(request, self)
        role = self._get_role(role_id)
        if role.code == "manager":
            raise PermissionDenied(
                "نقش پایه مدیر مطب قابل تغییر نیست.", code="protected_manager_role"
            )
        if not request.user.is_superuser:
            existing_codes = set(
                role.permissions.filter(is_active=True).values_list("code", flat=True)
            )
            _ensure_permission_delegation(request.user, existing_codes)
            if (
                request.user.pk is not None
                and role.profiles.filter(user_id=request.user.pk).exists()
            ):
                if "permission_ids" in request.data or "is_active" in request.data:
                    raise PermissionDenied(
                        "تغییر دسترسی نقش متصل به حساب خودتان مجاز نیست.", code="own_role_policy"
                    )
        before_data = {
            "name": role.name,
            "is_active": role.is_active,
            "permissions": list(role.permissions.order_by("code").values_list("code", flat=True)),
        }
        serializer = RoleUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        values = dict(serializer.validated_data)
        permission_ids = values.pop("permission_ids", None)
        will_be_active = values.get("is_active", role.is_active)
        # Reception membership is a restrictive boundary, not just a grant.
        # Disabling the role could expose permissions from other assigned roles.
        if role.code in RECEPTION_ROLE_CODES and will_be_active != role.is_active:
            if not will_be_active and role.profiles.exists():
                raise PermissionDenied(
                    "ابتدا انتساب نقش منشی را به‌صورت صریح تغییر دهید.",
                    code="reception_role_assigned",
                )
            if (
                will_be_active
                and IdentityProfile.objects.filter(
                    pk__in=role.profiles.values("pk"),
                    roles__code="manager",
                    roles__is_active=True,
                ).exists()
            ):
                raise PermissionDenied(
                    "فعال‌سازی نقش منشی برای حساب مدیر مجاز نیست.",
                    code="conflicting_manager_role",
                )
        if permission_ids is not None or (will_be_active and not role.is_active):
            effective_permission_ids = (
                permission_ids
                if permission_ids is not None
                else role.permissions.values_list("pk", flat=True)
            )
            requested_codes = set(
                PermissionCode.objects.filter(
                    pk__in=effective_permission_ids,
                    is_active=True,
                ).values_list("code", flat=True)
            )
            _ensure_permission_delegation(request.user, requested_codes)

        for field, value in values.items():
            setattr(role, field, value)
        if values:
            role.save(update_fields=list(values))
        if permission_ids is not None:
            role.permissions.set(permission_ids)
        record_event(
            actor=request.user,
            action="identity.role.updated",
            module="identity",
            object_type="role",
            object_id=str(role.pk),
            before_data=before_data,
            after_data=RoleListCreateView._payload(role),
            request=request._request,
        )
        return Response(RoleListCreateView._payload(role))


class PermissionCatalogView(APIView):
    permission_classes = [IsAuthenticated, HasClinicPermission]
    required_permission = "roles.manage"

    @extend_schema(
        operation_id="identity_admin_permission_catalog",
        tags=["Identity administration"],
        responses=PermissionCatalogItemSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        permissions = PermissionCode.objects.filter(is_active=True).order_by("code")
        return Response(
            [
                {"id": item.pk, "code": item.code, "description": item.description}
                for item in permissions
            ]
        )
