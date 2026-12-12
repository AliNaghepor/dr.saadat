"""Read-only performance report based on completed treatment snapshots."""

from datetime import date
from decimal import Decimal
from uuid import UUID

from django.db.models import Count, Q, Sum
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.treatments.models import TreatmentItem
from dr_saadat.apps.workforce.models import Doctor


def _amount(value: Decimal | None) -> int:
    amount = value or Decimal("0")
    if amount != amount.to_integral_value():
        raise ValidationError({"report": "Fractional Rial exists in treatment history."})
    return int(amount)


class DoctorPerformanceReportView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        required = ("finance.reports", "patients.read", "treatments.read")
        if (
            is_reception(request.user)
            or not all(request.user.has_perm(code) for code in required)
            or not (
                request.user.has_perm("doctors.read") or request.user.has_perm("workforce.manage")
            )
        ):
            raise PermissionDenied()
        if set(request.query_params) != {"doctor_id", "date_from", "date_to"}:
            raise ValidationError({"query": "Doctor and both dates are required."})
        try:
            doctor_id = UUID(request.query_params["doctor_id"])
            start = date.fromisoformat(request.query_params["date_from"])
            end = date.fromisoformat(request.query_params["date_to"])
        except (ValueError, KeyError) as exc:
            raise ValidationError({"query": "Invalid doctor or date."}) from exc
        if start > end or (end - start).days > 366:
            raise ValidationError({"query": "Choose a valid date range of at most 367 days."})
        doctor = Doctor.objects.filter(pk=doctor_id).first()
        if doctor is None:
            raise ValidationError({"doctor_id": "Doctor not found."})
        items = TreatmentItem.objects.filter(
            doctor_id=doctor_id,
            session__session_date__range=(start, end),
        )
        include_insurance_only = request.user.has_perm("treatments.insurance_only.read")
        if not include_insurance_only:
            items = items.filter(insurance_only=False)
        # Preserve hidden treatment isolation for users without visibility management.
        if not request.user.has_perm("treatments.hidden.manage"):
            items = items.filter(hidden_from_reception=False)
        counts = {
            row["status"]: row["count"]
            for row in items.order_by().values("status").annotate(count=Count("pk"))
        }
        completed = items.filter(status=TreatmentItem.Status.COMPLETED)
        insured = Q(insurance_referral__isnull=False) | Q(insurance_letter_id__isnull=False)
        totals = completed.aggregate(
            patient_count=Count("session__patient_id", distinct=True),
            gross=Sum("treatment_price_snapshot"),
            discounts=Sum("discount_amount"),
            patient_share_total=Sum("patient_share"),
            insurance_share_total=Sum("insurance_share"),
            waiver=Sum("insurance_only_waiver_amount"),
            free_patient_share=Sum("patient_share", filter=~insured),
            insured_patient_share=Sum("patient_share", filter=insured),
        )
        response = Response(
            {
                "doctor_id": str(doctor.pk),
                "doctor_name": f"{doctor.first_name} {doctor.last_name}",
                "date_from": start.isoformat(),
                "date_to": end.isoformat(),
                "item_count": sum(counts.values()),
                "completed_item_count": counts.get(TreatmentItem.Status.COMPLETED, 0),
                "items_by_status": counts,
                "completed_patient_count": totals["patient_count"],
                "gross_rial": _amount(totals["gross"]),
                "discount_rial": _amount(totals["discounts"]),
                "patient_share_rial": _amount(totals["patient_share_total"]),
                "insurance_share_rial": _amount(totals["insurance_share_total"]),
                "insurance_only_waiver_rial": _amount(totals["waiver"]),
                "free_patient_share_rial": _amount(totals["free_patient_share"]),
                "insured_patient_share_rial": _amount(totals["insured_patient_share"]),
                "insurance_only_included": include_insurance_only,
            }
        )
        response["Cache-Control"] = "private, no-store"
        return response
