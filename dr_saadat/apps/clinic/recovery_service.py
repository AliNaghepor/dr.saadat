"""Internal manager recovery operation, not exposed to HTTP or the renderer.

Requires a separately approved vendor recovery key set and token lifetime.
The caller must run within the trusted Host boundary. A recovery artifact
cannot replace or extend the currently valid commercial license.
"""

import os
from collections.abc import Mapping
from datetime import timedelta

from django.contrib.auth import get_user_model, password_validation
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.license_host import _decode_key, check_host_license, configured_anchor
from dr_saadat.apps.clinic.license_state import _open, _stored_time
from dr_saadat.apps.clinic.models import Installation, ManagerRecoveryReceipt
from dr_saadat.apps.clinic.recovery_artifact import verify_manager_recovery
from dr_saadat.apps.identity.models import IdentityProfile, Role

User = get_user_model()


def recover_existing_manager(
    artifact: bytes,
    new_password: str,
    *,
    recovery_public_keys: Mapping[str, bytes],
    maximum_lifetime: timedelta,
) -> None:
    """Change only the password of the signed, existing, active manager.

    The receipt, audit event and password change are committed together.
    Full database rollback protection still requires an external anchor.
    """
    if not isinstance(new_password, str) or not 8 <= len(new_password) <= 128:
        raise LicenseArtifactError("invalid_new_password")
    license = check_host_license()
    try:
        state_key = _decode_key(os.environ.get("DR_LICENSE_STATE_KEY"))
    except ValueError as exc:
        raise LicenseArtifactError("host_license_configuration_unavailable") from exc

    with transaction.atomic(durable=True):
        installation = Installation.objects.select_for_update().first()
        if installation is None or installation.installation_id != license.installation_id:
            raise LicenseArtifactError("binding_mismatch")
        configured_anchor().assert_matches(installation.installation_id, installation.license_state)
        record = _open(installation, state_key)
        if record is None or record["digest"] != license.payload_digest:
            raise LicenseArtifactError("license_state_changed")
        effective = max(timezone.now(), _stored_time(record["observed"]))
        if license.access_valid_until is None or effective >= license.access_valid_until:
            raise LicenseArtifactError("license_expired")
        recovery = verify_manager_recovery(
            artifact,
            public_keys=recovery_public_keys,
            installation_id=installation.installation_id,
            effective_time=effective,
            maximum_lifetime=maximum_lifetime,
        )
        if ManagerRecoveryReceipt.objects.filter(nonce=recovery.nonce).exists():
            raise LicenseArtifactError("recovery_already_consumed")
        user = User.objects.select_for_update().filter(pk=recovery.user_id).first()
        if (
            user is None
            or user.username != recovery.username
            or not user.is_active
            or user.is_superuser
            or user.is_staff
        ):
            raise LicenseArtifactError("recovery_target_unavailable")
        profile = IdentityProfile.objects.select_for_update().filter(user=user).first()
        if profile is None or profile.is_locked:
            raise LicenseArtifactError("recovery_target_unavailable")
        manager = Role.objects.select_for_update().filter(code="manager", is_active=True).first()
        if manager is None or not profile.roles.filter(pk=manager.pk).exists():
            raise LicenseArtifactError("recovery_target_unavailable")
        try:
            password_validation.validate_password(new_password, user=user)
        except ValidationError as exc:
            raise LicenseArtifactError("invalid_new_password") from exc
        if user.check_password(new_password):
            raise LicenseArtifactError("password_unchanged")
        user.set_password(new_password)
        user.save(update_fields=["password"])
        # Django rejects old session auth hashes after a password change.
        # Account lock/status, roles and must-change-password state are unchanged.
        ManagerRecoveryReceipt.objects.create(
            nonce=recovery.nonce,
            installation=installation,
            target_user_id=user.pk,
            artifact_digest=recovery.digest,
            support_case=recovery.support_case,
        )
        record_event(
            action="identity.manager.password_recovered",
            module="identity",
            object_type="user",
            object_id=str(user.pk),
            after_data={
                "recovery_nonce": str(recovery.nonce),
                "support_case": recovery.support_case,
            },
        )
