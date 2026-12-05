from __future__ import annotations

import base64
from datetime import timedelta
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.clinic.models import Installation
from dr_saadat.apps.licensing import service
from dr_saadat.apps.licensing.models import LicenseState, SupportChallenge
from dr_saadat.apps.licensing.service import (
    CONTROL_DOMAIN,
    LICENSE_DOMAIN,
    LICENSE_PRODUCT,
    SUPPORT_DOMAIN,
    LicensingError,
    activate_license,
    apply_license_control,
    apply_support_response,
    create_device_fingerprint,
    create_support_challenge,
    get_license_status,
)


def _public_key(private_key: Ed25519PrivateKey) -> str:
    raw = private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    return base64.b64encode(raw).decode("ascii")


def _envelope(
    *,
    domain: str,
    key_id: str,
    payload: dict[str, object],
    private_key: Ed25519PrivateKey,
) -> dict[str, object]:
    message = service._canonical_message(domain, key_id, payload)
    signature = base64.urlsafe_b64encode(private_key.sign(message)).rstrip(b"=").decode("ascii")
    return {"key_id": key_id, "payload": payload, "signature": signature}


@pytest.fixture
def licensing_context(settings, monkeypatch):
    license_private = Ed25519PrivateKey.generate()
    support_private = Ed25519PrivateKey.generate()
    settings.LICENSE_PUBLIC_KEYS = {"vendor-2026": _public_key(license_private)}
    settings.SUPPORT_PUBLIC_KEYS = {"support-2026": _public_key(support_private)}
    settings.LICENSE_SUPPORT_CHALLENGE_TTL_SECONDS = 1800
    fingerprint = {"value": "a" * 64}
    monkeypatch.setattr(service, "get_device_fingerprint", lambda: fingerprint["value"])
    installation = Installation.objects.create()
    return {
        "installation": installation,
        "license_private": license_private,
        "support_private": support_private,
        "fingerprint": fingerprint,
    }


