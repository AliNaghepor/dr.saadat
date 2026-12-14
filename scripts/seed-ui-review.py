"""Synthetic clinic review records. Never execute against an installed clinic.

Run only after migrating a fresh, separately initialized PostgreSQL cluster:
  DJANGO_SETTINGS_MODULE=dr_saadat.config.test_settings
  TEST_DATABASE_URL=postgresql://saadat_ui_review:...@127.0.0.1:<non-default-port>/saadat_ui_review_test
  SAADAT_UI_REVIEW_CONFIRM=CREATE_SYNTHETIC_REVIEW
  python manage.py shell -c "exec(open('scripts/seed-ui-review.py', encoding='utf-8').read())"

This is a disposable data generator, not a production migration or fixture.
"""

import os
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.finance.models import PatientInstallmentPlan, PatientLedgerEntry
from dr_saadat.apps.identity.models import IdentityProfile, Role
from dr_saadat.apps.insurance.models import Insurer, Tariff, TariffCategory, TariffVersion
from dr_saadat.apps.organizations.models import Organization
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentItem
from dr_saadat.apps.workforce.models import Doctor, StaffMember


def assert_review_target():
    db = connection.settings_dict
    if (
        settings.SETTINGS_MODULE != "dr_saadat.config.test_settings"
        or os.environ.get("SAADAT_UI_REVIEW_CONFIRM") != "CREATE_SYNTHETIC_REVIEW"
        or db["NAME"] != "saadat_ui_review_test"
        or db["USER"] != "saadat_ui_review"
        or db["HOST"] != "127.0.0.1"
        or not str(db["PORT"]).isdigit()
        or int(db["PORT"]) == 5432
    ):
        raise RuntimeError("Refusing to seed: a dedicated local review database is required.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user, inet_server_port()")
        actual = cursor.fetchone()
    if actual != ("saadat_ui_review_test", "saadat_ui_review", int(db["PORT"])):
        raise RuntimeError("Connected database is not the isolated review target.")


