from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from dr_saadat.apps.clinic.models import ClinicProfile, Installation


class ProvisionInstallationCommandTests(TestCase):
    def test_provisions_installation_and_profile_atomically(self) -> None:
        output = StringIO()

        call_command(
            "provision_installation",
            name="کلینیک دکتر سعادت",
            responsible_doctor_name="دکتر سعادت",
            address="تهران",
            phone_number="02112345678",
            timezone="Asia/Tehran",
            stdout=output,
        )

        installation = Installation.objects.get()
        profile = ClinicProfile.objects.get()
        self.assertEqual(profile.installation, installation)
        self.assertEqual(profile.name, "کلینیک دکتر سعادت")
        self.assertEqual(profile.responsible_doctor_name, "دکتر سعادت")
        self.assertEqual(profile.address, "تهران")
        self.assertEqual(profile.phone_number, "02112345678")
        self.assertIn(str(installation.installation_id), output.getvalue())

    def test_refuses_to_provision_an_already_configured_database(self) -> None:
        installation = Installation.objects.create()
        ClinicProfile.objects.create(installation=installation, name="Clinic A")

        with self.assertRaisesMessage(CommandError, "already provisioned"):
            call_command("provision_installation", name="Clinic B")

        self.assertEqual(Installation.objects.count(), 1)
        self.assertEqual(ClinicProfile.objects.count(), 1)
        self.assertEqual(ClinicProfile.objects.get().name, "Clinic A")

    def test_completes_an_existing_installation_without_profile(self) -> None:
        installation = Installation.objects.create()

        call_command("provision_installation", name="Clinic A", stdout=StringIO())

        self.assertEqual(Installation.objects.count(), 1)
        self.assertEqual(ClinicProfile.objects.get().installation, installation)

    def test_invalid_timezone_rolls_back_new_installation(self) -> None:
        with self.assertRaises(CommandError):
            call_command(
                "provision_installation",
                name="Clinic A",
                timezone="Not/A-Timezone",
            )

        self.assertEqual(Installation.objects.count(), 0)
        self.assertEqual(ClinicProfile.objects.count(), 0)
