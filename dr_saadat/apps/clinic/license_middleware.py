"""Fail-closed Host license gate independent of renderer and user permissions."""

from collections.abc import Callable

from django.db import DatabaseError, connection, transaction
from django.http import HttpRequest, HttpResponseBase, JsonResponse
from django.urls import Resolver404, resolve

from dr_saadat.apps.clinic.license_artifact import LicenseArtifactError
from dr_saadat.apps.clinic.license_host import check_host_license

PUBLIC_DIAGNOSTICS = frozenset(
    {
        "/api/v1/health/live/",
        "/api/v1/health/ready/",
        "/api/v1/license/status/",
        "/api/v1/auth/csrf/",
    }
)


# Session and credential maintenance are not business mutations.
_READ_ONLY_AUTH = frozenset(
    {
        ("POST", "identity-login"),
        ("POST", "identity-logout"),
        ("POST", "identity-password-change"),
        ("GET", "identity-current-user"),
        ("GET", "identity-current-permissions"),
        ("GET", "setup-status"),
    }
)

# Explicit existing route names. New endpoints default to denied.
# workday-current is excluded: its GET handler may create a workday.
_READ_ONLY_ROUTES = frozenset(
    {
        "dental-notation-preference",
        "identity-preferences",
        "backup-status",
        "calendar-packages",
        "clinic-profile",
        "identity-admin-users",
        "identity-admin-user-detail",
        "identity-admin-roles",
        "identity-admin-role-detail",
        "identity-admin-permissions",
        "audit-events",
        "patient-list-create",
        "patient-detail",
        "patient-print",
        "patient-medical",
        "patient-options",
        "patient-option-detail",
        "patient-primary-doctor-history",
        "patient-organization-history",
        "patient-installment-schedules",
        "patient-zero-receipts",
        "appointment-list-create",
        "appointment-detail",
        "appointment-history",
        "patient-upcoming-appointments",
        "calendar-convert",
        "calendar-month",
        "appointment-scheduling-policy",
        "treatment-session-list-create",
        "treatment-session-detail",
        "treatment-session-items",
        "treatment-session-history",
        "treatment-item-detail",
        "laboratory-orders",
        "laboratory-order-detail",
        "tooth-catalog",
        "patient-tooth-chart",
        "patient-tooth-status",
        "patient-tooth-status-history",
        "insurance-claim-batch-list-create",
        "insurance-claim-queue",
        "insurance-claim-batch-detail",
        "insurance-receipt-list-create",
        "insurance-insurer-tariff-version-list-create",
        "insurance-insurer-tariff-version-detail",
        "insurance-referral-list-create",
        "insurance-referral-detail",
        "insurance-referral-history",
        "tariff-insurance-mapping-list-create",
        "tariff-insurance-mapping-detail",
        "insurance-service-list-create",
        "insurance-service-detail",
        "insurer-list-create",
        "insurer-detail",
        "insurance-contract-list-create",
        "insurance-contract-detail",
        "tariff-category-list-create",
        "tariff-category-detail",
        "tariff-list-create",
        "tariff-detail",
        "tariff-version-list-create",
        "tariff-version-resolve",
        "clinic-report-summary",
        "finance-payment-breakdown-report",
        "doctor-performance-report",
        "finance-debtors-report",
        "finance-organization-installment-dues",
        "finance-payment-channel-list-create",
        "finance-patient-payment-list-create",
        "finance-cashbox-summary",
        "finance-cashbox-movement-list",
        "finance-expense-list-create",
        "inventory-unit-list-create",
        "inventory-warehouse-list-create",
        "inventory-item-list-create",
        "inventory-item-detail",
        "inventory-balance-list",
        "inventory-movement-list-create",
        "workday-detail",
        "organization-list-create",
        "organization-detail",
        "doctor-list-create",
        "doctor-detail",
        "staff-list-create",
        "staff-detail",
        "staff-compensation-term-list-create",
        "staff-shift-list-create",
        "payroll-period-list-create",
        "payroll-statement-list",
        "payroll-statement-print",
        "doctor-commission-print",
        "payroll-adjustment-create",
        "doctor-commission-rates",
        "doctor-commission-accruals",
        "doctor-commission-payment-create",
        "staff-advance-list-create",
    }
)


def read_only_response() -> JsonResponse:
    response = JsonResponse(
        {
            "error": {
                "code": "LICENSE_READ_ONLY",
                "message": "اعتبار آفلاین پایان یافته است؛ فقط مشاهده اطلاعات مجاز است.",
                "details": [],
            },
        },
        status=403,
    )
    response["Cache-Control"] = "no-store"
    return response


def license_response(reason: str, *, status: int = 403) -> JsonResponse:
    response = JsonResponse(
        {
            "error": {
                "code": "LICENSE_UNAVAILABLE" if status == 503 else "LICENSE_REQUIRED",
                "message": "مجوز معتبر نرم‌افزار در دسترس نیست.",
                "details": [
                    {"field": None, "code": reason, "message": "وضعیت مجوز را بررسی کنید."}
                ],
            }
        },
        status=status,
    )
    response["Cache-Control"] = "no-store"
    return response


class LicenseGateMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponseBase:
        # Exact safe diagnostic paths only. No prefix, query, header, role or
        # renderer flag can exempt a protected route.
        if request.method in {"GET", "HEAD"} and request.path_info in PUBLIC_DIAGNOSTICS:
            return self.get_response(request)
        if request.method == "POST" and request.path_info == "/api/v1/license/activate/":
            return self.get_response(request)
        try:
            verified = check_host_license(allow_expired_for_read_only=True)
        except LicenseArtifactError as exc:
            reason = str(exc)
            status = 503 if reason == "host_license_configuration_unavailable" else 403
            return license_response(reason, status=status)
        except DatabaseError:
            return license_response("license_storage_unavailable", status=503)
        if not verified.read_only:
            return self.get_response(request)
        try:
            name = resolve(request.path_info).url_name
        except Resolver404:
            return read_only_response()
        if (request.method, name) in _READ_ONLY_AUTH:
            return self.get_response(request)
        if request.method not in {"GET", "HEAD"} or name not in _READ_ONLY_ROUTES:
            return read_only_response()
        # Prevent accidental mutations even in nominally safe business GETs.
        # The license observation above must already be durably committed.
        if connection.vendor != "postgresql" or connection.in_atomic_block:
            return license_response("read_only_storage_unavailable", status=503)
        try:
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET TRANSACTION READ ONLY")
                response = self.get_response(request)
                if response.streaming:
                    return read_only_response()
                return response
        except DatabaseError:
            return license_response("read_only_storage_unavailable", status=503)
