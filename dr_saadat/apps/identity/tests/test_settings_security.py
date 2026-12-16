from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any

import pytest
from django.contrib.auth import get_user_model
from django.db import connections
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.identity.models import IdentityProfile, Role

User = get_user_model()


@pytest.mark.django_db
@pytest.mark.parametrize("theme", ["dark", "cobalt-clinic"])
def test_personal_settings_are_scoped_validated_and_audited(theme: str) -> None:
    first, second = [User.objects.create_user(username=name) for name in ("one", "two")]
    for user in (first, second):
        IdentityProfile.objects.create(user=user)
    path = "/api/v1/auth/preferences/"
    client = APIClient()
    assert client.get(path).status_code in (401, 403)
    client.force_authenticate(user=first)
    for body in ({"user": second.pk}, {"theme": "unknown"}, {}, {"theme": "dark", "roles": []}):
        assert client.patch(path, body, format="json").status_code == 400
    assert client.patch(path, {"theme": theme}, format="json").status_code == 200
    other = APIClient()
    other.force_authenticate(user=first)
    assert other.get(path).data == {"theme": theme}
    other.force_authenticate(user=second)
    assert other.get(path).data == {"theme": "royal-navy"}
    assert (
        AuditEvent.objects.filter(actor=first, action="identity.preferences.updated").count() == 1
    )
    assert (
        client.put(
            "/api/v1/treatments/preferences/dental-notation/", {"notation": "palmer"}, format="json"
        ).status_code
        == 200
    )
    assert AuditEvent.objects.filter(
        actor=first, action="identity.dental_notation.updated"
    ).exists()


@pytest.mark.django_db
def test_backup_summary_does_not_disclose_private_files(settings: Any, tmp_path: Path) -> None:
    settings.BACKUP_STORAGE_ROOT = tmp_path
    (tmp_path / "private.drsb").write_bytes(b"placeholder")
    (tmp_path / "ignore.tmp").touch()
    path = "/api/v1/clinic/backup-status/"
    client = APIClient()
    client.force_authenticate(user=User.objects.create_user(username="ordinary"))
    assert client.get(path).status_code == 403
    client.force_authenticate(user=User.objects.create_user(username="root", is_superuser=True))
    response = client.get(path)
    assert response.data["count"] == 1 and response.data["latest_modified"]
    assert b"private" not in response.content
    settings.BACKUP_STORAGE_ROOT = tmp_path / "absent"
    assert client.get(path).data["available"] is False


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("operation", ["lock", "deactivate", "roles"])
def test_concurrent_requests_preserve_last_clinic_manager(operation: str) -> None:
    role, _ = Role.objects.get_or_create(code="manager", defaults={"name": "Manager"})
    actor = User.objects.create_user(username="system", is_superuser=True)
    ids = []
    for username in ("first", "second"):
        user = User.objects.create_user(username=username)
        IdentityProfile.objects.create(user=user).roles.add(role)
        ids.append(user.pk)
    barrier = Barrier(2)

    def change(pk: int) -> int:
        try:
            client = APIClient()
            client.force_authenticate(user=User.objects.get(pk=actor.pk))
            path = f"/api/v1/admin/identity/users/{pk}/{operation}/"
            barrier.wait(timeout=10)
            if operation == "roles":
                return int(client.put(path, {"role_ids": []}, format="json").status_code)
            return int(client.post(path, {}, format="json").status_code)
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(change, ids))
    assert results[0] in (200, 204) and results[1] == 403
    assert (
        IdentityProfile.objects.filter(roles=role, is_locked=False, user__is_active=True).count()
        == 1
    )
    last = IdentityProfile.objects.get(roles=role, is_locked=False, user__is_active=True)
    client = APIClient()
    client.force_authenticate(user=actor)
    refusal = client.post(f"/api/v1/admin/identity/users/{last.user_id}/lock/", {}, format="json")
    assert refusal.status_code == 403
    assert refusal.data["error"]["details"][0]["code"] == "last_manager"
    assert (
        client.patch(
            f"/api/v1/admin/identity/roles/{role.pk}/", {"is_active": False}, format="json"
        ).status_code
        == 403
    )


@pytest.mark.django_db
def test_backup_inventory_distinguishes_missing_stale_recent_and_clock_mismatch(
    settings: Any, tmp_path: Path
) -> None:
    import os
    from time import time

    settings.BACKUP_STORAGE_ROOT = tmp_path
    client = APIClient()
    client.force_authenticate(user=User.objects.create_superuser(username="backup-freshness-owner"))
    url = "/api/v1/clinic/backup-status/"
    assert client.get(url).data["freshness"] == "missing"
    archive = tmp_path / "synthetic.drsb"
    archive.write_bytes(b"placeholder-not-a-verified-backup")
    for delta, expected in ((-90000, "stale"), (-3600, "recent"), (3600, "clock_mismatch")):
        stamp = time() + delta
        os.utime(archive, (stamp, stamp))
        result = client.get(url)
        assert result.status_code == 200
        assert result.data["freshness"] == expected
        assert "no-store" in result["Cache-Control"]
        assert "verified" not in result.data
        assert b"synthetic.drsb" not in result.content
