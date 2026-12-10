from dr_saadat.apps.patients.models import PatientOption


def complete_profile() -> dict[str, str]:
    PatientOption.objects.get_or_create(
        category="marital_status", value="single", defaults={"label": "مجرد"}
    )
    return {
        "gender": "male", "birth_date_jalali": "1375/01/15", "mobile": "09120000000",
        "landline": "02100000000", "address": "نشانی آزمایشی", "marital_status": "single",
    }
