"""Permission-checked Persian calendar conversion and offline package APIs."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import date
from typing import Any

from django.db import transaction
from django.db.models import QuerySet
from drf_spectacular.utils import extend_schema, inline_serializer
from persiantools.jdatetime import JalaliDate
from rest_framework import serializers
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.appointments.api.calendar_serializers import (
    CalendarPackageReadSerializer,
    CalendarPackageUploadSerializer,
)
from dr_saadat.apps.appointments.application.calendar_packages import (
    CalendarPackageError,
    CalendarSigningConfigurationError,
    install_calendar_package,
)
from dr_saadat.apps.appointments.models import CalendarDay, CalendarPackage
from dr_saadat.apps.audit.application.record import record_event

DIGIT_TRANSLATION = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
DATE_PATTERN = re.compile(r"^([0-9]{4})([-/])([0-9]{1,2})\2([0-9]{1,2})$")
GREGORIAN_DATE_PATTERN = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


def _permission_actor(request: Request) -> Any:
    if not request.user.is_authenticated:
        raise PermissionDenied
    return request.user


class HasCalendarPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permission", "")
        return bool(required) and _permission_actor(request).has_perm(required)


class CalendarSigningUnavailable(APIException):
    status_code = 503
    default_detail = "Calendar package signing key is not configured."
    default_code = "calendar_signing_key_unconfigured"


class CalendarPermissionView(APIView):
    permission_classes = [IsAuthenticated, HasCalendarPermission]

    def get_permissions(self) -> Sequence[Any]:
        self.required_permission = (
            "appointments.calendar.read"
            if self.request.method in {"GET", "HEAD", "OPTIONS"}
            else "appointments.calendar.manage"
        )
        return super().get_permissions()


class CalendarDateConversionView(CalendarPermissionView):
    @extend_schema(
        operation_id="appointment_calendar_convert",
        responses=inline_serializer(
            name="AppointmentCalendarDateConversionResponse",
            fields={
                "jalali_date": serializers.CharField(),
                "gregorian_date": serializers.DateField(),
            },
        ),
    )
    def get(self, request: Request) -> Response:
        jalali_value = request.query_params.get("jalali_date")
        gregorian_value = request.query_params.get("gregorian_date")
        if (jalali_value is None) == (gregorian_value is None):
            raise ValidationError("Provide exactly one of jalali_date or gregorian_date.")
        if jalali_value is not None:
            value = jalali_value.translate(DIGIT_TRANSLATION)
            if not DATE_PATTERN.fullmatch(value):
                raise ValidationError({"jalali_date": "Use YYYY-MM-DD or YYYY/MM/DD."})
            try:
                year, month, day = (int(part) for part in re.split("[-/]", value))
                jalali = JalaliDate(year, month, day)
                gregorian = jalali.to_gregorian()
            except (TypeError, ValueError) as exc:
                raise ValidationError({"jalali_date": "Invalid Jalali date."}) from exc
        else:
            value = (gregorian_value or "").translate(DIGIT_TRANSLATION)
            if not GREGORIAN_DATE_PATTERN.fullmatch(value):
                raise ValidationError({"gregorian_date": "Use YYYY-MM-DD."})
            try:
                gregorian = date.fromisoformat(value)
                jalali = JalaliDate.to_jalali(gregorian)
            except (TypeError, ValueError) as exc:
                raise ValidationError({"gregorian_date": "Use a valid YYYY-MM-DD date."}) from exc
        return Response(
            {
                "jalali_date": f"{jalali.year:04d}-{jalali.month:02d}-{jalali.day:02d}",
                "gregorian_date": gregorian.isoformat(),
            }
        )


class CalendarMonthView(CalendarPermissionView):
    @extend_schema(
        operation_id="appointment_calendar_month",
        responses=inline_serializer(
            name="AppointmentCalendarMonthResponse",
            fields={
                "package": CalendarPackageReadSerializer(allow_null=True),
                "days": serializers.ListField(
                    child=inline_serializer(
                        name="AppointmentCalendarDay",
                        fields={
                            "date": serializers.DateField(),
                            "jalali_date": serializers.CharField(),
                            "is_official_holiday": serializers.BooleanField(),
                            "events": serializers.ListField(child=serializers.DictField()),
                        },
                    )
                ),
            },
        ),
    )
    def get(self, request: Request) -> Response:
        try:
            year = int(request.query_params["year"].translate(DIGIT_TRANSLATION))
            month = int(request.query_params["month"].translate(DIGIT_TRANSLATION))
            start_date = JalaliDate(year, month, 1).to_gregorian()
            end_date = (
                JalaliDate(year + 1, 1, 1).to_gregorian()
                if month == 12
                else JalaliDate(year, month + 1, 1).to_gregorian()
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise ValidationError(
                {"calendar": "Provide a valid Jalali year and month (1-12)."}
            ) from exc
        if not 1300 <= year <= 1500:
            raise ValidationError({"year": "Supported Jalali years are 1300 through 1500."})
        package = CalendarPackage.objects.filter(calendar_year=year, is_active=True).first()
        if package is None:
            return Response({"package": None, "days": []})
        days = (
            CalendarDay.objects.filter(
                calendar_package=package, date__gte=start_date, date__lt=end_date
            )
            .order_by("date")
        )
        return Response(
            {
                "package": CalendarPackageReadSerializer(package).data,
                "days": [
                    {
                        "date": item.date.isoformat(),
                        "jalali_date": (
                            f"{item.jalali_year:04d}-{item.jalali_month:02d}-{item.jalali_day:02d}"
                        ),
                        "is_official_holiday": item.is_official_holiday,
                        "events": item.events,
                    }
                    for item in days
                ],
            }
        )


class CalendarPackageListImportView(CalendarPermissionView):
    parser_classes = [MultiPartParser, FormParser]

    @extend_schema(
        operation_id="appointment_calendar_packages_list",
        responses=CalendarPackageReadSerializer(many=True),
    )
    def get(self, request: Request) -> Response:
        packages: QuerySet[CalendarPackage] = CalendarPackage.objects.order_by(
            "-calendar_year", "-received_at"
        )
        return Response(CalendarPackageReadSerializer(packages, many=True).data)

    @extend_schema(
        operation_id="appointment_calendar_package_import",
        request=CalendarPackageUploadSerializer,
        responses=CalendarPackageReadSerializer,
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = CalendarPackageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            package, previous_package = install_calendar_package(
                upload=serializer.validated_data["package_file"],
                actor=_permission_actor(request),
            )
        except CalendarSigningConfigurationError as exc:
            raise CalendarSigningUnavailable(detail=str(exc)) from exc
        except CalendarPackageError as exc:
            raise ValidationError({"package_file": str(exc)}) from exc
        record_event(
            actor=request.user,
            action="appointments.calendar.package_imported",
            module="appointments",
            object_type="calendar_package",
            object_id=str(package.pk),
            before_data=previous_package,
            after_data={
                "calendar_year": package.calendar_year,
                "package_version": package.package_version,
                "source_url": package.source_url,
                "content_sha256": package.content_sha256,
                "day_count": package.day_count,
                "event_count": package.event_count,
            },
            request=request._request,
        )
        return Response(CalendarPackageReadSerializer(package).data, status=201)
