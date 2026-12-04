from unittest.mock import patch

import pytest

from django.db import OperationalError
from rest_framework.test import APIClient

from dr_saadat.apps.clinic.models import ClinicProfile, Installation


def test_liveness_endpoint_is_public() -> None:
    response = APIClient().get("/api/v1/health/live/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
def test_readiness_endpoint_requires_database_and_clinic_provisioning() -> None:
    installation = Installation.objects.create()
    ClinicProfile.objects.create(installation=installation, name="Test Clinic")

    response = APIClient().get("/api/v1/health/ready/")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ready",
        "database": "ok",
        "installation": "configured",
        "clinic": "configured",
    }


@pytest.mark.django_db
def test_readiness_endpoint_returns_unavailable_without_installation() -> None:
    response = APIClient().get("/api/v1/health/ready/")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


@pytest.mark.django_db
def test_readiness_endpoint_returns_unavailable_without_clinic_profile() -> None:
    Installation.objects.create()

    response = APIClient().get("/api/v1/health/ready/")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SERVICE_UNAVAILABLE"


def test_readiness_endpoint_returns_standard_error_when_database_is_unavailable() -> None:
    with patch(
        "dr_saadat.apps.core.api.health.connection.cursor",
        side_effect=OperationalError("sensitive database detail"),
    ):
        response = APIClient().get("/api/v1/health/ready/")

    assert response.status_code == 503
    assert response.headers.get("X-Request-ID")
    assert response.json() == {
        "error": {
            "code": "SERVICE_UNAVAILABLE",
            "message": "The service is temporarily unavailable.",
            "details": [],
        }
    }
    assert "sensitive database detail" not in response.content.decode()
