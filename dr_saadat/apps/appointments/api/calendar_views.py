"""Official Iranian calendar read and offline package import endpoints."""

from django.db import IntegrityError, transaction
from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.appointments.application.calendar_import import (
    CalendarPackageValidationError,
    import_calendar_package,
)
from dr_saadat.apps.appointments.calendar import jalali_month_range
from dr_saadat.apps.appointments.models import IranianCalendarDay, IranianCalendarPackage
from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.exceptions import Conflict
from dr_saadat.apps.core.api.serializers import StrictSerializer


class HasCalendarPermission(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        required = getattr(view, "required_permission", "")
        return bool(required) and request.user.has_perm(required)


class CalendarPackageImportSerializer(StrictSerializer):
    payload = serializers.JSONField()
    sha256 = serializers.RegexField(r"^[0-9a-fA-F]{64}$")


class IranianCalendarMonthView(APIView):
    permission_classes = [IsAuthenticated, HasCalendarPermission]
    required_permission = "appointments.calendar.read"

    @extend_schema(operation_id="appointments_iranian_calendar_month")
    def get(self, request: Request) -> Response:
        unknown = set(request.query_params) - {"year", "month"}
        if unknown:
            raise serializers.ValidationError(
                {"query": f"Unsupported parameters: {', '.join(sorted(unknown))}."}
            )
        try:
            year = int(request.query_params["year"])
            month = int(request.query_params["month"])
            start, end = jalali_month_range(year, month)
        except (KeyError, TypeError, ValueError) as exc:
            raise serializers.ValidationError(
                {"year": "Provide a supported Jalali year and month (1206–1498, 1–12)."}
            ) from exc

        package = IranianCalendarPackage.objects.filter(
            jalali_year=year, is_active=True, validation_status="validated"
        ).first()
        if package is None:
            raise Http404("No validated official calendar package is installed for this year.")

        days = IranianCalendarDay.objects.filter(
            package=package, gregorian_date__gte=start, gregorian_date__lt=end
        ).order_by("gregorian_date")
        return Response(
            {
                "calendar": {
                    "jalali_year": package.jalali_year,
                    "version": package.version,
                    "source_name": package.source_name,
                    "source_url": package.source_url,
                    "published_at": package.published_at,
                    "received_at": package.received_at,
                    "payload_sha256": package.payload_sha256,
                    "day_count": package.day_count,
                    "occasion_count": package.occasion_count,
                },
                "year": year,
                "month": month,
                "days": [
                    {
                        "date": item.gregorian_date,
                        "jalali_date": item.jalali_date,
                        "weekday": item.gregorian_date.weekday(),
                        "is_official_holiday": item.is_official_holiday,
                        "occasions": item.occasions,
                    }
                    for item in days
                ],
            }
        )


class IranianCalendarPackageImportView(APIView):
    permission_classes = [IsAuthenticated, HasCalendarPermission]
    required_permission = "appointments.calendar.manage"

    @extend_schema(
        operation_id="appointments_iranian_calendar_package_import",
        request=CalendarPackageImportSerializer,
    )
    @transaction.atomic
    def post(self, request: Request) -> Response:
        serializer = CalendarPackageImportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            package = import_calendar_package(
                serializer.validated_data["payload"], serializer.validated_data["sha256"]
            )
        except CalendarPackageValidationError as exc:
            raise serializers.ValidationError({"package": str(exc)}) from exc
        except IntegrityError as exc:
            raise Conflict("A calendar package with this year/version already exists.") from exc

        record_event(
            actor=request.user,
            action="appointments.calendar.package_imported",
            module="appointments",
            object_type="iranian_calendar_package",
            object_id=str(package.pk),
            after_data={
                "jalali_year": package.jalali_year,
                "version": package.version,
                "source_url": package.source_url,
                "payload_sha256": package.payload_sha256,
                "day_count": package.day_count,
                "occasion_count": package.occasion_count,
            },
            request=request._request,
        )
        return Response(
            {
                "jalali_year": package.jalali_year,
                "version": package.version,
                "is_active": package.is_active,
                "day_count": package.day_count,
                "occasion_count": package.occasion_count,
                "payload_sha256": package.payload_sha256,
            },
            status=status.HTTP_201_CREATED,
        )
