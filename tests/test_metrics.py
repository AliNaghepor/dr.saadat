from unittest.mock import patch

import pytest
from django.core.exceptions import ImproperlyConfigured
from django.db import OperationalError
from django.test import override_settings
from rest_framework.test import APIClient

from dr_saadat.apps.core.api.metrics import render_metrics
from dr_saadat.config.settings import _observability_metrics_token


@override_settings(OBSERVABILITY_METRICS_TOKEN="")
def test_metrics_endpoint_is_disabled_without_operator_token() -> None:
    response = APIClient().get("/api/v1/metrics/")

    assert response.status_code == 404


@override_settings(OBSERVABILITY_METRICS_TOKEN="a" * 40)
def test_metrics_endpoint_requires_exact_bearer_token() -> None:
    client = APIClient()

    assert client.get("/api/v1/metrics/").status_code == 404
    assert (
        client.get(
            "/api/v1/metrics/",
            HTTP_AUTHORIZATION="Bearer " + "b" * 40,
        ).status_code
        == 404
    )


@override_settings(OBSERVABILITY_METRICS_TOKEN="a" * 40)
@pytest.mark.django_db
def test_metrics_endpoint_exposes_bounded_metrics_without_sensitive_dimensions() -> None:
    client = APIClient()
    client.get("/api/v1/health/live/")
    response = client.get(
        "/api/v1/metrics/",
        HTTP_AUTHORIZATION="Bearer " + "a" * 40,
    )

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/plain")
    body = response.content.decode()
    assert "dr_saadat_process_uptime_seconds" in body
    assert 'dr_saadat_http_requests_total{method="GET",status="200"}' in body
    assert "dr_saadat_database_up" in body
    assert "dr_saadat_document_storage_free_bytes" in body
    assert "patient" not in body.lower()
    assert "clinic_name" not in body.lower()
    assert "request_id" not in body.lower()
    assert "authorization" not in body.lower()


@override_settings(OBSERVABILITY_METRICS_TOKEN="a" * 40)
@pytest.mark.django_db
def test_metrics_reports_database_failure_without_database_details() -> None:
    with patch(
        "dr_saadat.apps.core.api.metrics.connection.cursor",
        side_effect=OperationalError("sensitive database detail"),
    ):
        response = APIClient().get(
            "/api/v1/metrics/",
            HTTP_AUTHORIZATION="Bearer " + "a" * 40,
        )

    assert response.status_code == 200
    body = response.content.decode()
    assert "dr_saadat_database_up 0" in body
    assert "sensitive database detail" not in body


@override_settings(OBSERVABILITY_METRICS_TOKEN="a" * 40)
@pytest.mark.django_db
def test_metrics_reports_unreadable_document_storage() -> None:
    with patch(
        "dr_saadat.apps.core.api.metrics.shutil.disk_usage",
        side_effect=OSError("sensitive storage path"),
    ):
        response = APIClient().get(
            "/api/v1/metrics/",
            HTTP_AUTHORIZATION="Bearer " + "a" * 40,
        )

    assert response.status_code == 200
    body = response.content.decode()
    assert "dr_saadat_document_storage_available 0" in body
    assert "sensitive storage path" not in body


@pytest.mark.django_db
def test_metrics_labels_do_not_include_request_paths_or_arbitrary_methods() -> None:
    body = render_metrics()

    assert "/api/v1/" not in body
    assert "patient_id" not in body
    assert "user_id" not in body


@override_settings(OBSERVABILITY_METRICS_TOKEN="a" * 40)
@pytest.mark.django_db
def test_request_metrics_middleware_counts_status_without_recording_path() -> None:
    client = APIClient()
    client.get("/route-that-does-not-exist-and-must-not-be-a-label/")
    response = client.get(
        "/api/v1/metrics/",
        HTTP_AUTHORIZATION="Bearer " + "a" * 40,
    )

    assert response.status_code == 200
    body = response.content.decode()
    assert 'dr_saadat_http_requests_total{method="GET",status="404"}' in body
    assert "route-that-does-not-exist" not in body


def test_metrics_token_requires_at_least_32_ascii_non_whitespace_characters(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OBSERVABILITY_METRICS_TOKEN", "too-short")
    with pytest.raises(ImproperlyConfigured):
        _observability_metrics_token()

    valid_token = "A9z!q7W#r2T@u5Y%p8K^m3N&x6B*e4C?"
    monkeypatch.setenv("OBSERVABILITY_METRICS_TOKEN", valid_token)
    assert _observability_metrics_token() == valid_token
