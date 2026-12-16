"""Authenticated clinic identity settings; all changes audited on the Host."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.clinic.logo import ClinicLogoField
from dr_saadat.apps.clinic.models import ClinicProfile
from dr_saadat.apps.core.api.serializers import StrictModelSerializer


class ClinicProfileSerializer(StrictModelSerializer):
    logo = ClinicLogoField(required=False)
    name = serializers.CharField(max_length=200)
    responsible_doctor_name = serializers.CharField(max_length=200)
    address = serializers.CharField(max_length=2000, allow_blank=True, required=False)
    phone_number = serializers.CharField(max_length=32, allow_blank=True, required=False)

    class Meta:
        model = ClinicProfile
        fields = ("logo", "name", "responsible_doctor_name", "address", "phone_number", "timezone")
        read_only_fields = ("timezone",)


class ClinicProfileView(APIView):
    serializer_class = ClinicProfileSerializer
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        profile = get_object_or_404(ClinicProfile, installation__singleton_key=1)
        return Response(ClinicProfileSerializer(profile).data)

    @transaction.atomic
    def patch(self, request: Request) -> Response:
        if not request.user.has_perm("settings.manage"):
            raise PermissionDenied("مدیریت مشخصات مطب نیازمند مجوز تنظیمات است.")
        profile = get_object_or_404(
            ClinicProfile.objects.select_for_update(), installation__singleton_key=1
        )
        before = ClinicProfileSerializer(profile).data
        serializer = ClinicProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        profile = serializer.save()
        after = ClinicProfileSerializer(profile).data
        if before != after:
            record_event(
                actor=request.user,
                action="clinic.profile.updated",
                module="clinic",
                object_type="clinic_profile",
                object_id=str(profile.pk),
                after_data={"changed_fields": sorted(k for k in after if before[k] != after[k])},
                request=request._request,
            )
        return Response(after)