def _license_token(
    context,
    *,
    revision=1,
    fingerprint=None,
    previous=None,
    challenge=None,
    expires=None,
):
    now = timezone.now()
    payload = {
        "version": 1,
        "product": LICENSE_PRODUCT,
        "license_id": str(uuid4()),
        "installation_id": str(context["installation"].installation_id),
        "device_fingerprint": fingerprint or context["fingerprint"]["value"],
        "revision": revision,
        "issued_at": now.isoformat().replace("+00:00", "Z"),
        "not_before": (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "expires_at": expires,
        "customer_name": "Clinic test",
        "features": ["appointments", "finance"],
        "previous_device_fingerprint": previous,
        "support_challenge_id": challenge,
    }
    return _envelope(
        domain=LICENSE_DOMAIN,
        key_id="vendor-2026",
        payload=payload,
        private_key=context["license_private"],
    )


def _control_token(context, license_id, *, revision, action, license_revision=1):
    now = timezone.now()
    payload = {
        "version": 1,
        "product": LICENSE_PRODUCT,
        "license_id": str(license_id),
        "installation_id": str(context["installation"].installation_id),
        "device_fingerprint": context["fingerprint"]["value"],
        "license_revision": license_revision,
        "revision": revision,
        "action": action,
        "issued_at": now.isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        "reason": "support policy test",
    }
    return _envelope(
        domain=CONTROL_DOMAIN,
        key_id="vendor-2026",
        payload=payload,
        private_key=context["license_private"],
    )


@pytest.mark.django_db
def test_device_fingerprint_is_stable_and_changes_with_stable_identity():
    first = create_device_fingerprint("windows", "Machine-Guid", "AABB-CCDD")
    same = create_device_fingerprint("WINDOWS", "machine-guid", "aabb-ccdd")
    changed = create_device_fingerprint("windows", "machine-guid", "aabb-eeff")
    assert first == same
    assert first != changed
    assert len(first) == 64
    with pytest.raises(LicensingError):
        create_device_fingerprint("windows", "machine-guid", "00000000-0000")



def test_device_fingerprint_is_cached_for_process_lifetime(
    monkeypatch, settings
):
    settings.DEBUG = False
    settings.LICENSE_DEVELOPMENT_IDENTITY = ""
    calls = 0

    def fake_windows_identity():
        nonlocal calls
        calls += 1
        return "machine-guid", "hardware-uuid"

    monkeypatch.setattr(service.platform, "system", lambda: "Windows")
    monkeypatch.setattr(service, "_windows_identity", fake_windows_identity)
    service.get_device_fingerprint.cache_clear()
    try:
        first = service.get_device_fingerprint()
        second = service.get_device_fingerprint()
        assert first == second
        assert calls == 1
    finally:
        service.get_device_fingerprint.cache_clear()

def test_macos_device_fingerprint_is_stable_and_rejects_missing_identifiers():
    first = create_device_fingerprint("macos", "Platform-UUID", "Serial-Number")
    same = create_device_fingerprint("MACOS", "platform-uuid", "serial-number")
    changed = create_device_fingerprint("macos", "platform-uuid", "different-serial")
    assert first == same
    assert first != changed
    assert len(first) == 64


def test_macos_identity_reads_ioreg_and_fails_closed_when_identifiers_are_missing(monkeypatch):
    class Completed:
        stdout = '"IOPlatformUUID" = "platform-uuid"\n"IOPlatformSerialNumber" = "serial-number"\n'

    def fake_run(command, **kwargs):
        assert command == [
            "/usr/sbin/ioreg",
            "-rd1",
            "-c",
            "IOPlatformExpertDevice",
        ]
        assert kwargs["check"] is True
        assert kwargs["timeout"] == 8
        return Completed()

    monkeypatch.setattr(service.subprocess, "run", fake_run)
    assert service._macos_identity() == ("platform-uuid", "serial-number")

    class MissingIdentity:
        stdout = '"IOPlatformUUID" = "platform-uuid"\n'

    monkeypatch.setattr(service.subprocess, "run", lambda *args, **kwargs: MissingIdentity())
    with pytest.raises(LicensingError, match="macOS hardware identity is unavailable"):
        service._macos_identity()


@pytest.mark.django_db
def test_signed_license_activates_and_status_is_verified(licensing_context):
    token = _license_token(licensing_context)
    result = activate_license(token)
    assert result["status"] == LicenseState.Status.ACTIVE
    status = get_license_status()
    assert status["licensed"] is True
    assert status["license_id"] == result["license_id"]
    assert status["features"] == ["appointments", "finance"]


@pytest.mark.django_db
def test_license_rejects_tampering_and_expired_tokens(licensing_context):
    token = _license_token(licensing_context)
    token["payload"]["customer_name"] = "Tampered"
    with pytest.raises(LicensingError):
        activate_license(token)

    expired = _license_token(
        licensing_context,
        expires=(timezone.now() - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
    )
    with pytest.raises(LicensingError):
        activate_license(expired)


@pytest.mark.django_db
def test_signed_control_supports_suspend_resume_and_irreversible_revoke(licensing_context):
    activate_license(_license_token(licensing_context))
    state = LicenseState.objects.get(installation=licensing_context["installation"])

    apply_license_control(
        _control_token(licensing_context, state.license_id, revision=1, action="suspend")
    )
    assert get_license_status()["status"] == LicenseState.Status.SUSPENDED

    apply_license_control(
        _control_token(licensing_context, state.license_id, revision=2, action="resume")
    )
    assert get_license_status()["status"] == LicenseState.Status.ACTIVE

    apply_license_control(
        _control_token(licensing_context, state.license_id, revision=3, action="revoke")
    )
    assert get_license_status()["status"] == LicenseState.Status.REVOKED
    with pytest.raises(LicensingError):
        apply_license_control(
            _control_token(licensing_context, state.license_id, revision=4, action="resume")
        )


@pytest.mark.django_db
def test_old_control_cannot_be_replayed_after_license_renewal(licensing_context):
    first_token = _license_token(licensing_context)
    activate_license(first_token)
    state = LicenseState.objects.get(installation=licensing_context["installation"])
    old_suspend = _control_token(
        licensing_context,
        state.license_id,
        revision=1,
        action="suspend",
        license_revision=1,
    )
    apply_license_control(old_suspend)
    assert get_license_status()["status"] == LicenseState.Status.SUSPENDED

    renewed = _license_token(licensing_context, revision=2)
    renewed["payload"]["license_id"] = str(state.license_id)
    renewed["signature"] = (
        base64.urlsafe_b64encode(
            licensing_context["license_private"].sign(
                service._canonical_message(
                    LICENSE_DOMAIN,
                    "vendor-2026",
                    renewed["payload"],
                )
            )
        )
        .rstrip(b"=")
        .decode("ascii")
    )
    activate_license(renewed)
    assert get_license_status()["status"] == LicenseState.Status.SUSPENDED

    with pytest.raises(LicensingError):
        apply_license_control(old_suspend)

    new_resume = _control_token(
        licensing_context,
        state.license_id,
        revision=1,
        action="resume",
        license_revision=2,
    )
    apply_license_control(new_resume)
    assert get_license_status()["status"] == LicenseState.Status.ACTIVE


@pytest.mark.django_db
def test_offline_revocation_control_can_be_applied_without_an_expiry(licensing_context):
    activate_license(_license_token(licensing_context))
    state = LicenseState.objects.get(installation=licensing_context["installation"])
    issued_at = (timezone.now() - timedelta(days=30)).isoformat().replace("+00:00", "Z")
    payload = {
        "version": 1,
        "product": LICENSE_PRODUCT,
        "license_id": str(state.license_id),
        "installation_id": str(licensing_context["installation"].installation_id),
        "device_fingerprint": licensing_context["fingerprint"]["value"],
        "license_revision": state.revision,
        "revision": 1,
        "action": "revoke",
        "issued_at": issued_at,
        "expires_at": None,
        "reason": "offline revocation package",
    }
    token = _envelope(
        domain=CONTROL_DOMAIN,
        key_id="vendor-2026",
        payload=payload,
        private_key=licensing_context["license_private"],
    )
    apply_license_control(token)
    assert get_license_status()["status"] == LicenseState.Status.REVOKED


@pytest.mark.django_db
def test_transfer_requires_signed_one_time_support_authorization(licensing_context):
    original_token = _license_token(licensing_context)
    activate_license(original_token)
    original_license_id = original_token["payload"]["license_id"]
    source_fingerprint = licensing_context["fingerprint"]["value"]
    target_fingerprint = "b" * 64
    licensing_context["fingerprint"]["value"] = target_fingerprint

    challenge = create_support_challenge(
        license_id=original_license_id,
        source_device_fingerprint=source_fingerprint,
    )
    challenge_row = SupportChallenge.objects.get(challenge_id=challenge["challenge_id"])
    now = timezone.now()
    support_payload = {
        "version": 1,
        "product": LICENSE_PRODUCT,
        "challenge_id": challenge["challenge_id"],
        "installation_id": str(licensing_context["installation"].installation_id),
        "license_id": original_license_id,
        "source_device_fingerprint": source_fingerprint,
        "target_device_fingerprint": target_fingerprint,
        "nonce": challenge["nonce"],
        "action": "transfer",
        "issued_at": now.isoformat().replace("+00:00", "Z"),
        "expires_at": challenge["expires_at"],
    }
    response = _envelope(
        domain=SUPPORT_DOMAIN,
        key_id="support-2026",
        payload=support_payload,
        private_key=licensing_context["support_private"],
    )
    assert apply_support_response(response)["authorized"] is True

    transfer_token = _license_token(
        licensing_context,
        revision=2,
        fingerprint=target_fingerprint,
        previous=source_fingerprint,
        challenge=challenge["challenge_id"],
    )
    transfer_token["payload"]["license_id"] = original_license_id
    transfer_token["signature"] = (
        base64.urlsafe_b64encode(
            licensing_context["license_private"].sign(
                service._canonical_message(
                    LICENSE_DOMAIN,
                    "vendor-2026",
                    transfer_token["payload"],
                )
            )
        )
        .rstrip(b"=")
        .decode("ascii")
    )
    result = activate_license(transfer_token)
    assert result["status"] == LicenseState.Status.ACTIVE
    assert get_license_status()["licensed"] is True
    challenge_row.refresh_from_db()
    assert challenge_row.authorization_consumed_at is not None
    with pytest.raises(LicensingError):
        apply_support_response(response)


@pytest.mark.django_db
def test_support_challenge_cannot_be_reused_or_applied_after_expiry(licensing_context):
    challenge = create_support_challenge(
        license_id=str(uuid4()),
        source_device_fingerprint="c" * 64,
    )
    row = SupportChallenge.objects.get(challenge_id=challenge["challenge_id"])
    row.expires_at = timezone.now() - timedelta(seconds=1)
    row.save(update_fields=["expires_at"])
    now = timezone.now()
    payload = {
        "version": 1,
        "product": LICENSE_PRODUCT,
        "challenge_id": challenge["challenge_id"],
        "installation_id": str(licensing_context["installation"].installation_id),
        "license_id": challenge["license_id"],
        "source_device_fingerprint": "c" * 64,
        "target_device_fingerprint": licensing_context["fingerprint"]["value"],
        "nonce": challenge["nonce"],
        "action": "transfer",
        "issued_at": now.isoformat().replace("+00:00", "Z"),
        "expires_at": challenge["expires_at"],
    }
    response = _envelope(
        domain=SUPPORT_DOMAIN,
        key_id="support-2026",
        payload=payload,
        private_key=licensing_context["support_private"],
    )
    with pytest.raises(LicensingError):
        apply_support_response(response)


@pytest.mark.django_db
def test_license_gate_blocks_business_api_but_keeps_liveness_and_activation_accessible(
    licensing_context,
    settings,
):
    settings.LICENSE_ENFORCEMENT_ENABLED = True
    client = APIClient()
    blocked = client.get("/api/v1/patients/", secure=True)
    assert blocked.status_code == 423
    assert blocked.json()["error"]["code"] == "LICENSE_REQUIRED"

    live = client.get("/api/v1/health/live/", secure=True)
    assert live.status_code == 200
    status = client.get("/api/v1/license/status/", secure=True)
    assert status.status_code == 200
    assert status.json()["licensed"] is False
