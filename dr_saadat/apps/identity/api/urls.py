"""Versioned URL routes for identity APIs."""

from django.urls import path

from dr_saadat.apps.identity.api.preferences import PreferencesView
from dr_saadat.apps.identity.api.views import (
    CSRFTokenView,
    CurrentPermissionsView,
    CurrentUserView,
    LoginView,
    LogoutView,
    PasswordChangeView,
)

urlpatterns = [
    path("preferences/", PreferencesView.as_view(), name="identity-preferences"),
    path("csrf/", CSRFTokenView.as_view(), name="identity-csrf"),
    path("login/", LoginView.as_view(), name="identity-login"),
    path("password/change/", PasswordChangeView.as_view(), name="identity-password-change"),
    path("logout/", LogoutView.as_view(), name="identity-logout"),
    path("me/", CurrentUserView.as_view(), name="identity-current-user"),
    path("permissions/", CurrentPermissionsView.as_view(), name="identity-current-permissions"),
]
