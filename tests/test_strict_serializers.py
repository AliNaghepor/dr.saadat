import pytest
from rest_framework import serializers
from rest_framework.exceptions import ErrorDetail

from dr_saadat.apps.core.api.serializers import StrictModelSerializer, StrictSerializer


class ExampleSerializer(StrictSerializer):
    name = serializers.CharField()
    server_value = serializers.CharField(read_only=True)


class ExampleModelSerializer(StrictModelSerializer):
    class Meta:
        model = __import__("django.contrib.auth.models", fromlist=["User"]).User
        fields = ("username",)


def test_strict_serializer_accepts_declared_writable_fields() -> None:
    serializer = ExampleSerializer(data={"name": "Clinic"})

    assert serializer.is_valid()
    assert serializer.validated_data == {"name": "Clinic"}


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "Clinic", "is_admin": True},
        {"name": "Clinic", "server_value": "client-controlled"},
    ],
)
def test_strict_serializer_rejects_unknown_and_read_only_fields(payload: dict[str, str]) -> None:
    serializer = ExampleSerializer(data=payload)

    assert not serializer.is_valid()
    rejected_field = "is_admin" if "is_admin" in payload else "server_value"
    assert serializer.errors[rejected_field][0] == ErrorDetail("Unknown field.", code="unknown")


def test_strict_model_serializer_rejects_unknown_fields() -> None:
    serializer = ExampleModelSerializer(data={"username": "clinic", "is_staff": True})

    assert not serializer.is_valid()
    assert serializer.errors["is_staff"][0].code == "unknown"
