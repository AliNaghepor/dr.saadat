"""Local synthetic UI review only. Never import from the installed application."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from types import ModuleType

if (
    os.environ.get("DJANGO_SETTINGS_MODULE") != "dr_saadat.config.test_settings"
    or os.environ.get("SAADAT_UI_REVIEW_CONFIRM") != "CREATE_SYNTHETIC_REVIEW"
):
    raise SystemExit("Refusing to start outside the explicit synthetic review environment.")

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import django

django.setup()

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection, transaction
from django.core.wsgi import get_wsgi_application
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.http import require_safe
from waitress import serve

from dr_saadat.apps.clinic.models import ClinicProfile, Installation
from dr_saadat.apps.patients.models import Patient
from dr_saadat.config.urls import urlpatterns as application_urls


def verify_target() -> None:
    db = connection.settings_dict
    if (
        db["NAME"] != "saadat_ui_review_test"
        or db["USER"] != "saadat_ui_review"
        or db["HOST"] != "127.0.0.1"
        or not str(db["PORT"]).isdigit()
        or int(db["PORT"]) == 5432
        or set(settings.ALLOWED_HOSTS) != {"127.0.0.1"}
    ):
        raise RuntimeError("Not the dedicated loopback review database.")
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database(), current_user, inet_server_port()")
        if cursor.fetchone() != (db["NAME"], db["USER"], int(db["PORT"])):
            raise RuntimeError("Unexpected database identity.")
    if (
        Patient.objects.count() != 30
        or Patient.objects.exclude(alternate_identifier__startswith="REVIEW-PATIENT-").exists()
        or list(get_user_model().objects.values_list("username", flat=True)) != ["review-manager"]
    ):
        raise RuntimeError("Only the newly seeded synthetic dataset is supported.")


verify_target()
with transaction.atomic():
    if Installation.objects.exists() or ClinicProfile.objects.exists():
        raise RuntimeError("Review provisioning requires a fresh installation.")
    installation = Installation.objects.create(setup_state="complete")
    ClinicProfile.objects.create(
        installation=installation,
        name="مطب آزمایشی — اطلاعات ساختگی",
        responsible_doctor_name="پزشک آزمایشی",
    )
installation_id = str(installation.installation_id)


@require_safe
def review_license_fixture(request):
    # This response is a fixture for UI review, not a signed license.
    # Production URL configuration and license verification remain unchanged.
    response = JsonResponse({
        "licensed": True,
        "read_only": False,
        "reason": "synthetic_ui_review",
        "installation_id": installation_id,
    })
    response["Cache-Control"] = "no-store"
    return response


review_urls = ModuleType("_saadat_synthetic_review_urls")
review_urls.urlpatterns = [
    path("api/v1/license/status/", review_license_fixture),
    *application_urls,
]
sys.modules[review_urls.__name__] = review_urls
settings.ROOT_URLCONF = review_urls.__name__
# Trust only the fixed local review frontend, after verifying the synthetic database.
# Do not relax the production settings parser or disable CSRF middleware.
settings.CSRF_TRUSTED_ORIGINS = ["http://127.0.0.1:15317"]
# Ports share browser cookies: use names distinct from installed clinic sessions.
settings.SESSION_COOKIE_NAME = "saadat_synthetic_review_session"
settings.CSRF_COOKIE_NAME = "saadat_synthetic_review_csrf"
port = int(sys.argv[1])
if not 1024 <= port <= 65535 or port in (5432, 8000, 10870):
    raise RuntimeError("Unsafe review API port.")
print("Synthetic review API only; licensing fixture is not a production license.", flush=True)
serve(get_wsgi_application(), host="127.0.0.1", port=port, threads=4)
