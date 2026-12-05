"""Environment-driven Django settings for the clinic API."""

from __future__ import annotations

import base64
import json
import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parents[2]


def _validate_secret(value: str, *, name: str) -> str:
    invalid_format = (
        len(value) < 50
        or not value.isascii()
        or not value.isprintable()
        or any(character.isspace() or character == "," for character in value)
    )
    known_placeholder = value.lower().startswith(
        ("replace-with-", "change-me", "your-secret", "example-secret", "django-insecure")
    )
    if invalid_format or known_placeholder or len(set(value)) < 16:
        raise ImproperlyConfigured(
            f"{name} must be at least 50 printable ASCII characters and must not be a placeholder or low-diversity value."
        )
    return value


def _required_secret_key() -> str:
    return _validate_secret(os.environ.get("DJANGO_SECRET_KEY", ""), name="DJANGO_SECRET_KEY")


def _secret_key_fallbacks(current_key: str) -> list[str]:
    raw_value = os.environ.get("DJANGO_SECRET_KEY_FALLBACKS", "")
    if not raw_value:
        return []

    values = raw_value.split(",")
    if any(not value or value != value.strip() for value in values):
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY_FALLBACKS must be a comma-separated list without empty entries."
        )

    validated = [_validate_secret(value, name="DJANGO_SECRET_KEY_FALLBACKS") for value in values]
    if len(set(validated)) != len(validated) or current_key in validated:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY_FALLBACKS must contain unique keys different from DJANGO_SECRET_KEY."
        )
    return validated


def _boolean(name: str, default: bool) -> bool:
    raw_value = os.environ.get(name, str(default)).strip().lower()
    true_values = {"1", "true", "yes", "on"}
    false_values = {"0", "false", "no", "off"}
    if raw_value in true_values:
        return True
    if raw_value in false_values:
        return False
    raise ImproperlyConfigured(f"{name} must be a boolean (true/false, 1/0, yes/no, on/off).")


def _allowed_hosts(*, debug: bool) -> list[str]:
    raw_value = os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost")
    values = [host.strip() for host in raw_value.split(",")]
    if not raw_value.strip() or any(not host for host in values):
        raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS must contain a comma-separated host list.")
    if any(any(character.isspace() for character in host) for host in values):
        raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS entries cannot contain whitespace.")
    if any("/" in host or "://" in host for host in values):
        raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS entries must be host names, not URLs.")
    if "*" in values and not debug:
        raise ImproperlyConfigured(
            "DJANGO_ALLOWED_HOSTS cannot contain '*' when DJANGO_DEBUG is false."
        )
    return list(dict.fromkeys(values))


def _trusted_origins() -> list[str]:
    """Parse explicit CSRF trusted origins without accepting URL paths or credentials."""
    raw_value = os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "")
    if not raw_value.strip():
        return []

    values = [origin.strip() for origin in raw_value.split(",")]
    if any(not origin for origin in values):
        raise ImproperlyConfigured("DJANGO_CSRF_TRUSTED_ORIGINS must not contain empty entries.")

    for origin in values:
        try:
            parsed = urlsplit(origin)
            port = parsed.port
        except ValueError as exc:
            raise ImproperlyConfigured(
                "DJANGO_CSRF_TRUSTED_ORIGINS contains a malformed origin or port."
            ) from exc

        if (
            parsed.scheme not in {"http", "https"}
            or (not DEBUG and parsed.scheme != "https")
            or not parsed.hostname
            or "*" in parsed.hostname
            or not parsed.netloc
            or parsed.path
            or "?" in origin
            or "#" in origin
            or parsed.username is not None
            or parsed.password is not None
            or any(character.isspace() for character in origin)
            or (port is not None and not 1 <= port <= 65535)
        ):
            raise ImproperlyConfigured(
                "DJANGO_CSRF_TRUSTED_ORIGINS entries must be plain origins; production origins must use HTTPS."
            )

    return list(dict.fromkeys(values))


def _calendar_public_keys() -> dict[str, str]:
    """Load public trust anchors for signed offline calendar packages."""
    raw_value = os.environ.get("APPOINTMENT_CALENDAR_PUBLIC_KEYS", "{}")
    try:
        value = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise ImproperlyConfigured(
            "APPOINTMENT_CALENDAR_PUBLIC_KEYS must be a JSON object."
        ) from exc
    if not isinstance(value, dict) or any(
        not isinstance(key, str) or not key or len(key) > 64 or not isinstance(public_key, str)
        for key, public_key in value.items()
    ):
        raise ImproperlyConfigured(
            "APPOINTMENT_CALENDAR_PUBLIC_KEYS must map key IDs to Base64 public keys."
        )
    return value


