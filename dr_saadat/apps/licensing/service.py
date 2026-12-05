from __future__ import annotations

import base64
import hashlib
import json
import platform
import re
import secrets
import subprocess
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from django.conf import settings
from django.db import DatabaseError, transaction
from django.utils import timezone

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.clinic.models import Installation
from dr_saadat.apps.licensing.models import LicenseState, SupportChallenge

LICENSE_PRODUCT = "dr-saadat-backend"
LICENSE_DOMAIN = "DR-SAADAT-OFFLINE-LICENSE-V1"
CONTROL_DOMAIN = "DR-SAADAT-LICENSE-CONTROL-V1"
SUPPORT_DOMAIN = "DR-SAADAT-SUPPORT-RESPONSE-V1"
FINGERPRINT_PATTERN = re.compile(r"^[a-f0-9]{64}$")
KEY_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
CLOCK_SKEW = timedelta(minutes=5)


class LicensingError(Exception):
    """A safe, expected licensing validation failure."""


def _canonical_message(domain: str, key_id: str, payload: Mapping[str, Any]) -> bytes:
    try:
        canonical = json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise LicensingError("Signed payload is not canonical JSON.") from exc
    return domain.encode("ascii") + b"\n" + key_id.encode("ascii") + b"\n" + canonical


def _decode_signature(value: object) -> bytes:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{86}", value):
        raise LicensingError("Signature encoding is invalid.")
    try:
        decoded = base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))
    except ValueError as exc:
        raise LicensingError("Signature encoding is invalid.") from exc
    if len(decoded) != 64:
        raise LicensingError("Signature length is invalid.")
    return decoded


def _verify_envelope(
    envelope: object,
    *,
    key_setting: str,
    domain: str,
) -> tuple[dict[str, Any], str]:
    if not isinstance(envelope, dict) or set(envelope) != {"key_id", "payload", "signature"}:
        raise LicensingError("Signed document structure is invalid.")
    key_id = envelope.get("key_id")
    payload = envelope.get("payload")
    if not isinstance(key_id, str) or not KEY_ID_PATTERN.fullmatch(key_id):
        raise LicensingError("Signing key identifier is invalid.")
    if not isinstance(payload, dict):
        raise LicensingError("Signed payload must be an object.")

    configured_keys = getattr(settings, key_setting, {})
    if not isinstance(configured_keys, Mapping) or key_id not in configured_keys:
        raise LicensingError("Signing key is not trusted.")
    encoded_key = configured_keys[key_id]
    if not isinstance(encoded_key, str):
        raise LicensingError("Configured public key is invalid.")
    try:
        raw_key = base64.b64decode(encoded_key, validate=True)
        if len(raw_key) != 32:
            raise ValueError("Ed25519 public keys must contain 32 bytes.")
        public_key = Ed25519PublicKey.from_public_bytes(raw_key)
        signature = _decode_signature(envelope.get("signature"))
        public_key.verify(signature, _canonical_message(domain, key_id, payload))
    except (ValueError, TypeError, InvalidSignature) as exc:
        raise LicensingError("Signature verification failed.") from exc
    return payload, key_id


def _is_fingerprint(value: object) -> bool:
    return isinstance(value, str) and FINGERPRINT_PATTERN.fullmatch(value) is not None


def _normalize_identity_component(value: object) -> str:
    if not isinstance(value, str):
        raise LicensingError("A stable device identity component is unavailable.")
    normalized = value.strip().lower()
    compact = normalized.replace("-", "").replace("{", "").replace("}", "")
    if (
        not normalized
        or compact in {"0", "00", "0000", "00000000", "0000000000000000"}
        or set(compact) <= {"0"}
        or set(compact) <= {"f"}
    ):
        raise LicensingError("A stable device identity component is invalid.")
    return normalized


