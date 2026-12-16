"""Financial print projections; never calculate entitlements in the client."""

import re
from typing import Any
from uuid import UUID

from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from persiantools.jdatetime import JalaliDate
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.clinic.models import ClinicProfile
from dr_saadat.apps.clinic.profile_views import ClinicProfileSerializer
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.workforce.models import (
    Doctor,
    DoctorCommissionPaymentAllocation,
    PayrollStatement,
)

BUCKET_LABELS = {"free": "آزاد", "franchise": "فرانشیز", "insurance": "سهم بیمه"}
LINE_LABELS = {
    "base_pay": "حقوق پایه",
    "overtime_pay": "اضافه‌کاری",
    "bonus": "پاداش",
    "penalty": "جریمه",
    "advance_repayment": "کسر مساعده",
}


def _sheet(rows: dict[str, str]) -> Response:
    profile = get_object_or_404(ClinicProfile, installation__singleton_key=1)
    rows["زمان تهیه گزارش"] = (
        f"{JalaliDate(timezone.localdate())} {timezone.localtime().strftime('%H:%M')}"
    )
    return Response(
        {"clinic": ClinicProfileSerializer(profile).data, "rows": rows},
        headers={"Cache-Control": "private, no-store"},
    )


class PayrollStatementPrintView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, statement_id: UUID) -> Response:
        if is_reception(request.user) or not request.user.has_perm("payroll.statement.view"):
            raise PermissionDenied()
        if request.query_params:
            raise ValidationError({"query": "Unsupported print parameters."})
        queryset = PayrollStatement.objects.select_related("period", "staff")
        if not request.user.has_perm("payroll.period.manage"):
            queryset = queryset.filter(staff__linked_user_id=request.user.pk)
        statement = get_object_or_404(queryset, pk=statement_id)
        paid = statement.payments.aggregate(total=Sum("amount_rial"))["total"] or 0
        rows = {
            "شناسه فیش": str(statement.pk),
            "نام کارکنان": statement.staff_name_snapshot,
            "سمت": statement.position_snapshot,
            "دوره": f"{JalaliDate(statement.period.start_date)} تا {JalaliDate(statement.period.end_date)}",
            "نسخه": str(statement.revision),
            "وضعیت": "جایگزین شده؛ فاقد اعتبار پرداخت" if statement.revisions.exists() else "جاری",
            "ناخالص (ریال)": f"{statement.gross_amount_rial:,}",
            "کسورات (ریال)": f"{statement.deduction_amount_rial:,}",
            "خالص (ریال)": f"{statement.net_amount_rial:,}",
            "پرداخت‌شده (ریال)": f"{paid:,}",
            "مانده (ریال)": f"{statement.net_amount_rial - paid:,}",
        }
        if hasattr(statement, "revision_source_event"):
            rows["علت اصلاح"] = statement.revision_source_event.reason
        for index, line in enumerate(statement.lines_snapshot[:100], start=1):
            code = str(line.get("code", ""))
            label = LINE_LABELS.get(code, code)
            sign = "-" if line.get("direction") == "deduction" else ""
            rows[f"ردیف {index} ـ {label} (ریال)"] = (
                f"{sign}{int(line['amount_rial']):,} {line.get('reason', '')}"
            )
        if len(statement.lines_snapshot) > 100:
            rows["توضیح"] = "جزئیات به ۱۰۰ ردیف محدود است؛ جمع مبالغ کامل است."
        return _sheet(rows)


class DoctorCommissionPrintView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request, doctor_id: UUID) -> Response:
        if is_reception(request.user) or not request.user.has_perm(
            "payroll.doctor.commission.view"
        ):
            raise PermissionDenied()
        if set(request.query_params) != {"period_key"}:
            raise ValidationError({"period_key": "A single settlement period is required."})
        period = request.query_params["period_key"]
        if not re.fullmatch(r"J?\d{4}-(0[1-9]|1[0-2])", period):
            raise ValidationError({"period_key": "Invalid settlement period."})
        doctor = get_object_or_404(Doctor, pk=doctor_id)
        allocations = DoctorCommissionPaymentAllocation.objects.filter(
            payment__doctor_id=doctor_id,
            payment__period_key=period,
        )
        totals = (
            allocations.order_by()
            .values("bucket")
            .annotate(
                paid=Sum("amount_rial", filter=Q(payment__reverses_payment__isnull=True)),
                reversed=Sum("amount_rial", filter=Q(payment__reverses_payment__isnull=False)),
            )
        )
        by_bucket = {entry["bucket"]: entry for entry in totals}
        if not by_bucket:
            raise ValidationError({"period_key": "No recorded settlements for this period."})
        rows = {
            "شناسه دوره": f"{doctor.pk}/{period}",
            "پزشک": f"{doctor.first_name} {doctor.last_name}",
            "دوره تسویه": f"{period[1:]} شمسی"
            if period.startswith("J")
            else f"{period} میلادی (قدیمی)",
        }
        net = 0
        for bucket, label in BUCKET_LABELS.items():
            entry: dict[str, Any] = dict(by_bucket.get(bucket, {}))
            paid = entry.get("paid") or 0
            reversed_amount = entry.get("reversed") or 0
            net += paid - reversed_amount
            rows[f"پرداخت {label} (ریال)"] = f"{paid:,}"
            rows[f"برگشت {label} (ریال)"] = f"{reversed_amount:,}"
            rows[f"خالص پرداخت {label} (ریال)"] = f"{paid - reversed_amount:,}"
        rows["خالص کل پرداخت (ریال)"] = f"{net:,}"
        rows["توضیح"] = "جمع پرداخت‌ها و برگشت‌های ثبت‌شده این دوره؛ نه مانده قابل پرداخت."
        return _sheet(rows)
