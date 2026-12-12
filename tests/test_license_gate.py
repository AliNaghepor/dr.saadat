import base64
import json
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.test import Client, override_settings
from django.utils import timezone

from dr_saadat.apps.clinic.license_anchor import LicenseAnchor
from dr_saadat.apps.clinic.models import Installation
from dr_saadat.config.settings import MIDDLEWARE

pytestmark = pytest.mark.django_db(transaction=True)


def test_production_gate_denies_missing_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DR_LICENSE_PUBLIC_KEYS", raising=False)
    with override_settings(MIDDLEWARE=MIDDLEWARE):
        response = Client().get("/api/v1/patients/")
        assert response.status_code == 503
        assert response.json()["error"]["code"] == "LICENSE_UNAVAILABLE"
        assert Client().get("/api/v1/health/live/").status_code == 200


def test_production_gate_and_status(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    installation = Installation.objects.create()
    key = Ed25519PrivateKey.generate()
    now = datetime(2026, 12, 9, tzinfo=UTC)
    monkeypatch.setattr(timezone, "now", lambda: now)
    monkeypatch.setenv(
        "DR_LICENSE_PUBLIC_KEYS",
        json.dumps({"test": base64.b64encode(key.public_key().public_bytes_raw()).decode()}),
    )
    monkeypatch.setenv("DR_LICENSE_STATE_KEY", base64.b64encode(b"k" * 32).decode())
    anchor_path = tmp_path / "license.anchor"
    LicenseAnchor(anchor_path, b"k" * 32).initialize(installation.installation_id)
    monkeypatch.setenv("DR_LICENSE_ANCHOR_PATH", str(anchor_path))
    monkeypatch.setenv("DR_LICENSE_CLOCK_TOLERANCE_SECONDS", "0")
    monkeypatch.setenv("DR_LICENSE_REVOCATION_MAX_SECONDS", "2678400")
    snapshot_payload = {
        "schema_version": 1,
        "product": "dr-saadat",
        "action": "license_revocation_snapshot",
        "key_id": "test",
        "version": 1,
        "issued_at": "2026-12-01T00:00:00Z",
        "valid_until": "2026-12-31T00:00:00Z",
        "revoked_license_ids": [],
    }
    snapshot_canonical = json.dumps(
        snapshot_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    ).encode("ascii")
    snapshot_file = anchor_path.with_name("revocations.json")
    snapshot_file.write_text(
        json.dumps(
            {
                "algorithm": "Ed25519",
                "payload": snapshot_payload,
                "signature": base64.b64encode(key.sign(snapshot_canonical)).decode("ascii"),
            }
        ),
        encoding="utf-8",
    )
    activation_token = base64.b64encode(b"a" * 32).decode()
    monkeypatch.setenv("DR_LICENSE_ACTIVATION_TOKEN", activation_token)

    with override_settings(MIDDLEWARE=MIDDLEWARE):
        client = Client()
        status = client.get("/api/v1/license/status/")
        assert status.json()["licensed"] is False
        assert status.json()["reason"] == "activation_required"
        assert status["Cache-Control"] == "no-store"
        assert client.get("/api/v1/patients/", HTTP_X_LICENSE_VALID="true").status_code == 403
        assert client.post("/api/v1/license/status/").status_code == 403
        assert client.get("/api/v1/license/status/extra/").status_code == 403
        assert client.get("/api/v1/auth/me/").status_code == 403
        assert client.get("/api/v1/health/live/").status_code == 200

        payload = {
            "schema_version": 1,
            "product": "dr-saadat",
            "license_id": str(uuid4()),
            "key_id": "test",
            "installation_id": str(installation.installation_id),
            "issued_at": "2026-12-01T00:00:00Z",
            "not_before": "2026-12-01T00:00:00Z",
            "expires_at": "2027-01-01T00:00:00Z",
            "offline_valid_until": "2026-12-20T00:00:00Z",
            "features": ["patients"],
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("ascii")
        artifact = json.dumps(
            {
                "algorithm": "Ed25519",
                "payload": payload,
                "signature": base64.b64encode(key.sign(canonical)).decode(),
            }
        ).encode()
        secure_client = Client(enforce_csrf_checks=True)
        route = "/api/v1/license/activate/"
        headers = {"HTTP_X_DR_ACTIVATION_TOKEN": activation_token}
        assert (
            secure_client.post(
                route, artifact, content_type="application/json", **headers
            ).status_code
            == 403
        )
        csrf = secure_client.get("/api/v1/auth/csrf/").json()["csrf_token"]
        assert (
            secure_client.post(
                route, artifact, content_type="application/json", HTTP_X_CSRFTOKEN=csrf
            ).status_code
            == 403
        )
        assert client.get("/api/v1/license/status/").json()["licensed"] is False
        activated = secure_client.post(
            route,
            artifact,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            **headers,
        )
        assert activated.status_code == 200
        assert activated.json()["licensed"] is True
        assert client.get("/api/v1/license/status/").json()["licensed"] is True
        monkeypatch.delenv("DR_LICENSE_ANCHOR_PATH")
        assert client.get("/api/v1/patients/").status_code == 503
        monkeypatch.setenv("DR_LICENSE_ANCHOR_PATH", str(anchor_path))
        # A license is not an authenticated user session.
        assert client.get("/api/v1/auth/me/").status_code == 401
        old_snapshot = snapshot_file.read_bytes()
        snapshot_file.unlink()
        assert client.get("/api/v1/patients/").status_code == 403
        snapshot_file.write_bytes(old_snapshot)
        assert client.get("/api/v1/license/status/").json()["licensed"] is True
        snapshot_payload["version"] = 2
        snapshot_payload["revoked_license_ids"] = [payload["license_id"]]
        canonical = json.dumps(
            snapshot_payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        ).encode("ascii")
        snapshot_file.write_text(
            json.dumps(
                {
                    "algorithm": "Ed25519",
                    "payload": snapshot_payload,
                    "signature": base64.b64encode(key.sign(canonical)).decode("ascii"),
                }
            ),
            encoding="utf-8",
        )
        assert client.get("/api/v1/license/status/").json()["reason"] == "license_revoked"
        snapshot_file.write_bytes(old_snapshot)
        assert client.get("/api/v1/license/status/").json()["reason"] == "stale_revocation_snapshot"
        monkeypatch.setattr(timezone, "now", lambda: datetime(2026, 12, 20, tzinfo=UTC))
        assert client.get("/api/v1/patients/").status_code == 403
