from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from dr_saadat.apps.clinic.models import ClinicProfile, Installation
from dr_saadat.apps.clinic.validators import validate_clinic_timezone


class InstallationModelTests(TestCase):
    def test_installation_has_stable_uuid(self) -> None:
        installation = Installation.objects.create()
        self.assertIsNotNone(installation.installation_id)
        self.assertEqual(installation.singleton_key, 1)

    def test_database_rejects_a_second_installation(self) -> None:
        Installation.objects.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Installation.objects.create()

    def test_installation_cannot_be_deleted_through_instance(self) -> None:
        installation = Installation.objects.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            installation.delete()
        self.assertTrue(Installation.objects.filter(pk=installation.pk).exists())

    def test_installation_cannot_be_deleted_through_queryset(self) -> None:
        installation = Installation.objects.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Installation.objects.filter(pk=installation.pk).delete()
        self.assertTrue(Installation.objects.filter(pk=installation.pk).exists())

    def test_database_rejects_non_singleton_key(self) -> None:
        installation = Installation.objects.create()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Installation.objects.filter(pk=installation.pk).update(singleton_key=2)


class ClinicProfileModelTests(TestCase):
    def test_profile_is_bound_to_its_installation(self) -> None:
        installation = Installation.objects.create()
        profile = ClinicProfile.objects.create(
            installation=installation,
            name="کلینیک دکتر سعادت",
            responsible_doctor_name="دکتر سعادت",
            timezone="Asia/Tehran",
        )
        self.assertEqual(profile.installation_id, installation.pk)
        self.assertEqual(installation.clinic_profile, profile)

    def test_one_profile_per_installation(self) -> None:
        installation = Installation.objects.create()
        ClinicProfile.objects.create(installation=installation, name="Clinic A")
        with self.assertRaises(IntegrityError), transaction.atomic():
            ClinicProfile.objects.create(installation=installation, name="Clinic B")

    def test_timezone_validator_accepts_iana_timezone(self) -> None:
        validate_clinic_timezone("Europe/Berlin")

    def test_timezone_validator_rejects_unknown_timezone(self) -> None:
        with self.assertRaises(ValidationError):
            validate_clinic_timezone("Not/A-Timezone")
