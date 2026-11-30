"""Permission-protected Jalali conversion and official-holiday endpoints."""

from datetime import date, timedelta
from typing import Any

from django.db import transaction
from django.http import Http404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.calendar.application.packages import (
    CalendarPackageError,
    install_calendar_package,
)
from dr_saadat.apps.calendar.models import (
    ActiveIranCalendarPackage,
    IranCalendarHoliday,
    IranCalendarPackage,
)
from dr_saadat.apps.core.domain.jalali import (
    format_jalali_date,
    jalali_to_gregorian,
    normalize_date_digits,
    parse_jalali_date,
)


class HasCalendarPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permission", "")
        return bool(required) and request.user.has_perm(required)


def _active_package() -> ActiveIranCalendarPackage | None:
    return (
        ActiveIranCalendarPackage.objects.select_related("package")
        .filter(pk=1)
        .first()
    )


def _package_data(package: Any) -> dict[str, Any]:
    return {
        "id": package.pk,
        "version": package.version,
        "release_sequence": package.release_sequence,
        "source": package.source,
        "source_url": package.source_url,
        "valid_from": package.valid_from.isoformat(),
        "valid_until": package.valid_until.isoformat(),
        "content_sha256": package.content_sha256,
        "signing_key_id": package.signing_key_id,
        "installed_at": package.installed_at,
    }


class CalendarConvertView(APIView):
    permission_classes = [IsAuthenticated, HasCalendarPermission]
    required_permission = "calendar.read"

    @extend_schema(operation_id="calendar_convert_date")
    def get(self, request: Request) -> Response:
        if set(request.query_params) != {"date", "calendar"}:
            raise ValidationError({"query": "Provide exactly date and calendar parameters."})
        raw_date = request.query_params["date"]
        calendar_type = request.query_params["calendar"]
        try:
            if calendar_type == "jalali":
                canonical = parse_jalali_date(raw_date)
            elif calendar_type == "gregorian":
                normalized = normalize_date_digits(raw_date.strip())
                if len(normalized) != 10:
                    raise ValueError
                canonical = date.fromisoformat(normalized)
                if canonical.isoformat() != normalized:
                    raise ValueError
            else:
                raise ValidationError({"calendar": "Use jalali or gregorian."})
            jalali = format_jalali_date(canonical)
        except ValueError as exc:
            raise ValidationError(
                {"date": "Enter a valid date for the selected calendar."}
            ) from exc
        return Response(
            {
                "gregorian": canonical.isoformat(),
                "jalali": jalali,
                "weekday": canonical.weekday(),
            }
        )


class CalendarHolidayListView(APIView):
    permission_classes = [IsAuthenticated, HasCalendarPermission]
    required_permission = "calendar.read"

    @extend_schema(operation_id="calendar_holidays_list")
    def get(self, request: Request) -> Response:
        query_keys = set(request.query_params)
        if "year" not in query_keys or not query_keys <= {"year", "version"}:
            raise ValidationError({"query": "Provide year and optional package version only."})
        year_text = normalize_date_digits(request.query_params["year"].strip())
        if not year_text.isdecimal() or len(year_text) != 4:
            raise ValidationError({"year": "Enter a four-digit Jalali year."})
        year = int(year_text)
        try:
            start = jalali_to_gregorian(year, 1, 1)
            end = jalali_to_gregorian(year + 1, 1, 1)
        except ValueError as exc:
            raise ValidationError(
                {"year": "Jalali year is outside the supported range."}
            ) from exc
        if "version" in request.query_params:
            version = request.query_params["version"].strip()
            if not version:
                raise ValidationError({"version": "Package version cannot be blank."})
            package = IranCalendarPackage.objects.filter(version=version).first()
            if package is None:
                raise Http404("The requested calendar package does not exist.")
        else:
            active = _active_package()
            if active is None:
                raise Http404("No signed Iranian calendar package is installed.")
            package = active.package
        if start < package.valid_from or end - timedelta(days=1) > package.valid_until:
            raise ValidationError({"year": "The active package does not cover this Jalali year."})
        holidays = IranCalendarHoliday.objects.filter(
            package=package, date__gte=start, date__lt=end
        )
        return Response(
            {
                "calendar_year": year,
                "package": _package_data(package),
                "results": [
                    {
                        "date": item.date.isoformat(),
                        "jalali_date": format_jalali_date(item.date),
                        "title": item.title,
                        "kind": item.kind,
                    }
                    for item in holidays
                ],
            }
        )


class CalendarPackageStatusView(APIView):
    permission_classes = [IsAuthenticated, HasCalendarPermission]
    required_permission = "calendar.read"

    @extend_schema(operation_id="calendar_active_package")
    def get(self, request: Request) -> Response:
        active = _active_package()
        if active is None:
            raise Http404("No signed Iranian calendar package is installed.")
        return Response(_package_data(active.package))


class CalendarPackageInstallView(APIView):
    permission_classes = [IsAuthenticated, HasCalendarPermission]
    required_permission = "calendar.manage"

    @extend_schema(
        operation_id="calendar_install_package",
        request=OpenApiTypes.OBJECT,
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        active_before = _active_package()
        before_data = _package_data(active_before.package) if active_before else None
        try:
            package = install_calendar_package(document=request.data, actor=request.user)
        except CalendarPackageError as exc:
            raise ValidationError({"package": str(exc)}) from exc
        record_event(
            actor=request.user,
            action="calendar.package.installed",
            module="calendar",
            object_type="iran_calendar_package",
            object_id=str(package.pk),
            before_data=before_data,
            after_data={
                "version": package.version,
                "release_sequence": package.release_sequence,
                "source": package.source,
                "content_sha256": package.content_sha256,
                "signing_key_id": package.signing_key_id,
                "valid_from": package.valid_from.isoformat(),
                "valid_until": package.valid_until.isoformat(),
            },
            request=request._request,
        )
        return Response(_package_data(package), status=201)