def _ed25519_public_keys(name: str) -> dict[str, str]:
    """Load a key-id map of raw Ed25519 public keys; private keys are never accepted."""
    raw_value = os.environ.get(name, "{}")
    try:
        value = json.loads(raw_value)
    except json.JSONDecodeError as exc:
        raise ImproperlyConfigured(f"{name} must be a JSON object.") from exc
    if not isinstance(value, dict):
        raise ImproperlyConfigured(f"{name} must map key IDs to Base64 public keys.")
    decoded_keys: set[bytes] = set()
    for key_id, encoded_key in value.items():
        if (
            not isinstance(key_id, str)
            or not key_id
            or len(key_id) > 64
            or not isinstance(encoded_key, str)
        ):
            raise ImproperlyConfigured(f"{name} contains an invalid key entry.")
        try:
            decoded = base64.b64decode(encoded_key, validate=True)
        except ValueError as exc:
            raise ImproperlyConfigured(f"{name} contains invalid Base64.") from exc
        if len(decoded) != 32 or decoded in decoded_keys:
            raise ImproperlyConfigured(f"{name} must contain unique 32-byte Ed25519 public keys.")
        decoded_keys.add(decoded)
    return value


def _positive_int(name: str, default: int, *, allow_zero: bool = False) -> int:
    raw_value = os.environ.get(name, str(default)).strip()
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ImproperlyConfigured(f"{name} must be an integer.") from exc

    minimum = 0 if allow_zero else 1
    if value < minimum:
        raise ImproperlyConfigured(f"{name} must be greater than or equal to {minimum}.")
    return value


def _database_config(*, url_env: str = "DATABASE_URL") -> dict[str, object]:
    raw_url = os.environ.get(url_env, "").strip()
    if not raw_url:
        raise ImproperlyConfigured(f"{url_env} must point to the clinic PostgreSQL database.")

    try:
        parsed = urlsplit(raw_url)
        port = parsed.port
    except ValueError as exc:
        raise ImproperlyConfigured("DATABASE_URL is malformed; check its host and port.") from exc

    if parsed.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured("Only PostgreSQL DATABASE_URL values are supported.")
    if parsed.fragment:
        raise ImproperlyConfigured("DATABASE_URL must not contain a fragment.")

    database_name = unquote(parsed.path.lstrip("/"))
    if not database_name or "/" in database_name or not parsed.hostname:
        raise ImproperlyConfigured("DATABASE_URL must include one database name and a host.")
    if port is not None and not 1 <= port <= 65535:
        raise ImproperlyConfigured("DATABASE_URL port must be between 1 and 65535.")

    pool_min_size = _positive_int("DB_POOL_MIN_SIZE", 1, allow_zero=True)
    pool_max_size = _positive_int("DB_POOL_MAX_SIZE", 5)
    if pool_max_size < pool_min_size:
        raise ImproperlyConfigured("DB_POOL_MAX_SIZE cannot be smaller than DB_POOL_MIN_SIZE.")

    pool_options = {
        "min_size": pool_min_size,
        "max_size": pool_max_size,
        "timeout": _positive_int("DB_POOL_TIMEOUT", 10),
        "max_lifetime": _positive_int("DB_POOL_MAX_LIFETIME", 3600),
    }

    options: dict[str, object] = {
        key: values[-1] for key, values in parse_qs(parsed.query, keep_blank_values=True).items()
    }
    connect_timeout = options.get("connect_timeout", "5")
    try:
        if int(str(connect_timeout)) < 1:
            raise ValueError
    except ValueError as exc:
        raise ImproperlyConfigured(
            "DATABASE_URL connect_timeout must be a positive integer."
        ) from exc
    statement_timeout_ms = _positive_int("DB_STATEMENT_TIMEOUT_MS", 30_000, allow_zero=True)
    lock_timeout_ms = _positive_int("DB_LOCK_TIMEOUT_MS", 5_000, allow_zero=True)
    idle_transaction_timeout_ms = _positive_int(
        "DB_IDLE_IN_TRANSACTION_SESSION_TIMEOUT_MS", 60_000, allow_zero=True
    )
    existing_options = str(options.get("options", "")).strip()
    managed_options = (
        f"-c statement_timeout={statement_timeout_ms}ms "
        f"-c lock_timeout={lock_timeout_ms}ms "
        f"-c idle_in_transaction_session_timeout={idle_transaction_timeout_ms}ms"
    )
    options["options"] = f"{existing_options} {managed_options}".strip()
    options["connect_timeout"] = str(connect_timeout)
    options["pool"] = pool_options

    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": database_name,
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname,
        "PORT": str(port or 5432),
        "CONN_MAX_AGE": 0,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": options,
    }


