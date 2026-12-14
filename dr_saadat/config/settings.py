"""Environment-driven Django settings for the clinic API."""

from __future__ import annotations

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


def _allow_insecure_loopback_cookies(
    *,
    debug: bool,
    allowed_hosts: list[str],
    database_host: str,
) -> bool:
    """Permit non-Secure cookies only for an explicitly configured loopback-only Host."""
    if not _boolean("DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES", False):
        return False

    loopback_hosts = {"127.0.0.1", "localhost"}
    if debug:
        raise ImproperlyConfigured(
            "DJANGO_ALLOW_INSECURE_LOOPBACK_COOKIES must not be combined with DEBUG."
        )
    if not allowed_hosts or not set(allowed_hosts).issubset(loopback_hosts):
        raise ImproperlyConfigured(
            "Insecure loopback cookies require DJANGO_ALLOWED_HOSTS to contain only localhost and/or 127.0.0.1."
        )
    if database_host.lower() not in loopback_hosts:
        raise ImproperlyConfigured(
            "Insecure loopback cookies require PostgreSQL to bind to loopback."
        )
    if _boolean("DJANGO_SECURE_SSL_REDIRECT", True):
        raise ImproperlyConfigured(
            "Insecure loopback cookies require DJANGO_SECURE_SSL_REDIRECT=false."
        )
    if _positive_int("DJANGO_SECURE_HSTS_SECONDS", 31536000, allow_zero=True) != 0:
        raise ImproperlyConfigured(
            "Insecure loopback cookies require DJANGO_SECURE_HSTS_SECONDS=0."
        )
    return True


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
    "dr_saadat.apps.backup.apps.BackupConfig",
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

# DRF's browsable API and drf-spectacular's Swagger UI render app-provided
# templates. Keep app template discovery enabled so those public diagnostics
# endpoints work in development and production.
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
            ],
        },
    },
]

MIDDLEWARE = [
    "dr_saadat.apps.core.api.middleware.RequestIDMiddleware",
    "dr_saadat.apps.core.api.metrics_middleware.RequestMetricsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "dr_saadat.apps.clinic.license_middleware.LicenseGateMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "dr_saadat.apps.clinic.api.middleware.ClinicTimezoneMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "dr_saadat.config.urls"
WSGI_APPLICATION = "dr_saadat.config.wsgi.application"
ASGI_APPLICATION = "dr_saadat.config.asgi.application"

DATABASES = {"default": _database_config()}

# The desktop Host profile is HTTP-only on loopback. This opt-in exception is
# rejected unless both Django and PostgreSQL are loopback-only and HTTPS redirect
# and HSTS are explicitly disabled. LAN Clients must keep HTTPS.
ALLOW_INSECURE_LOOPBACK_COOKIES = _allow_insecure_loopback_cookies(
    debug=DEBUG,
    allowed_hosts=ALLOWED_HOSTS,
    database_host=str(DATABASES["default"]["HOST"]),
)

AUTHENTICATION_BACKENDS = [
    "dr_saadat.apps.identity.infrastructure.authentication.ClinicModelBackend",
]
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG and not ALLOW_INSECURE_LOOPBACK_COOKIES
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = not DEBUG and not ALLOW_INSECURE_LOOPBACK_COOKIES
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


# Login abuse controls. Tune these values for the clinic's deployment and threat model.
LOGIN_THROTTLE_WINDOW_SECONDS = _positive_int("LOGIN_THROTTLE_WINDOW_SECONDS", 900)
LOGIN_THROTTLE_LOCKOUT_SECONDS = _positive_int("LOGIN_THROTTLE_LOCKOUT_SECONDS", 900)
LOGIN_THROTTLE_ACCOUNT_IP_MAX_ATTEMPTS = _positive_int("LOGIN_THROTTLE_ACCOUNT_IP_MAX_ATTEMPTS", 5)
LOGIN_THROTTLE_IP_MAX_ATTEMPTS = _positive_int("LOGIN_THROTTLE_IP_MAX_ATTEMPTS", 20)

APPOINTMENT_CALENDAR_PUBLIC_KEYS = _calendar_public_keys()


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


def _observability_metrics_token() -> str:
    """Load an optional bearer token without enabling an unauthenticated scrape endpoint."""
    token = os.environ.get("OBSERVABILITY_METRICS_TOKEN", "").strip()
    if token and (len(token) < 32 or not token.isascii() or any(char.isspace() for char in token)):
        raise ImproperlyConfigured(
            "OBSERVABILITY_METRICS_TOKEN must be at least 32 non-whitespace ASCII characters."
        )
    return token


OBSERVABILITY_METRICS_TOKEN = _observability_metrics_token()


def _backup_storage_root() -> Path:
    raw_value = os.environ.get(
        "BACKUP_STORAGE_ROOT",
        str(BASE_DIR.parent / "dr-saadat-data" / "backups"),
    ).strip()
    candidate = Path(raw_value).expanduser()
    if not candidate.is_absolute():
        raise ImproperlyConfigured("BACKUP_STORAGE_ROOT must be an absolute path.")
    root = candidate.resolve()
    if root == BASE_DIR or BASE_DIR in root.parents or root in BASE_DIR.parents:
        raise ImproperlyConfigured("BACKUP_STORAGE_ROOT must be outside the application directory.")
    return root


BACKUP_STORAGE_ROOT = _backup_storage_root()
# A separate 32-byte Base64 key protects portable backup archives. It is not
# derived from or interchangeable with DJANGO_SECRET_KEY.
BACKUP_ENCRYPTION_KEY = os.environ.get("BACKUP_ENCRYPTION_KEY", "").strip()
BACKUP_RETENTION_COUNT = _positive_int("BACKUP_RETENTION_COUNT", 14)
BACKUP_DUMP_TIMEOUT_SECONDS = _positive_int("BACKUP_DUMP_TIMEOUT_SECONDS", 7200)
BACKUP_SCHEDULE_INTERVAL_SECONDS = _positive_int("BACKUP_SCHEDULE_INTERVAL_SECONDS", 86400)
BACKUP_PG_DUMP_PATH = os.environ.get("BACKUP_PG_DUMP_PATH", "pg_dump").strip() or "pg_dump"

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
    },
    "POSTPROCESSING_HOOKS": [
        "drf_spectacular.hooks.postprocess_schema_enums",
        "dr_saadat.apps.core.api.schema.add_standard_error_responses",
    ],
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
