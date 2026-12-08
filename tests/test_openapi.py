from pathlib import Path

from django.core.management import call_command
from rest_framework.test import APIClient


def test_openapi_endpoint_is_public_and_documents_health_contracts() -> None:
    response = APIClient().get("/api/schema/?format=json")

    assert response.status_code == 200
    schema = response.json()

    assert schema["openapi"] == "3.0.3"
    assert schema["info"]["title"] == "DR Saadat Clinic API"
    assert schema["info"]["version"] == "1.0.0"
    assert schema["paths"]
    assert all(path.startswith("/api/v1/") for path in schema["paths"])

    live_operation = schema["paths"]["/api/v1/health/live/"]["get"]
    assert live_operation["operationId"] == "health_live"
    assert "200" in live_operation["responses"]

    ready_operation = schema["paths"]["/api/v1/health/ready/"]["get"]
    assert ready_operation["operationId"] == "health_ready"
    assert "200" in ready_operation["responses"]
    assert "503" in ready_operation["responses"]


def test_openapi_schema_command_validates_and_writes_file(tmp_path: Path) -> None:
    schema_file = tmp_path / "openapi.yaml"

    call_command(
        "spectacular",
        "--validate",
        "--file",
        str(schema_file),
        verbosity=0,
    )

    assert schema_file.is_file()
    assert "openapi: 3.0.3" in schema_file.read_text(encoding="utf-8")


def test_swagger_ui_endpoint_renders_html() -> None:
    response = APIClient().get("/api/docs/")

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/html")
    assert b"swagger-ui" in response.content.lower()


def test_drf_browsable_api_renderer_renders_html() -> None:
    response = APIClient().get(
        "/api/v1/health/live/",
        HTTP_ACCEPT="text/html",
    )

    assert response.status_code == 200
    assert response["Content-Type"].startswith("text/html")
    assert b"status" in response.content.lower()


def test_openapi_documents_the_runtime_error_envelope_and_response_headers() -> None:
    schema = APIClient().get("/api/schema/?format=json").json()
    operation = schema["paths"]["/api/v1/appointments/"]["get"]

    for status in (
        "400",
        "401",
        "403",
        "404",
        "405",
        "406",
        "409",
        "415",
        "429",
        "500",
        "503",
    ):
        response = operation["responses"][status]
        assert response["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/ApiErrorEnvelope"
        }
        assert "X-Request-ID" in response["headers"]

    assert "Retry-After" in operation["responses"]["429"]["headers"]
    live_response = schema["paths"]["/api/v1/health/live/"]["get"]["responses"]["200"]
    assert "X-Request-ID" in live_response["headers"]
    error = schema["components"]["schemas"]["ApiErrorEnvelope"]
    assert error["required"] == ["error"]
    detail = schema["components"]["schemas"]["ApiErrorDetail"]
    assert detail["required"] == ["field", "code", "message"]
    assert detail["properties"]["field"]["nullable"] is True
