"""Low-cardinality, privacy-safe Prometheus metrics endpoint."""

from __future__ import annotations

import hmac
import shutil
import threading
import time
from collections import defaultdict

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponse, HttpResponseNotFound
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_GET

from dr_saadat.apps.clinic.models import Installation

_STARTED_AT = time.monotonic()
_LOCK = threading.Lock()
_REQUEST_COUNTS: dict[tuple[str, int], int] = defaultdict(int)
_ALLOWED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}


def record_request(method: str, status_code: int) -> None:
    """Record only bounded method/status dimensions; never record paths or identities."""
    normalized_method = method.upper()
    if normalized_method not in _ALLOWED_METHODS:
        normalized_method = "OTHER"
    normalized_status = status_code if 100 <= status_code <= 599 else 500
    with _LOCK:
        _REQUEST_COUNTS[(normalized_method, normalized_status)] += 1


def _storage_usage() -> tuple[int, int]:
    """Return free and total bytes for the document-storage filesystem."""
    usage = shutil.disk_usage(settings.DOCUMENT_STORAGE_ROOT)
    return usage.free, usage.total


def _database_up() -> int:
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return 0
    return 1


def _installation_configured() -> int:
    try:
        return int(Installation.objects.filter(clinic_profile__isnull=False).exists())
    except DatabaseError:
        return 0


def render_metrics() -> str:
    """Build a bounded Prometheus text exposition without PHI or secret labels."""
    with _LOCK:
        counts = sorted(_REQUEST_COUNTS.items())

    lines = [
        "# HELP dr_saadat_process_uptime_seconds Process uptime in seconds.",
        "# TYPE dr_saadat_process_uptime_seconds gauge",
        f"dr_saadat_process_uptime_seconds {max(0.0, time.monotonic() - _STARTED_AT):.3f}",
        "# HELP dr_saadat_http_requests_total HTTP responses by method and status.",
        "# TYPE dr_saadat_http_requests_total counter",
    ]
    for (method, status), count in counts:
        lines.append(
            f'dr_saadat_http_requests_total{{method="{method}",status="{status}"}} {count}'
        )

    database_up = _database_up()
    lines.extend(
        [
            "# HELP dr_saadat_database_up Whether PostgreSQL responds to a simple query.",
            "# TYPE dr_saadat_database_up gauge",
            f"dr_saadat_database_up {database_up}",
            "# HELP dr_saadat_installation_configured Whether a clinic profile is provisioned.",
            "# TYPE dr_saadat_installation_configured gauge",
            f"dr_saadat_installation_configured {_installation_configured() if database_up else 0}",
            "# HELP dr_saadat_document_storage_available Whether document storage capacity can be read.",
            "# TYPE dr_saadat_document_storage_available gauge",
        ]
    )
    try:
        free_bytes, total_bytes = _storage_usage()
        storage_available = 1
    except OSError:
        free_bytes, total_bytes, storage_available = 0, 0, 0

    lines.extend(
        [
            f"dr_saadat_document_storage_available {storage_available}",
            "# HELP dr_saadat_document_storage_free_bytes Free bytes on the document-storage filesystem.",
            "# TYPE dr_saadat_document_storage_free_bytes gauge",
            f"dr_saadat_document_storage_free_bytes {free_bytes}",
            "# HELP dr_saadat_document_storage_total_bytes Total bytes on the document-storage filesystem.",
            "# TYPE dr_saadat_document_storage_total_bytes gauge",
            f"dr_saadat_document_storage_total_bytes {total_bytes}",
        ]
    )
    return "\n".join(lines) + "\n"


@require_GET
def metrics_view(request: HttpRequest) -> HttpResponse:
    """Expose metrics only when an operator-configured bearer token is present."""
    expected_token = getattr(settings, "OBSERVABILITY_METRICS_TOKEN", "")
    supplied = request.headers.get("Authorization", "")
    expected = f"Bearer {expected_token}" if expected_token else ""
    if not expected or not hmac.compare_digest(supplied, expected):
        return HttpResponseNotFound()
    response = HttpResponse(
        render_metrics(),
        content_type="text/plain; version=0.0.4; charset=utf-8",
    )
    patch_vary_headers(response, ("Authorization",))
    return response
