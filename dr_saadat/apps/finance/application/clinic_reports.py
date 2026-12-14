"""Permission-scoped clinic reports backed by operational records and the patient ledger."""

from __future__ import annotations

import csv
from datetime import date, datetime
from decimal import Decimal
from io import StringIO
from typing import Any

from django.core.exceptions import PermissionDenied
from django.db.models import Count, F, Sum
from django.db.models.functions import TruncDate
from django.http import HttpResponse

from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.clinic.application.timezone import clinic_timezone
from dr_saadat.apps.finance.application.reports import get_payment_breakdown_report
from dr_saadat.apps.finance.models import PatientAccount, PatientLedgerEntry
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.treatments.models import TreatmentItem, TreatmentSession

SECTION_PERMISSIONS = {
    "patients": ("patients.read",),
    "appointments": ("appointments.read",),
    "treatments": ("treatments.read", "patients.read"),
    "finance": ("finance.reports",),
}
REPORT_SECTIONS = tuple(SECTION_PERMISSIONS)


class ClinicReportInputInvalid(ValueError):
    """A clinic report filter is invalid."""


def _validate_dates(date_from: date | None, date_to: date | None) -> None:
    for label, value in (("date_from", date_from), ("date_to", date_to)):
        if value is not None and (isinstance(value, datetime) or not isinstance(value, date)):
            raise ClinicReportInputInvalid(f"{label} must be a calendar date.")
    if date_from is not None and date_to is not None and date_from > date_to:
        raise ClinicReportInputInvalid("date_from cannot be after date_to.")


def _date_scope(queryset: Any, field: str, date_from: date | None, date_to: date | None) -> Any:
    if date_from is not None:
        queryset = queryset.filter(**{f"{field}__gte": date_from})
    if date_to is not None:
        queryset = queryset.filter(**{f"{field}__lte": date_to})
    return queryset


def _whole_rial(value: Decimal | None) -> int:
    amount = value or Decimal("0")
    if amount != amount.to_integral_value():
        raise ClinicReportInputInvalid("A treatment snapshot contains fractional Rial.")
    return int(amount)


