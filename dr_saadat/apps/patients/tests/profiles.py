from django.contrib.auth import get_user_model

from dr_saadat.apps.patients.models import PatientOption
from dr_saadat.apps.workforce.models import Doctor


def complete_profile() -> dict[str, str]:
    PatientOption.objects.get_or_create(
        category="marital_status", value="single", defaults={"label": "مجرد"}
    )
    return {
        "gender": "male",
        "birth_date_jalali": "1375/01/15",
        "mobile": "09120000000",
        "landline": "02100000000",
        "address": "نشانی آزمایشی",
        "marital_status": "single",
    }


def complete_creation_profile() -> dict[str, str]:
    actor = get_user_model().objects.order_by("pk").first()
    assert actor is not None
    doctor, _ = Doctor.objects.get_or_create(
        first_name="Fixture",
        last_name="Primary Doctor",
        defaults={"created_by": actor, "updated_by": actor},
    )
    return {**complete_profile(), "primary_doctor_id": str(doctor.pk)}
