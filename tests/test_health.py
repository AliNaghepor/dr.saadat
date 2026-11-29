from unittest.mock import patch

import pytest
from django.db import OperationalError
from rest_framework.test import APIClient


def test_liveness_endpoint_is_public() -> None:
    response = APIClient().get("/api/v1/health/live/")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.django_db
def test_readiness_endpoint_checks_postgresql() -> None:
    response = APIClient().get("/api/v1/health/ready/")

    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


def test_readiness_endpoint_returns_503_when_database_is_unavailable() -> None:
    with patch(
        "dr_saadat.apps.core.api.health.connection.cursor",
        side_effect=OperationalError("offline"),
    ):
        response = APIClient().get("/api/v1/health/ready/")

    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