def build_clinic_report(
    *,
    actor: Any,
    date_from: date | None = None,
    date_to: date | None = None,
    sections: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    """Build aggregate-only report sections after enforcing each source permission.

    Mode D rows are excluded in the treatment query itself unless the actor has
    treatments.insurance_only.read. No patient-identifying fields are returned.
    """
    if not getattr(actor, "is_authenticated", False):
        raise PermissionDenied("Authentication is required.")
    if is_reception(actor):
        raise PermissionDenied("Clinic-wide aggregate reports are not available to reception.")
    _validate_dates(date_from, date_to)

    requested = REPORT_SECTIONS if sections is None else sections
    if not requested or len(set(requested)) != len(requested):
        raise ClinicReportInputInvalid("Select one or more distinct report sections.")
    unknown = set(requested) - set(REPORT_SECTIONS)
    if unknown:
        raise ClinicReportInputInvalid(
            f"Unsupported report sections: {', '.join(sorted(unknown))}."
        )

    result: dict[str, Any] = {
        "date_from": date_from,
        "date_to": date_to,
        "sections": {},
    }
    for section in requested:
        for permission in SECTION_PERMISSIONS[section]:
            if not actor.has_perm(permission):
                raise PermissionDenied(f"The {permission} permission is required.")

        if section == "patients":
            patients = Patient.objects.all()
            if date_from is not None or date_to is not None:
                patients = patients.annotate(
                    clinic_created_date=TruncDate("created_at", tzinfo=clinic_timezone())
                )
            patients = _date_scope(patients, "clinic_created_date", date_from, date_to)
            result["sections"][section] = {"created_count": patients.count()}

        elif section == "appointments":
            appointments = _date_scope(
                Appointment.objects.all(), "appointment_date", date_from, date_to
            )
            counts = {
                row["status"]: row["count"]
                for row in appointments.values("status").annotate(count=Count("pk"))
            }
            result["sections"][section] = {
                "total_count": appointments.count(),
                "by_status": counts,
            }

        elif section == "treatments":
            sessions = _date_scope(
                TreatmentSession.objects.all(), "session_date", date_from, date_to
            )
            items = TreatmentItem.objects.filter(session__in=sessions)
            can_view_mode_d = actor.has_perm("treatments.insurance_only.read")
            if not can_view_mode_d:
                # A session containing only Mode D items must not affect reception aggregates.
                sessions = sessions.filter(items__insurance_only=False).distinct()
                items = items.filter(insurance_only=False)
            status_counts = {
                row["status"]: row["count"]
                for row in items.values("status").annotate(count=Count("pk"))
            }
            completed_items = items.filter(status=TreatmentItem.Status.COMPLETED)
            item_totals = completed_items.aggregate(
                price_total=Sum("treatment_price_snapshot"),
                discount_total=Sum("discount_amount"),
                patient_share_total=Sum("patient_share"),
                insurance_share_total=Sum("insurance_share"),
                waiver_total=Sum("insurance_only_waiver_amount"),
                net_snapshot_total=Sum(F("treatment_price_snapshot") - F("discount_amount")),
                allocated_snapshot_total=Sum(
                    F("patient_share") + F("insurance_share") + F("insurance_only_waiver_amount")
                ),
            )
            result["sections"][section] = {
                "session_count": sessions.count(),
                "item_count": sum(status_counts.values()),
                "completed_item_count": status_counts.get(TreatmentItem.Status.COMPLETED, 0),
                "items_by_status": status_counts,
                "completed_treatment_price_snapshot_rial": _whole_rial(item_totals["price_total"]),
                "completed_discount_snapshot_rial": _whole_rial(item_totals["discount_total"]),
                "completed_patient_share_snapshot_rial": _whole_rial(
                    item_totals["patient_share_total"]
                ),
                "completed_insurance_share_snapshot_rial": _whole_rial(
                    item_totals["insurance_share_total"]
                ),
                "completed_insurance_only_waiver_snapshot_rial": _whole_rial(
                    item_totals["waiver_total"]
                ),
                "snapshot_allocation_difference_rial": (
                    _whole_rial(item_totals["net_snapshot_total"])
                    - _whole_rial(item_totals["allocated_snapshot_total"])
                ),
                "is_snapshot_reconciled": (
                    _whole_rial(item_totals["net_snapshot_total"])
                    == _whole_rial(item_totals["allocated_snapshot_total"])
                ),
                "mode_d_included": can_view_mode_d,
            }

        elif section == "finance":
            payment_report = get_payment_breakdown_report(
                actor=actor,
                date_from=date_from,
                date_to=date_to,
            )
            # Reconcile the complete append-only ledger against its current balance projection.
            ledger_delta = (
                PatientLedgerEntry.objects.aggregate(total=Sum("balance_delta_rial"))["total"] or 0
            )
            projected_balance = (
                PatientAccount.objects.aggregate(total=Sum("balance_rial"))["total"] or 0
            )
            ledger_accounts = PatientLedgerEntry.objects.values("account_id").distinct().count()
            projected_accounts = PatientAccount.objects.count()
            unledgered_nonzero_accounts = (
                PatientAccount.objects.exclude(balance_rial=0)
                .exclude(entries__isnull=False)
                .count()
            )
            result["sections"][section] = {
                "payment_breakdown": payment_report,
                "ledger_reconciliation": {
                    "scope": "all_time_current_projection",
                    "ledger_balance_delta_rial": ledger_delta,
                    "account_projection_balance_rial": projected_balance,
                    "difference_rial": projected_balance - ledger_delta,
                    "ledger_account_count": ledger_accounts,
                    "projection_account_count": projected_accounts,
                    "unledgered_nonzero_account_count": unledgered_nonzero_accounts,
                    "is_reconciled": (
                        projected_balance == ledger_delta and unledgered_nonzero_accounts == 0
                    ),
                },
            }

    return result


def clinic_report_csv(payload: dict[str, Any]) -> HttpResponse:
    """Serialize exactly the already-authorized aggregate payload as CSV."""
    buffer = StringIO()
    writer = csv.writer(buffer)
    writer.writerow(("section", "metric", "value"))
    writer.writerow(("meta", "date_from", payload["date_from"] or ""))
    writer.writerow(("meta", "date_to", payload["date_to"] or ""))
    for section, values in payload["sections"].items():
        _write_csv_rows(writer, section, "", values)
    response = HttpResponse(buffer.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="clinic-report.csv"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    return response


def _write_csv_rows(writer: Any, section: str, prefix: str, value: Any) -> None:
    if isinstance(value, dict):
        for key, child in value.items():
            _write_csv_rows(writer, section, f"{prefix}.{key}" if prefix else key, child)
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            _write_csv_rows(writer, section, f"{prefix}.{index}", child)
    else:
        writer.writerow((section, prefix, value))
