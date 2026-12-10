import pytest
from django.contrib.auth import get_user_model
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
