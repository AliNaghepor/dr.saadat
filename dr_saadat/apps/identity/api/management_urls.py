"""Routes for clinic user and role administration."""

from django.urls import path

from dr_saadat.apps.identity.api.management_views import (
    PermissionCatalogView,
    RoleDetailView,
    RoleListCreateView,
    UserDetailView,
    UserListCreateView,
    UserPasswordResetView,
    UserRoleAssignmentView,
    UserStatusView,
)

urlpatterns = [
    path("users/", UserListCreateView.as_view(), name="identity-admin-users"),
    path("users/<int:user_id>/", UserDetailView.as_view(), name="identity-admin-user-detail"),
    path(
        "users/<int:user_id>/roles/",
        UserRoleAssignmentView.as_view(),
        name="identity-admin-user-roles",
    ),
    path(
        "users/<int:user_id>/password/",
        UserPasswordResetView.as_view(),
        name="identity-admin-user-password",
    ),
    path(
        "users/<int:user_id>/<str:action>/",
        UserStatusView.as_view(),
        name="identity-admin-user-status",
    ),
    path("roles/", RoleListCreateView.as_view(), name="identity-admin-roles"),
    path("roles/<int:role_id>/", RoleDetailView.as_view(), name="identity-admin-role-detail"),
    path("permissions/", PermissionCatalogView.as_view(), name="identity-admin-permissions"),
]
