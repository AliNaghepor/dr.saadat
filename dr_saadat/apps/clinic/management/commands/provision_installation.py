from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from dr_saadat.apps.clinic.models import ClinicProfile, Installation


class Command(BaseCommand):
    """Create the installation identity and its clinic profile atomically."""

    help = "Provision this database for one clinic."

    def add_arguments(self, parser):
        parser.add_argument("--name", required=True, help="Clinic name")
        parser.add_argument("--responsible-doctor-name", default="")
        parser.add_argument("--address", default="")
        parser.add_argument("--phone-number", default="")
        parser.add_argument("--timezone", default="Asia/Tehran")

    def handle(self, *args, **options):
        try:
            with transaction.atomic():
                installation = Installation.objects.order_by("pk").first()
                if installation is not None:
                    if ClinicProfile.objects.filter(installation=installation).exists():
                        raise CommandError(
                            "This database is already provisioned for a clinic."
                        )
                    self.stdout.write(
                        self.style.WARNING(
                            "Completing provisioning for the existing installation."
                        )
                    )
                else:
                    installation = Installation.objects.create()

                profile = ClinicProfile(
                    installation=installation,
                    name=options["name"],
                    responsible_doctor_name=options["responsible_doctor_name"],
                    address=options["address"],
                    phone_number=options["phone_number"],
                    timezone=options["timezone"],
                )
                profile.full_clean()
                profile.save()
        except (IntegrityError, ValidationError) as exc:
            raise CommandError(
                "Installation provisioning conflicted with an existing database state."
            ) from exc

        self.stdout.write(
            self.style.SUCCESS(
                f"Clinic '{profile.name}' provisioned "
                f"(installation ID: {installation.installation_id})."
            )
        )
