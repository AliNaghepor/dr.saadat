"""Environment-driven Django settings for the clinic API."""
from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parents[2]


def _required_secret_key() -> str:
    value = os.environ.get("DJANGO_SECRET_KEY", "")
    if len(value) < 50:
        raise ImproperlyConfigured(
            "DJANGO_SECRET_KEY must be set to a random value of at least 50 characters."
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


def _database_config() -> dict[str, object]:
    raw_url = os.environ.get("DATABASE_URL", "")
    if not raw_url:
        raise ImproperlyConfigured("DATABASE_URL must point to the clinic PostgreSQL database.")

    parsed = urlsplit(raw_url)
    if parsed.scheme not in {"postgres", "postgresql"}:
        raise ImproperlyConfigured("Only PostgreSQL DATABASE_URL values are supported.")

    database_name = unquote(parsed.path.lstrip("/"))
    if not database_name or not parsed.hostname:
        raise ImproperlyConfigured("DATABASE_URL must include a database name and host.")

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
        key: values[-1] for key, values in parse_qs(parsed.query).items()
    }
    options.setdefault("connect_timeout", "5")
    # Pool configuration is controlled by validated environment variables,
    # never by arbitrary query parameters in DATABASE_URL.
    options["pool"] = pool_options

    return {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": database_name,
        "USER": unquote(parsed.username or ""),
        "PASSWORD": unquote(parsed.password or ""),
        "HOST": parsed.hostname,
        "PORT": str(parsed.port or 5432),
        # Django returns each request's connection to psycopg's pool.
        # Connection lifetime is managed by psycopg-pool's max_lifetime.
        "CONN_MAX_AGE": 0,
        "CONN_HEALTH_CHECKS": True,
        "OPTIONS": options,
    }


SECRET_KEY = _required_secret_key()
DEBUG = os.environ.get("DJANGO_DEBUG", "0").strip().lower() in {"1", "true", "yes"}
ALLOWED_HOSTS = [
    host.strip()
    for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if host.strip()
]

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "dr_saadat.apps.core.apps.CoreConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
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

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "fa-ir"
TIME_ZONE = "Asia/Tehran"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "UNAUTHENTICATED_USER": None,
}

SPECTACULAR_SETTINGS = {
    "TITLE": "DR Saadat Clinic API",
    "DESCRIPTION": "Versioned backend API for the Dr. Saadat clinic management system.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "plain"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
}