SECRET_KEY = _required_secret_key()
SECRET_KEY_FALLBACKS = _secret_key_fallbacks(SECRET_KEY)
DEBUG = _boolean("DJANGO_DEBUG", False)
ALLOWED_HOSTS = _allowed_hosts(debug=DEBUG)

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "dr_saadat.apps.core.apps.CoreConfig",
    "dr_saadat.apps.identity.apps.IdentityConfig",
    "dr_saadat.apps.audit.apps.AuditConfig",
    "dr_saadat.apps.clinic.apps.ClinicConfig",
    "dr_saadat.apps.licensing.apps.LicensingConfig",
    "dr_saadat.apps.patients.apps.PatientsConfig",
    "dr_saadat.apps.documents.apps.DocumentsConfig",
    "dr_saadat.apps.organizations.apps.OrganizationsConfig",
    "dr_saadat.apps.workforce.apps.WorkforceConfig",
    "dr_saadat.apps.appointments.apps.AppointmentsConfig",
    "dr_saadat.apps.treatments.apps.TreatmentsConfig",
    "dr_saadat.apps.insurance.apps.InsuranceConfig",
    "dr_saadat.apps.finance.apps.FinanceConfig",
    "dr_saadat.apps.inventory.apps.InventoryConfig",
    "dr_saadat.apps.workdays.apps.WorkdaysConfig",
]

