"""Strict serializers for Persian calendar package metadata."""

from rest_framework import serializers

from dr_saadat.apps.appointments.models import CalendarPackage
from dr_saadat.apps.core.api.serializers import StrictSerializer


class CalendarPackageUploadSerializer(StrictSerializer):
    package_file = serializers.FileField()


class CalendarPackageReadSerializer(serializers.ModelSerializer):
    imported_by_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = CalendarPackage
        fields = [
            "id",
            "calendar_year",
            "package_version",
            "source_name",
            "source_url",
            "published_at",
            "received_at",
            "day_count",
            "event_count",
            "content_sha256",
            "signing_key_id",
            "is_active",
            "validated_at",
            "imported_by_id",
        ]
        read_only_fields = fields
