from dr_saadat.apps.clinic.models import ClinicProfile


def current_clinic_id() -> str:
    """Return the clinic profile identifier for this single-clinic installation."""
    clinic_id = ClinicProfile.objects.order_by("pk").values_list("pk", flat=True).first()
    return str(clinic_id) if clinic_id is not None else ""