def create_device_fingerprint(
    platform_name: str,
    machine_identity: str,
    hardware_identity: str,
) -> str:
    """Hash stable OS and hardware identifiers; never persist their raw values."""
    platform_value = platform_name.strip().lower()
    if platform_value not in {"windows", "linux", "macos"}:
        raise LicensingError("This operating system is not supported for device binding.")
    machine = _normalize_identity_component(machine_identity)
    hardware = _normalize_identity_component(hardware_identity)
    material = (
        "DR-SAADAT-DEVICE-FINGERPRINT-V1\n"
        + platform_value
        + "\n"
        + machine
        + "\n"
        + hardware
    ).encode("utf-8")
    return hashlib.sha256(material).hexdigest()


def _windows_identity() -> tuple[str, str]:
    machine_command = [
        "reg.exe",
        "query",
        r"HKLM\SOFTWARE\Microsoft\Cryptography",
        "/v",
        "MachineGuid",
    ]
    try:
        machine_result = subprocess.run(
            machine_command,
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise LicensingError("Windows machine identity is unavailable.") from exc
    machine_match = re.search(
        r"\bMachineGuid\s+REG_SZ\s+([^\r\n]+)",
        machine_result.stdout,
        re.IGNORECASE,
    )
    if machine_match is None:
        raise LicensingError("Windows machine identity is unavailable.")
    machine_guid = machine_match.group(1).strip()

    command = [
        "powershell.exe",
        "-NoProfile",
        "-NonInteractive",
        "-Command",
        "(Get-CimInstance -ClassName Win32_ComputerSystemProduct -ErrorAction Stop).UUID",
    ]
    try:
        result = subprocess.run(
            command,
            check=True,
            capture_output=True,
            text=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise LicensingError("Windows hardware identity is unavailable.") from exc
    lines = [line.strip() for line in result.stdout.splitlines() if line.strip()]
    if not lines:
        raise LicensingError("Windows hardware identity is unavailable.")
    return str(machine_guid), lines[-1]


def _linux_identity() -> tuple[str, str]:
    machine_identity = ""
    for path in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            with open(path, encoding="ascii") as identity_file:
                machine_identity = identity_file.read().strip()
        except (OSError, UnicodeError):
            continue
        if machine_identity:
            break
    try:
        with open("/sys/class/dmi/id/product_uuid", encoding="ascii") as identity_file:
            hardware_identity = identity_file.read().strip()
    except (OSError, UnicodeError) as exc:
        raise LicensingError("Linux hardware identity is unavailable.") from exc
    return machine_identity, hardware_identity


def _macos_identity() -> tuple[str, str]:
    """Read the platform UUID and hardware serial from the local macOS host."""
    try:
        result = subprocess.run(
            ["/usr/sbin/ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
            check=True,
            capture_output=True,
            text=True,
            timeout=8,
        )
    except (OSError, UnicodeError, subprocess.SubprocessError) as exc:
        raise LicensingError("macOS hardware identity is unavailable.") from exc

    platform_uuid = re.search(r'"IOPlatformUUID"\\s*=\\s*"([^"]+)"', result.stdout)
    serial_number = re.search(r'"IOPlatformSerialNumber"\\s*=\\s*"([^"]+)"', result.stdout)
    if platform_uuid is None or serial_number is None:
        raise LicensingError("macOS hardware identity is unavailable.")
    return platform_uuid.group(1), serial_number.group(1)


def get_device_fingerprint() -> str:
    """Resolve the server host identity; browser/client-provided values are never trusted."""
    development_identity = getattr(settings, "LICENSE_DEVELOPMENT_IDENTITY", "")
    if settings.DEBUG and development_identity:
        return hashlib.sha256(
            b"DR-SAADAT-DEVELOPMENT-DEVICE-V1\n" + development_identity.encode("utf-8")
        ).hexdigest()

    operating_system = platform.system().lower()
    if operating_system == "windows":
        machine_identity, hardware_identity = _windows_identity()
        return create_device_fingerprint("windows", machine_identity, hardware_identity)
    if operating_system == "linux":
        machine_identity, hardware_identity = _linux_identity()
        return create_device_fingerprint("linux", machine_identity, hardware_identity)
    if operating_system == "darwin":
        machine_identity, hardware_identity = _macos_identity()
        return create_device_fingerprint("macos", machine_identity, hardware_identity)
    raise LicensingError("This operating system is not supported for device binding.")


def _installation() -> Installation:
    try:
        return Installation.objects.get(singleton_key=1)
    except Installation.DoesNotExist as exc:
        raise LicensingError("Clinic installation has not been provisioned.") from exc


def _locked_installation() -> Installation:
    try:
        return Installation.objects.select_for_update().get(singleton_key=1)
    except Installation.DoesNotExist as exc:
        raise LicensingError("Clinic installation has not been provisioned.") from exc


def _parse_datetime(value: object, field: str, *, nullable: bool = False) -> datetime | None:
    if value is None and nullable:
        return None
    if not isinstance(value, str) or len(value) > 40:
        raise LicensingError(f"{field} must be an ISO-8601 timestamp.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise LicensingError(f"{field} must be an ISO-8601 timestamp.") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise LicensingError(f"{field} must include a timezone.")
    return parsed.astimezone(UTC)


def _iso(value: datetime) -> str:
    return value.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _validate_license_payload(payload: dict[str, Any]) -> dict[str, Any]:
    required = {
        "version",
        "product",
        "license_id",
        "installation_id",
        "device_fingerprint",
        "revision",
        "issued_at",
        "not_before",
        "expires_at",
        "customer_name",
        "features",
        "previous_device_fingerprint",
        "support_challenge_id",
    }
    if set(payload) != required:
        raise LicensingError("License payload fields do not match the supported schema.")
    if type(payload["version"]) is not int or payload["version"] != 1:
        raise LicensingError("License version is unsupported.")
    if payload["product"] != LICENSE_PRODUCT:
        raise LicensingError("License product does not match this application.")
    try:
        license_id = str(uuid.UUID(str(payload["license_id"])))
        installation_id = str(uuid.UUID(str(payload["installation_id"])))
    except (ValueError, TypeError, AttributeError) as exc:
        raise LicensingError("License identifiers are invalid.") from exc
    if license_id != payload["license_id"] or installation_id != payload["installation_id"]:
        raise LicensingError("License identifiers must use canonical UUID notation.")
    if type(payload["revision"]) is not int or payload["revision"] < 1:
        raise LicensingError("License revision is invalid.")
    if not _is_fingerprint(payload["device_fingerprint"]):
        raise LicensingError("License device fingerprint is invalid.")
    previous = payload["previous_device_fingerprint"]
    if previous is not None and not _is_fingerprint(previous):
        raise LicensingError("Previous device fingerprint is invalid.")
    challenge_id = payload["support_challenge_id"]
    if challenge_id is not None:
        try:
            if str(uuid.UUID(str(challenge_id))) != challenge_id:
                raise ValueError
        except (ValueError, TypeError, AttributeError) as exc:
            raise LicensingError("Support challenge identifier is invalid.") from exc
    if not isinstance(payload["customer_name"], str) or len(payload["customer_name"]) > 120:
        raise LicensingError("License customer name is invalid.")
    features = payload["features"]
    if (
        not isinstance(features, list)
        or len(features) > 100
        or any(
            not isinstance(item, str)
            or re.fullmatch(r"[a-z][a-z0-9_.-]{0,63}", item) is None
            for item in features
        )
        or len(set(features)) != len(features)
    ):
        raise LicensingError("License feature list is invalid.")
    issued_at = _parse_datetime(payload["issued_at"], "issued_at")
    not_before = _parse_datetime(payload["not_before"], "not_before")
    expires_at = _parse_datetime(payload["expires_at"], "expires_at", nullable=True)
    assert issued_at is not None and not_before is not None
    if expires_at is not None and (
        expires_at <= issued_at or expires_at <= not_before
    ):
        raise LicensingError("License expiry must be later than its issue and start times.")
    return {
        **payload,
        "license_id_uuid": uuid.UUID(license_id),
        "installation_id_uuid": uuid.UUID(installation_id),
        "issued_at_dt": issued_at,
        "not_before_dt": not_before,
        "expires_at_dt": expires_at,
    }


def create_activation_request() -> dict[str, str | int]:
    installation = _installation()
    fingerprint = get_device_fingerprint()
    request_id = hashlib.sha256(
        (
            "DR-SAADAT-LICENSE-REQUEST-V1\n"
            + LICENSE_PRODUCT
            + "\n"
            + str(installation.installation_id)
            + "\n"
            + fingerprint
        ).encode("ascii")
    ).hexdigest()
    return {
        "version": 1,
        "product": LICENSE_PRODUCT,
        "installation_id": str(installation.installation_id),
        "device_fingerprint": fingerprint,
        "request_id": request_id,
    }


def _record_license_event(action: str, license_id: uuid.UUID, revision: int) -> None:
    record_event(
        action=action,
        module="licensing",
        object_type="license",
        object_id=str(license_id),
        after_data={"revision": revision},
        description="A signed offline license state transition was applied.",
    )


def _consume_transfer_authorization(
    *,
    challenge_id: str,
    installation: Installation,
    license_id: uuid.UUID,
    source_fingerprint: str,
    target_fingerprint: str,
    now: datetime,
) -> None:
    try:
        challenge_uuid = uuid.UUID(challenge_id)
        challenge = SupportChallenge.objects.select_for_update().get(
            challenge_id=challenge_uuid,
            installation=installation,
        )
    except (ValueError, SupportChallenge.DoesNotExist) as exc:
        raise LicensingError("A matching support transfer authorization is required.") from exc

    if (
        challenge.license_id != license_id
        or challenge.source_device_fingerprint != source_fingerprint
        or challenge.target_device_fingerprint != target_fingerprint
        or challenge.response_verified_at is None
        or challenge.authorization_consumed_at is not None
        or challenge.expires_at <= now
        or not isinstance(challenge.response_token, dict)
    ):
        raise LicensingError("Support transfer authorization is invalid, expired, or already used.")

    response, _ = _verify_envelope(
        challenge.response_token,
        key_setting="SUPPORT_PUBLIC_KEYS",
        domain=SUPPORT_DOMAIN,
    )
    response_issued_at = _parse_datetime(
        response.get("issued_at"),
        "issued_at",
        nullable=True,
    )
    response_expires_at = _parse_datetime(
        response.get("expires_at"),
        "expires_at",
        nullable=True,
    )
    if (
        response_issued_at is None
        or response_expires_at is None
        or response_issued_at < challenge.created_at - CLOCK_SKEW
        or response_issued_at > now + CLOCK_SKEW
        or response_expires_at <= now
        or response_expires_at > challenge.expires_at
        or response.get("version") != 1
        or response.get("product") != LICENSE_PRODUCT
        or response.get("challenge_id") != str(challenge.challenge_id)
        or response.get("installation_id") != str(installation.installation_id)
        or response.get("license_id") != str(license_id)
        or response.get("source_device_fingerprint") != source_fingerprint
        or response.get("target_device_fingerprint") != target_fingerprint
        or response.get("nonce") != challenge.nonce
        or response.get("action") != "transfer"
    ):
        raise LicensingError("Support transfer authorization does not match the challenge.")

    challenge.authorization_consumed_at = now
    challenge.save(update_fields=["authorization_consumed_at"])


@transaction.atomic
def activate_license(envelope: object) -> dict[str, Any]:
    installation = _locked_installation()
    fingerprint = get_device_fingerprint()
    payload_raw, key_id = _verify_envelope(
        envelope,
        key_setting="LICENSE_PUBLIC_KEYS",
        domain=LICENSE_DOMAIN,
    )
    payload = _validate_license_payload(payload_raw)
    now = timezone.now()
    if payload["installation_id_uuid"] != installation.installation_id:
        raise LicensingError("License belongs to another clinic installation.")
    if payload["device_fingerprint"] != fingerprint:
        raise LicensingError("License belongs to another device.")
    if payload["issued_at_dt"] > now + CLOCK_SKEW:
        raise LicensingError("License issue time is in the future.")
    if payload["not_before_dt"] > now + CLOCK_SKEW:
        raise LicensingError("License is not valid yet.")
    if payload["expires_at_dt"] is not None and payload["expires_at_dt"] <= now:
        raise LicensingError("License has expired.")

    state = LicenseState.objects.select_for_update().filter(installation=installation).first()
    is_transfer = False
    if state is not None and state.license_id is not None:
        same_license = state.license_id == payload["license_id_uuid"]
        if state.status == LicenseState.Status.REVOKED and same_license:
            raise LicensingError(
                "A revoked license cannot be reactivated with the same license ID."
            )
        if same_license and payload["revision"] <= state.revision:
            raise LicensingError("License revision is stale or has already been applied.")
        if not same_license and state.status != LicenseState.Status.REVOKED:
            raise LicensingError("An active license cannot be replaced by another license ID.")
        if state.device_fingerprint != fingerprint:
            is_transfer = True
            if payload["previous_device_fingerprint"] != state.device_fingerprint:
                raise LicensingError("Transfer source does not match the installed license.")
        elif payload["previous_device_fingerprint"] is not None:
            raise LicensingError("A transfer source was supplied for the already-bound device.")
    elif payload["previous_device_fingerprint"] is not None:
        is_transfer = True

    if is_transfer:
        challenge_id = payload["support_challenge_id"]
        source_fingerprint = payload["previous_device_fingerprint"]
        if not isinstance(challenge_id, str) or not isinstance(source_fingerprint, str):
            raise LicensingError("A signed support transfer authorization is required.")
        _consume_transfer_authorization(
            challenge_id=challenge_id,
            installation=installation,
            license_id=payload["license_id_uuid"],
            source_fingerprint=source_fingerprint,
            target_fingerprint=fingerprint,
            now=now,
        )
    elif payload["support_challenge_id"] is not None:
        raise LicensingError(
            "An unused support challenge cannot be attached to a normal activation."
        )

    if state is None:
        state = LicenseState(installation=installation)
    previous_status = state.status
    previous_license_id = state.license_id
    state.license_id = payload["license_id_uuid"]
    state.device_fingerprint = fingerprint
    state.revision = payload["revision"]
    state.license_token = envelope
    state.status = (
        LicenseState.Status.SUSPENDED
        if previous_status == LicenseState.Status.SUSPENDED
        else LicenseState.Status.ACTIVE
    )
    # Control revisions are scoped to a license revision. Old signed controls
    # cannot be replayed after renewal or transfer because they bind license_revision.
    state.control_token = None
    state.control_revision = 0
    state.last_seen_at = now
    state.save()
    action = (
        "license.transferred"
        if is_transfer
        else (
            "license.renewed"
            if previous_license_id == payload["license_id_uuid"]
            else "license.activated"
        )
    )
    _record_license_event(action, payload["license_id_uuid"], state.revision)
    return {
        "status": state.status,
        "license_id": str(state.license_id),
        "revision": state.revision,
        "expires_at": payload["expires_at"],
        "key_id": key_id,
    }


@transaction.atomic
def apply_license_control(envelope: object) -> dict[str, Any]:
    installation = _locked_installation()
    fingerprint = get_device_fingerprint()
    payload, key_id = _verify_envelope(
        envelope,
        key_setting="LICENSE_PUBLIC_KEYS",
        domain=CONTROL_DOMAIN,
    )
    required = {
        "version",
        "product",
        "license_id",
        "installation_id",
        "device_fingerprint",
        "license_revision",
        "revision",
        "action",
        "issued_at",
        "expires_at",
        "reason",
    }
    if (
        set(payload) != required
        or type(payload.get("version")) is not int
        or payload.get("version") != 1
        or payload.get("product") != LICENSE_PRODUCT
    ):
        raise LicensingError("License control payload schema is invalid.")
    try:
        license_id = uuid.UUID(str(payload["license_id"]))
        installation_id = uuid.UUID(str(payload["installation_id"]))
    except (ValueError, TypeError, AttributeError) as exc:
        raise LicensingError("License control identifiers are invalid.") from exc
    if (
        str(license_id) != payload["license_id"]
        or str(installation_id) != payload["installation_id"]
    ):
        raise LicensingError("License control identifiers must use canonical UUID notation.")
    issued_at = _parse_datetime(payload["issued_at"], "issued_at")
    expires_at = _parse_datetime(payload["expires_at"], "expires_at", nullable=True)
    assert issued_at is not None
    now = timezone.now()
    if (
        installation_id != installation.installation_id
        or payload["device_fingerprint"] != fingerprint
        or not _is_fingerprint(payload["device_fingerprint"])
        or issued_at > now + CLOCK_SKEW
        or (
            expires_at is not None
            and (expires_at <= now or expires_at <= issued_at)
        )
        or not isinstance(payload["reason"], str)
        or not payload["reason"].strip()
        or len(payload["reason"]) > 200
    ):
        raise LicensingError("License control does not match this installation or is expired.")
    if (
        type(payload["license_revision"]) is not int
        or payload["license_revision"] < 1
    ):
        raise LicensingError("License control license revision is invalid.")
    if type(payload["revision"]) is not int or payload["revision"] < 1:
        raise LicensingError("License control revision is invalid.")
    action = payload["action"]
    if action not in {"suspend", "resume", "revoke"}:
        raise LicensingError("License control action is unsupported.")

    state = LicenseState.objects.select_for_update().filter(installation=installation).first()
    if (
        state is None
        or state.license_id != license_id
        or state.device_fingerprint != fingerprint
        or payload["license_revision"] != state.revision
    ):
        raise LicensingError("No matching installed license revision was found.")
    if payload["revision"] <= state.control_revision:
        raise LicensingError("License control revision is stale or has already been applied.")
    if state.status == LicenseState.Status.REVOKED:
        raise LicensingError("A revoked license cannot be resumed or suspended.")
    if action == "resume" and state.status != LicenseState.Status.SUSPENDED:
        raise LicensingError("Only a suspended license can be resumed.")
    if action == "suspend" and state.status != LicenseState.Status.ACTIVE:
        raise LicensingError("Only an active license can be suspended.")

    state.status = {
        "suspend": LicenseState.Status.SUSPENDED,
        "resume": LicenseState.Status.ACTIVE,
        "revoke": LicenseState.Status.REVOKED,
    }[action]
    state.control_revision = payload["revision"]
    state.control_token = envelope
    state.save(update_fields=["status", "control_revision", "control_token", "updated_at"])
    audit_action = {
        "suspend": "license.suspended",
        "resume": "license.resumed",
        "revoke": "license.revoked",
    }[action]
    _record_license_event(audit_action, license_id, state.revision)
    return {
        "status": state.status,
        "license_id": str(license_id),
        "control_revision": state.control_revision,
        "key_id": key_id,
    }


@transaction.atomic
def create_support_challenge(
    *,
    license_id: str,
    source_device_fingerprint: str,
) -> dict[str, Any]:
    installation = _locked_installation()
    target_fingerprint = get_device_fingerprint()
    if (
        not _is_fingerprint(source_device_fingerprint)
        or source_device_fingerprint == target_fingerprint
    ):
        raise LicensingError("Transfer source fingerprint is invalid.")
    try:
        parsed_license_id = uuid.UUID(license_id)
    except (ValueError, TypeError, AttributeError) as exc:
        raise LicensingError("License identifier is invalid.") from exc

    now = timezone.now()
    ttl = int(getattr(settings, "LICENSE_SUPPORT_CHALLENGE_TTL_SECONDS", 1800))
    if not 60 <= ttl <= 3600:
        raise LicensingError("Support challenge lifetime configuration is invalid.")
    challenge = SupportChallenge.objects.create(
        installation=installation,
        license_id=parsed_license_id,
        source_device_fingerprint=source_device_fingerprint,
        target_device_fingerprint=target_fingerprint,
        nonce=secrets.token_urlsafe(32),
        expires_at=now + timedelta(seconds=ttl),
    )
    record_event(
        action="license.support_challenge_created",
        module="licensing",
        object_type="license_support_challenge",
        object_id=str(challenge.challenge_id),
        after_data={"action": "transfer", "license_id": str(parsed_license_id)},
        description="A short-lived one-time support transfer challenge was created.",
    )
    return {
        "version": 1,
        "product": LICENSE_PRODUCT,
        "challenge_id": str(challenge.challenge_id),
        "installation_id": str(installation.installation_id),
        "license_id": str(parsed_license_id),
        "source_device_fingerprint": source_device_fingerprint,
        "target_device_fingerprint": target_fingerprint,
        "nonce": challenge.nonce,
        "action": "transfer",
        "issued_at": _iso(now),
        "expires_at": _iso(challenge.expires_at),
    }


@transaction.atomic
def apply_support_response(envelope: object) -> dict[str, Any]:
    installation = _locked_installation()
    target_fingerprint = get_device_fingerprint()
    payload, key_id = _verify_envelope(
        envelope,
        key_setting="SUPPORT_PUBLIC_KEYS",
        domain=SUPPORT_DOMAIN,
    )
    required = {
        "version",
        "product",
        "challenge_id",
        "installation_id",
        "license_id",
        "source_device_fingerprint",
        "target_device_fingerprint",
        "nonce",
        "action",
        "issued_at",
        "expires_at",
    }
    if (
        set(payload) != required
        or type(payload.get("version")) is not int
        or payload.get("version") != 1
        or payload.get("product") != LICENSE_PRODUCT
    ):
        raise LicensingError("Support response payload schema is invalid.")
    try:
        challenge_uuid = uuid.UUID(str(payload["challenge_id"]))
        installation_id = uuid.UUID(str(payload["installation_id"]))
        license_id = uuid.UUID(str(payload["license_id"]))
    except (ValueError, TypeError, AttributeError) as exc:
        raise LicensingError("Support response identifiers are invalid.") from exc
    if (
        str(challenge_uuid) != payload["challenge_id"]
        or str(installation_id) != payload["installation_id"]
        or str(license_id) != payload["license_id"]
    ):
        raise LicensingError("Support response identifiers must use canonical UUID notation.")
    now = timezone.now()
    issued_at = _parse_datetime(payload["issued_at"], "issued_at")
    expires_at = _parse_datetime(payload["expires_at"], "expires_at")
    assert issued_at is not None and expires_at is not None
    if (
        installation_id != installation.installation_id
        or payload["target_device_fingerprint"] != target_fingerprint
        or not _is_fingerprint(payload["source_device_fingerprint"])
        or payload["action"] != "transfer"
        or issued_at > now + CLOCK_SKEW
        or expires_at <= now
        or expires_at <= issued_at
    ):
        raise LicensingError("Support response is not valid for this device or time window.")
    challenge = SupportChallenge.objects.select_for_update().filter(
        challenge_id=challenge_uuid,
        installation=installation,
    ).first()
    if (
        challenge is None
        or challenge.license_id != license_id
        or challenge.source_device_fingerprint != payload["source_device_fingerprint"]
        or challenge.target_device_fingerprint != target_fingerprint
        or challenge.nonce != payload["nonce"]
        or challenge.response_verified_at is not None
        or challenge.authorization_consumed_at is not None
        or challenge.expires_at <= now
        or issued_at < challenge.created_at - CLOCK_SKEW
        or expires_at > challenge.expires_at
    ):
        raise LicensingError("Support challenge is expired, mismatched, or already used.")

    challenge.response_verified_at = now
    challenge.response_token = envelope
    challenge.save(update_fields=["response_verified_at", "response_token"])
    record_event(
        action="license.support_response_verified",
        module="licensing",
        object_type="license_support_challenge",
        object_id=str(challenge.challenge_id),
        after_data={"action": "transfer", "license_id": str(license_id), "key_id": key_id},
        description="A signed one-time support transfer response was verified.",
    )
    return {
        "authorized": True,
        "action": "transfer",
        "challenge_id": str(challenge.challenge_id),
        "expires_at": _iso(challenge.expires_at),
    }


def get_license_status() -> dict[str, Any]:
    try:
        installation = _installation()
        fingerprint = get_device_fingerprint()
        state = LicenseState.objects.filter(installation=installation).first()
        if state is None or state.license_token is None or state.license_id is None:
            return {"status": "unlicensed", "licensed": False}
        payload_raw, _ = _verify_envelope(
            state.license_token,
            key_setting="LICENSE_PUBLIC_KEYS",
            domain=LICENSE_DOMAIN,
        )
        payload = _validate_license_payload(payload_raw)
        if (
            payload["license_id_uuid"] != state.license_id
            or payload["installation_id_uuid"] != installation.installation_id
            or payload["revision"] != state.revision
            or payload["device_fingerprint"] != state.device_fingerprint
        ):
            return {"status": "invalid", "licensed": False}
        if state.device_fingerprint != fingerprint:
            return {"status": "device_mismatch", "licensed": False}

        effective_status = state.status
        if state.control_token is not None:
            control, _ = _verify_envelope(
                state.control_token,
                key_setting="LICENSE_PUBLIC_KEYS",
                domain=CONTROL_DOMAIN,
            )
            if (
                control.get("version") != 1
                or control.get("product") != LICENSE_PRODUCT
                or control.get("installation_id") != str(installation.installation_id)
                or control.get("license_id") != str(state.license_id)
                or control.get("device_fingerprint") != fingerprint
                or control.get("license_revision") != state.revision
                or control.get("revision") != state.control_revision
                or control.get("action") not in {"suspend", "resume", "revoke"}
            ):
                return {"status": "invalid", "licensed": False}
            expected_status = {
                "suspend": LicenseState.Status.SUSPENDED,
                "resume": LicenseState.Status.ACTIVE,
                "revoke": LicenseState.Status.REVOKED,
            }.get(control.get("action"))
            if expected_status != state.status:
                return {"status": "invalid", "licensed": False}
            effective_status = expected_status
        elif state.status in {
            LicenseState.Status.SUSPENDED,
            LicenseState.Status.REVOKED,
        }:
            return {"status": state.status, "licensed": False}
        elif (
            state.status != LicenseState.Status.ACTIVE
            or state.control_revision != 0
        ):
            return {"status": "invalid", "licensed": False}

        now = timezone.now()
        if state.last_seen_at is not None and now < state.last_seen_at - CLOCK_SKEW:
            return {"status": "clock_rollback", "licensed": False}
        if payload["not_before_dt"] > now + CLOCK_SKEW:
            return {"status": "not_yet_valid", "licensed": False}
        expires_at = payload["expires_at_dt"]
        if expires_at is not None and expires_at <= now:
            return {"status": "expired", "licensed": False}
        if effective_status != LicenseState.Status.ACTIVE:
            return {"status": effective_status, "licensed": False}

        if state.last_seen_at is None or now - state.last_seen_at >= timedelta(hours=1):
            LicenseState.objects.filter(pk=state.pk).update(last_seen_at=now)
        return {
            "status": "active",
            "licensed": True,
            "license_id": str(state.license_id),
            "revision": state.revision,
            "expires_at": payload["expires_at"],
            "features": payload["features"],
        }
    except LicensingError:
        return {"status": "invalid", "licensed": False}
    except DatabaseError:
        return {"status": "unavailable", "licensed": False}