MIDDLEWARE = [
    "dr_saadat.apps.core.api.middleware.RequestIDMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "dr_saadat.apps.licensing.middleware.LicenseGateMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "dr_saadat.config.urls"
WSGI_APPLICATION = "dr_saadat.config.wsgi.application"
ASGI_APPLICATION = "dr_saadat.config.asgi.application"

DATABASES = {"default": _database_config()}

AUTHENTICATION_BACKENDS = [
    "dr_saadat.apps.identity.infrastructure.authentication.ClinicModelBackend",
]
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_HTTPONLY = True
CSRF_TRUSTED_ORIGINS = _trusted_origins()
SECURE_SSL_REDIRECT = _boolean("DJANGO_SECURE_SSL_REDIRECT", not DEBUG)
SECURE_HSTS_SECONDS = _positive_int(
    "DJANGO_SECURE_HSTS_SECONDS",
    31_536_000 if not DEBUG else 0,
    allow_zero=True,
)
SECURE_HSTS_INCLUDE_SUBDOMAINS = _boolean("DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = _boolean("DJANGO_SECURE_HSTS_PRELOAD", False)
if SECURE_HSTS_PRELOAD and (not SECURE_HSTS_INCLUDE_SUBDOMAINS or SECURE_HSTS_SECONDS < 31_536_000):
    raise ImproperlyConfigured(
        "HSTS preload requires include-subdomains and a max-age of at least one year."
    )
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

APPOINTMENT_CALENDAR_PUBLIC_KEYS = _calendar_public_keys()
LICENSE_PUBLIC_KEYS = _ed25519_public_keys("LICENSE_PUBLIC_KEYS")
SUPPORT_PUBLIC_KEYS = _ed25519_public_keys("SUPPORT_PUBLIC_KEYS")
LICENSE_ENFORCEMENT_ENABLED = _boolean("LICENSE_ENFORCEMENT_ENABLED", not DEBUG)
LICENSE_SUPPORT_CHALLENGE_TTL_SECONDS = _positive_int(
    "LICENSE_SUPPORT_CHALLENGE_TTL_SECONDS",
    1800,
)
if not 60 <= LICENSE_SUPPORT_CHALLENGE_TTL_SECONDS <= 3600:
    raise ImproperlyConfigured("LICENSE_SUPPORT_CHALLENGE_TTL_SECONDS must be between 60 and 3600.")
LICENSE_DEVELOPMENT_IDENTITY = os.environ.get("LICENSE_DEVELOPMENT_IDENTITY", "").strip()
if LICENSE_DEVELOPMENT_IDENTITY and not DEBUG:
    raise ImproperlyConfigured(
        "LICENSE_DEVELOPMENT_IDENTITY is allowed only when DJANGO_DEBUG is enabled."
    )
if set(LICENSE_PUBLIC_KEYS.values()) & set(SUPPORT_PUBLIC_KEYS.values()):
    raise ImproperlyConfigured("License-signing and support-signing public keys must be different.")
if LICENSE_ENFORCEMENT_ENABLED and (not LICENSE_PUBLIC_KEYS or not SUPPORT_PUBLIC_KEYS):
    raise ImproperlyConfigured(
        "LICENSE_ENFORCEMENT_ENABLED requires separate LICENSE_PUBLIC_KEYS and SUPPORT_PUBLIC_KEYS."
    )


def _document_storage_root() -> Path:
    raw_value = os.environ.get(
        "DOCUMENT_STORAGE_ROOT",
        str(BASE_DIR.parent / "dr-saadat-data" / "documents"),
    ).strip()
    candidate = Path(raw_value).expanduser()
    if not candidate.is_absolute():
        raise ImproperlyConfigured("DOCUMENT_STORAGE_ROOT must be an absolute path.")
    root = candidate.resolve()
    if root == BASE_DIR or BASE_DIR in root.parents or root in BASE_DIR.parents:
        raise ImproperlyConfigured(
            "DOCUMENT_STORAGE_ROOT must be outside the application directory."
        )
    return root


DOCUMENT_STORAGE_ROOT = _document_storage_root()
DOCUMENT_MAX_UPLOAD_BYTES = _positive_int("DOCUMENT_MAX_UPLOAD_BYTES", 10 * 1024 * 1024)
DOCUMENT_ANTIVIRUS_REQUIRED = _boolean("DOCUMENT_ANTIVIRUS_REQUIRED", not DEBUG)
CLAMD_HOST = os.environ.get("CLAMD_HOST", "127.0.0.1").strip()
CLAMD_PORT = _positive_int("CLAMD_PORT", 3310)
CLAMD_TIMEOUT_SECONDS = _positive_int("CLAMD_TIMEOUT_SECONDS", 15)

LANGUAGE_CODE = "fa-ir"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DATA_UPLOAD_MAX_MEMORY_SIZE = DOCUMENT_MAX_UPLOAD_BYTES + 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 2 * 1024 * 1024
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "dr_saadat.apps.identity.infrastructure.authentication.ClinicSessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_FILTER_BACKENDS": [
        "dr_saadat.apps.core.api.filters.AllowlistedFilterBackend",
        "dr_saadat.apps.core.api.filters.AllowlistedOrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "dr_saadat.apps.core.api.pagination.BoundedPageNumberPagination",
    "EXCEPTION_HANDLER": "dr_saadat.apps.core.api.exceptions.api_exception_handler",
    "DEFAULT_THROTTLE_RATES": {
        "license_activation": "10/hour",
        "license_support": "5/hour",
    },
    "UNAUTHENTICATED_USER": None,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "DR Saadat Clinic API",
    "DESCRIPTION": "Versioned backend API for the Dr. Saadat clinic management system.",
    "VERSION": "1.0.0",
    "OAS_VERSION": "3.0.3",
    "SERVE_INCLUDE_SCHEMA": False,
    "ENUM_NAME_OVERRIDES": {
        "HealthOkEnum": [("ok", "ok")],
        "HealthReadyStatusEnum": [("ready", "ready")],
        "AppointmentStatusEnum": "dr_saadat.apps.appointments.models.Appointment.Status.choices",
        "AppointmentFollowupStatusEnum": "dr_saadat.apps.appointments.models.Appointment.FollowupStatus.choices",
        "AppointmentHistoryChangeTypeEnum": "dr_saadat.apps.appointments.models.AppointmentHistory.ChangeType.choices",
        "PatientDocumentSourceTypeEnum": "dr_saadat.apps.documents.models.PatientDocument.SourceType.choices",
        "PatientDocumentCategoryEnum": "dr_saadat.apps.documents.models.PatientDocument.Category.choices",
        "PatientDocumentScanStatusEnum": "dr_saadat.apps.documents.models.PatientDocument.ScanStatus.choices",
        "ClinicExpensePaymentMethodEnum": "dr_saadat.apps.finance.extra_models.ClinicExpense.PaymentMethod.choices",
        "CashboxDirectionEnum": "dr_saadat.apps.finance.extra_models.CashboxMovement.Direction.choices",
        "PatientLedgerEntryTypeEnum": "dr_saadat.apps.finance.models.PatientLedgerEntry.EntryType.choices",
        "InsuranceContractStatusEnum": "dr_saadat.apps.insurance.models.InsuranceContract.Status.choices",
        "InsuranceClaimBatchStatusEnum": "dr_saadat.apps.insurance.models.InsuranceClaimBatch.Status.choices",
        "InsuranceClaimLineStatusEnum": "dr_saadat.apps.insurance.models.InsuranceClaimLine.Status.choices",
        "InventoryMovementKindEnum": "dr_saadat.apps.inventory.models.InventoryMovement.Kind.choices",
        "LicenseStatusEnum": "dr_saadat.apps.licensing.models.LicenseState.Status.choices",
        "PatientGenderEnum": "dr_saadat.apps.patients.models.patient.Patient.Gender.choices",
        "PatientOptionCategoryEnum": "dr_saadat.apps.patients.models.patient.PatientOption.Category.choices",
        "PatientAllergySeverityEnum": "dr_saadat.apps.patients.models.patient.PatientAllergy.Severity.choices",
        "ToothDentitionEnum": "dr_saadat.apps.treatments.models.Tooth.Dentition.choices",
        "ToothQuadrantEnum": "dr_saadat.apps.treatments.models.Tooth.Quadrant.choices",
        "TreatmentSessionStatusEnum": "dr_saadat.apps.treatments.models.TreatmentSession.Status.choices",
        "TreatmentItemStatusEnum": "dr_saadat.apps.treatments.models.TreatmentItem.Status.choices",
        "TreatmentItemSurfaceEnum": "dr_saadat.apps.treatments.models.TreatmentItemTooth.Surface.choices",
        "TreatmentHistoryChangeTypeEnum": "dr_saadat.apps.treatments.models.TreatmentSessionHistory.ChangeType.choices",
        "PatientToothStatusEnum": "dr_saadat.apps.treatments.models.PatientToothStatus.Status.choices",
        "DentalNotationEnum": "dr_saadat.apps.treatments.models.DentalNotationPreference.Notation.choices",
        "WorkdayStateEnum": "dr_saadat.apps.workdays.models.Workday.State.choices",
        "WorkdayEventKindEnum": "dr_saadat.apps.workdays.models.WorkdayEvent.Kind.choices",
        "StaffStatusEnum": "dr_saadat.apps.workforce.models.StaffMember.Status.choices",
        "StaffShiftStatusEnum": "dr_saadat.apps.workforce.models.StaffShift.Status.choices",
        "StaffShiftAttendanceStateEnum": "dr_saadat.apps.workforce.models.StaffShift.AttendanceState.choices",
        "StaffCompensationModelEnum": "dr_saadat.apps.workforce.models.StaffCompensationTerm.CompensationModel.choices",
        "PayrollAdjustmentDirectionEnum": "dr_saadat.apps.workforce.models.PayrollAdjustment.Direction.choices",
        "PayrollPeriodStatusEnum": "dr_saadat.apps.workforce.models.PayrollPeriod.Status.choices",
        "StaffPaymentMethodEnum": "dr_saadat.apps.workforce.models.PayrollPayment.Method.choices",
        "DoctorCommissionCadenceEnum": "dr_saadat.apps.workforce.models.DoctorCommissionRate.Cadence.choices",
        "DoctorCommissionInsuranceBasisEnum": "dr_saadat.apps.workforce.models.DoctorCommissionRate.InsuranceBasis.choices",
        "DoctorCommissionBucketEnum": "dr_saadat.apps.workforce.models.DoctorCommissionAccrual.Bucket.choices",
        "DoctorCommissionAccrualStateEnum": "dr_saadat.apps.workforce.models.DoctorCommissionAccrual.State.choices",
        "InsuranceReferralActionEnum": [("sent", "Sent"), ("reverted", "Reverted")],
    },
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "json": {
            "()": "dr_saadat.apps.core.api.logging.SafeJSONFormatter",
        },
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "json"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
}
