"""Transport-layer health endpoints with explicit OpenAPI contracts."""

import os

from django.db import DatabaseError, connection
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.authentication import BaseAuthentication
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.clinic.models import Installation
from dr_saadat.apps.core.api.exceptions import ServiceUnavailable


class LiveHealthResponseSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=("ok",))


class ReadyHealthResponseSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=("ready",))
    database = serializers.ChoiceField(choices=("ok",))
    installation = serializers.ChoiceField(choices=("configured",))
    clinic = serializers.ChoiceField(choices=("configured",))
    runtime_instance_id = serializers.CharField(required=False, allow_blank=False)


class APIErrorDetailSerializer(serializers.Serializer):
    field = serializers.CharField(allow_null=True)
    code = serializers.CharField()
    message = serializers.CharField()


class APIErrorSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    details = APIErrorDetailSerializer(many=True)


class APIErrorResponseSerializer(serializers.Serializer):
    error = APIErrorSerializer()


class LiveHealthView(APIView):
    authentication_classes: list[type[BaseAuthentication]] = []
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="health_live",
        tags=["Health"],
        summary="Check whether the API process is alive",
        responses={200: LiveHealthResponseSerializer},
    )
    def get(self, request: Request) -> Response:
        return Response({"status": "ok"})


class ReadyHealthView(APIView):
    authentication_classes: list[type[BaseAuthentication]] = []
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="health_ready",
        tags=["Health"],
        summary="Check whether PostgreSQL and clinic provisioning are ready",
        responses={
            200: ReadyHealthResponseSerializer,
            503: APIErrorResponseSerializer,
        },
    )
    def get(self, request: Request) -> Response:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                cursor.fetchone()

            installation_is_configured = Installation.objects.filter(
                clinic_profile__isnull=False
            ).exists()
        except DatabaseError as exc:
            raise ServiceUnavailable() from exc

        if not installation_is_configured:
            raise ServiceUnavailable()

        payload = {
            "status": "ready",
            "database": "ok",
            "installation": "configured",
            "clinic": "configured",
        }
        runtime_instance_id = os.environ.get("DR_SAADAT_RUNTIME_INSTANCE_ID", "").strip()
        if runtime_instance_id:
            payload["runtime_instance_id"] = runtime_instance_id
        return Response(payload)
