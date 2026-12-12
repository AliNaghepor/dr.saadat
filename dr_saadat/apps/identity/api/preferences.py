from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.core.api.serializers import StrictSerializer
from dr_saadat.apps.identity.models import IdentityProfile


class PreferencesSerializer(StrictSerializer):
    theme = serializers.ChoiceField(
        choices=["royal-navy", "cobalt-clinic", "arctic-silver", "dark", "graphite"]
    )


class PreferencesView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=PreferencesSerializer)
    def get(self, request: Request) -> Response:
        profile = get_object_or_404(IdentityProfile, user=request.user)
        return Response(PreferencesSerializer(profile).data)

    @extend_schema(request=PreferencesSerializer, responses=PreferencesSerializer)
    @transaction.atomic
    def patch(self, request: Request) -> Response:
        serializer = PreferencesSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        values = serializer.validated_data
        if not values:
            raise serializers.ValidationError("حداقل یک گزینه را انتخاب کنید.")
        profile = get_object_or_404(IdentityProfile.objects.select_for_update(), user=request.user)
        before = dict(PreferencesSerializer(profile).data)
        for field, value in values.items():
            setattr(profile, field, value)
        after = dict(PreferencesSerializer(profile).data)
        if before != after:
            profile.save(update_fields=list(values))
            record_event(
                actor=request.user,
                action="identity.preferences.updated",
                module="identity",
                object_type="user",
                object_id=str(request.user.pk),
                before_data=before,
                after_data=after,
                request=request._request,
            )
        return Response(after)
