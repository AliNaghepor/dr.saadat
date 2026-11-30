from django.urls import path

from dr_saadat.apps.calendar.api.views import (
    CalendarConvertView,
    CalendarHolidayListView,
    CalendarPackageInstallView,
    CalendarPackageStatusView,
)

urlpatterns = [
    path("convert/", CalendarConvertView.as_view(), name="calendar-convert"),
    path("holidays/", CalendarHolidayListView.as_view(), name="calendar-holidays"),
    path("package/", CalendarPackageStatusView.as_view(), name="calendar-package"),
    path(
        "admin/packages/",
        CalendarPackageInstallView.as_view(),
        name="calendar-package-install",
    ),
]