def create_samples():
    assert_review_target()
    user_model = get_user_model()
    password = os.environ.get("SAADAT_UI_REVIEW_PASSWORD") or secrets.token_urlsafe(24)
    today = timezone.localdate()
    with transaction.atomic():
        # Refuse reruns and populated databases rather than deleting or overwriting records.
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(1935764836, 314)")
        for model in (
            user_model,
            Patient,
            Doctor,
            Appointment,
            TreatmentItem,
            PatientLedgerEntry,
            PatientInstallmentPlan,
            Tariff,
            Insurer,
            Organization,
            StaffMember,
        ):
            if model.objects.exists():
                raise RuntimeError(f"Review database is not empty: {model.__name__}")

        actor = user_model.objects.create_superuser(
            username="review-manager", email="review-manager@example.test", password=password
        )
        profile, _ = IdentityProfile.objects.get_or_create(user=actor)
        manager = Role.objects.filter(code="manager", is_active=True).first()
        if manager is not None:
            profile.roles.add(manager)
        audit = {"created_by": actor, "updated_by": actor}
        doctors = [
            Doctor.objects.create(
                first_name="پزشک",
                last_name=f"آزمایشی {i + 1}",
                specialty="دندان‌پزشکی",
                license_number=f"REVIEW-{i + 1}",
                **audit,
            )
            for i in range(3)
        ]
        organizations = [
            Organization.objects.create(
                name=f"سازمان آزمایشی {i + 1}", code=f"REVIEW-ORG-{i + 1}", **audit
            )
            for i in range(5)
        ]
        for i in range(10):
            StaffMember.objects.create(
                full_name=f"پرسنل آزمایشی {i + 1}", position_code="assistant", **audit
            )
        for i in range(5):
            Insurer.objects.create(
                name=f"بیمه آزمایشی {i + 1}", code=f"REVIEW-INS-{i + 1}", **audit
            )
        category = TariffCategory.objects.create(code="REVIEW", name="تعرفه آزمایشی", **audit)
        tariffs = []
        names = (
            "معاینه",
            "ترمیم",
            "جرم‌گیری",
            "عصب‌کشی",
            "روکش",
            "کشیدن دندان",
            "پولیش",
            "ترمیم کامپوزیت",
            "پانسمان",
            "ترمیم موقت",
        )
        for i, name in enumerate(names):
            tariff = Tariff.objects.create(
                code=f"REVIEW-{i + 1:02d}", name=f"{name} (آزمایشی)", category=category, **audit
            )
            price = 3_000_000 + i * 500_000
            TariffVersion.objects.create(
                tariff=tariff,
                version_number=1,
                price_rial=price,
                valid_from=today,
                created_by=actor,
            )
            tariffs.append((tariff, price))

        client = APIClient(HTTP_HOST="127.0.0.1")
        client.force_authenticate(actor)

        def call(path, data=None):
            response = client.get(path) if data is None else client.post(path, data, format="json")
            if response.status_code != (200 if data is None else 201):
                raise RuntimeError(
                    f"{path}: HTTP {response.status_code}: {getattr(response, 'data', '')}"
                )
            return response.data

        for i in range(30):
            doctor = doctors[i % len(doctors)]
            # North American fictional-use 555-0100 through 555-0199 numbers.
            patient = call(
                "/api/v1/patients/",
                {
                    "first_name": "بیمار",
                    "last_name": f"آزمایشی {i + 1:02d}",
                    "alternate_identifier": f"REVIEW-PATIENT-{i + 1:03d}",
                    "gender": "female" if i % 2 else "male",
                    "birth_date_jalali": f"13{60 + i:02d}/05/12",
                    "mobile": f"+1202555{100 + i:04d}",
                    "landline": f"+1202555{150 + i:04d}",
                    "address": "نشانی ساختگی برای تست نرم‌افزار",
                    "primary_doctor_id": str(doctor.pk),
                    "organization_id": organizations[i % len(organizations)].pk,
                    "initial_medical": {
                        "allergies": [{"substance": "حساسیت آزمایشی"}] if i % 3 == 0 else [],
                        "conditions": [{"name": "بیماری زمینه‌ای آزمایشی"}] if i % 3 == 1 else [],
                        "medications": [{"name": "داروی آزمایشی"}] if i % 3 == 2 else [],
                    },
                },
            )
            patient_id = patient["id"]
            # Three non-overlapping bookings per patient including today's date.
            slot = i // len(doctors)
            for offset in (0, 1, 5):
                call(
                    "/api/v1/appointments/",
                    {
                        "patient_id": patient_id,
                        "doctor_id": str(doctor.pk),
                        "appointment_date": (today + timedelta(days=offset)).isoformat(),
                        "start_time": f"{9 + slot // 2:02d}:{30 * (slot % 2):02d}",
                        "duration_minutes": 20,
                        "reason": "نوبت آزمایشی",
                    },
                )
            for j in range(2):
                tariff, price = tariffs[(i + j) % len(tariffs)]
                call(
                    "/api/v1/treatments/sessions/",
                    {
                        "patient_id": patient_id,
                        "initial_item": {
                            "doctor_id": str(doctor.pk),
                            "tariff_reference_id": str(tariff.pk),
                            "patient_share": str(price),
                            "insurance_share": "0",
                            "tooth_links": [{"fdi_code": ("16", "26")[j]}],
                        },
                    },
                )
            if i % 3 == 0:
                base = f"/api/v1/patients/{patient_id}/installments/"
                capacity = call(base + "capacity/")["non_installment_debt_rial"]
                if capacity < 6:
                    raise RuntimeError("Treatment registration did not create ordinary debt.")
                principal = capacity * 3 // 4
                created = call(
                    base + "create/",
                    {
                        "principal_rial": principal,
                        "creation_key": f"review-plan-{i}",
                        "due_dates": [
                            (today + timedelta(days=30 * n)).isoformat() for n in (1, 2, 3)
                        ],
                        "notes": "طرح آزمایشی بدهی تجمیعی",
                    },
                )
                plan = PatientInstallmentPlan.objects.get(pk=created["plan_id"])
                revision = plan.revisions.get(revision_number=1)
                first = revision.installments.get(sequence=1)
                call(
                    base + f"{plan.pk}/pay/",
                    {
                        "revision_id": str(revision.pk),
                        "installment_id": str(first.pk),
                        "cash_amount_rial": first.remaining_amount_rial,
                        "card_amount_rial": 0,
                        "source_key": f"review-payment-{i}",
                    },
                )
        assert Patient.objects.count() == 30
        assert Appointment.objects.count() == 90
        assert TreatmentItem.objects.count() == 60
        assert PatientInstallmentPlan.objects.count() == 10

    print("Synthetic review data created: 30 patients, 90 appointments, 60 treatments,")
    print("10 installment plans and payments, 10 tariffs, 10 staff, 5 organizations, 5 insurers.")
    print("Local review account: review-manager")
    if not os.environ.get("SAADAT_UI_REVIEW_PASSWORD"):
        print(f"Temporary review password: {password}")


create_samples()
