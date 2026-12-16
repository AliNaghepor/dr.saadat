import base64
from io import BytesIO

import pytest
from django.contrib.auth import get_user_model
from PIL import Image
from rest_framework.test import APIClient

from dr_saadat.apps.audit.models import AuditEvent
from dr_saadat.apps.clinic.models import ClinicProfile, Installation
from dr_saadat.apps.identity.models import IdentityProfile, PermissionCode, Role


@pytest.mark.django_db
def test_clinic_profile_read_and_permission_checked_audited_update() -> None:
    installation, _ = Installation.objects.get_or_create(singleton_key=1)
    ClinicProfile.objects.get_or_create(
        installation=installation, defaults={"name": "Original clinic"}
    )
    user = get_user_model().objects.create_user(username="settings-profile-test")
    profile = IdentityProfile.objects.create(user=user)
    client = APIClient()
    client.force_authenticate(user=user)
    path = "/api/v1/clinic/profile/"
    assert client.get(path).status_code == 200
    assert client.patch(path, {"name": "Denied"}, format="json").status_code == 403
    assert client.patch(path, {"logo": {"remove": True}}, format="json").status_code == 403
    role = Role.objects.create(code="test_profile_settings", name="Settings test")
    role.permissions.set(PermissionCode.objects.filter(code="settings.manage"))
    profile.roles.add(role)
    # Re-fetch the user to avoid any permission cache retained by the test client.
    client.force_authenticate(user=get_user_model().objects.get(pk=user.pk))
    response = client.patch(
        path, {"name": "Updated clinic", "responsible_doctor_name": "Test doctor"}, format="json"
    )
    assert response.status_code == 200
    assert response.data["name"] == "Updated clinic"
    assert ClinicProfile.objects.get(installation=installation).name == "Updated clinic"
    event = AuditEvent.objects.get(action="clinic.profile.updated", actor_id=user.pk)
    assert event.after_data == {"changed_fields": ["name", "responsible_doctor_name"]}
    assert "Updated clinic" not in str(event.before_data)
    assert client.patch(path, {"name": ""}, format="json").status_code == 400
    assert ClinicProfile.objects.get(installation=installation).name == "Updated clinic"

    for fmt in ("png", "jpeg", "webp"):
        stream = BytesIO()
        Image.new("RGB", (25, 25), "blue").save(stream, fmt.upper())
        image = "data:image/" + fmt + ";base64," + base64.b64encode(stream.getvalue()).decode()
        payload = {"name": "test." + fmt, "data": image}
        result = client.patch(path, {"logo": payload}, format="json")
        assert result.status_code == 200
        assert result.data["logo"].startswith("data:image/png;base64,")
        assert client.get(path).data["logo"] == result.data["logo"]
        assert (
            client.patch(
                path, {"logo": {"name": "../a." + fmt, "data": image}}, format="json"
            ).status_code
            == 400
        )
    stream = BytesIO()
    Image.new("RGB", (2049, 1)).save(stream, "PNG")
    wide = "data:image/png;base64," + base64.b64encode(stream.getvalue()).decode()
    for bad in (
        {"name": "oversize.png", "data": wide},
        {"name": "fake.png", "data": image},
        {"name": "bad.svg", "data": image},
        {"name": "evil.png", "data": "data:image/png;base64,TVqQ"},
        {"name": "large.png", "data": "a" * 1400001},
    ):
        assert client.patch(path, {"logo": bad}, format="json").status_code == 400
    assert client.get(path).data["logo"] == result.data["logo"]
    assert client.patch(path, {"logo": {"remove": True}}, format="json").data["logo"] is None
    assert AuditEvent.objects.filter(
        actor_id=user.pk, after_data={"changed_fields": ["logo"]}
    ).exists()
