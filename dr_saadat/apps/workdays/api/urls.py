"""Versioned workday lifecycle API routes."""

from django.urls import path

from dr_saadat.apps.workdays.api.views import (
    WorkdayCloseView,
    WorkdayCurrentView,
    WorkdayDetailView,
    WorkdayReopenView,
)

urlpatterns = [
    path("current/", WorkdayCurrentView.as_view(), name="workday-current"),
    path("<str:business_date>/", WorkdayDetailView.as_view(), name="workday-detail"),
    path("close/", WorkdayCloseView.as_view(), name="workday-close"),
    path("reopen/", WorkdayReopenView.as_view(), name="workday-reopen"),
]
