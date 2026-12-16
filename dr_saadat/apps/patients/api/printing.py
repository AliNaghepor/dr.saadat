"""Minimal print projections. Scope each child lookup by both UUIDs."""

from uuid import UUID

from django.shortcuts import get_object_or_404
from django.utils import timezone
from persiantools.jdatetime import JalaliDate
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.appointments.models import Appointment
from dr_saadat.apps.clinic.models import ClinicProfile
from dr_saadat.apps.clinic.profile_views import ClinicProfileSerializer
from dr_saadat.apps.finance.models import PatientPaymentTender, PatientZeroReceipt
from dr_saadat.apps.identity.application_reception import is_reception
from dr_saadat.apps.insurance.models import InsuranceReferral
from dr_saadat.apps.patients.models import Patient
from dr_saadat.apps.workforce.application.doctors import get_doctor_summary


class PatientPrintView(APIView):
    permission_classes = [IsAuthenticated]
    permissions = {
        "patient": ("patients.print",),
        "referral": ("insurance.referrals.read", "insurance.referrals.print"),
        "appointment": ("appointments.read", "appointments.print"),
        "payment": ("finance.patient_payment.view", "finance.patient_payment.print"),
        "zero_receipt": ("finance.view_zero_receipt", "finance.patient_payment.print"),
    }

    def get(self, request: Request, patient_id: UUID) -> Response:
        if set(request.query_params) - {"kind", "id"}:
            raise ValidationError({"query": "Unsupported print parameters."})
        kind = request.query_params.get("kind", "patient")
        if kind not in self.permissions or not request.user.has_perms(
            ("patients.read", *self.permissions[kind])
        ):
            raise PermissionDenied()
        patient = get_object_or_404(Patient, pk=patient_id)
        rows = {
            "نام بیمار": f"{patient.first_name} {patient.last_name}",
            "شماره پرونده": patient.file_number,
        }
        if kind != "patient":
            try:
                target = UUID(request.query_params.get("id", ""))
            except ValueError as exc:
                raise ValidationError("شناسه نامعتبر است.") from exc
        if kind == "patient":
            rows.update(
                {
                    "شناسه": patient.national_id or patient.alternate_identifier,
                    "تاریخ تولد": patient.birth_date_jalali,
                    "موبایل": patient.mobile,
                    "تلفن ثابت": patient.landline,
                    "نشانی": patient.address,
                }
            )
        elif kind == "referral":
            letter = get_object_or_404(InsuranceReferral, pk=target, patient_id=patient_id)
            rows.update(
                {
                    "بیمه": letter.insurer.name,
                    "شماره معرفی‌نامه": letter.referral_number,
                    "صدور": str(JalaliDate(letter.issued_on)) if letter.issued_on else "",
                    "انقضا": str(JalaliDate(letter.expires_at)) if letter.expires_at else "",
                    "سقف تعهد (ریال)": f"{letter.cap_amount_rial:,}",
                    "فرانشیز": f"{letter.franchise_percent}٪",
                }
            )
        elif kind == "appointment":
            appointments = Appointment.objects.filter(patient_id=patient_id)
            if is_reception(request.user):
                appointments = appointments.filter(appointment_date__gte=timezone.localdate())
            visit = get_object_or_404(appointments, pk=target)
            rows.update(
                {
                    "نوبت": str(JalaliDate(visit.appointment_date)),
                    "ساعت": visit.start_time.strftime("%H:%M"),
                    "پزشک": (get_doctor_summary(visit.doctor_id) or {}).get("full_name", ""),
                }
            )
        elif kind == "zero_receipt":
            receipts = PatientZeroReceipt.objects.filter(account__patient_id=patient_id)
            if is_reception(request.user) or not request.user.has_perm(
                "finance.patient_payment.history"
            ):
                receipts = receipts.filter(created_at__date=timezone.localdate())
            receipt = get_object_or_404(receipts, pk=target)
            local = timezone.localtime(receipt.created_at)
            rows.update(
                {
                    "شناسه سند": str(target),
                    "تاریخ": str(JalaliDate(local.date())),
                    "ساعت": local.strftime("%H:%M"),
                    "مبلغ پرداختی (ریال)": "0",
                    "علت": receipt.reason,
                }
            )
        else:
            payments = PatientPaymentTender.objects.select_related(
                "ledger_entry", "created_by"
            ).filter(ledger_entry__account__patient_id=patient_id)
            if is_reception(request.user) or not request.user.has_perm(
                "finance.patient_payment.history"
            ):
                payments = payments.filter(created_at__date=timezone.localdate())
            tender = get_object_or_404(payments, ledger_entry_id=target)
            local = timezone.localtime(tender.created_at)
            rows.update(
                {
                    "شماره رسید": f"PAY-{tender.tracking_serial}" if tender.tracking_serial else "",
                    "ثبت‌کننده": tender.created_by.get_full_name(),
                    "تاریخ": str(JalaliDate(local.date())),
                    "ساعت": local.strftime("%H:%M"),
                    "مبلغ پرداختی (ریال)": f"{tender.ledger_entry.amount_rial:,}",
                    "نقدی (ریال)": f"{tender.cash_amount_rial:,}",
                    "کارت (ریال)": f"{tender.card_amount_rial:,}",
                    "واریز بانکی (ریال)": f"{tender.transfer_amount_rial:,}",
                    "از حقوق (ریال)": f"{tender.salary_amount_rial:,}",
                    "پیگیری کارت": tender.tracking_number,
                    "پیگیری واریز": tender.payment_reference,
                }
            )
        profile = get_object_or_404(ClinicProfile, installation__singleton_key=1)
        return Response(
            {
                "clinic": ClinicProfileSerializer(profile).data,
                "rows": {
                    key: str(value) if value is not None else "" for key, value in rows.items()
                },
            },
            headers={"Cache-Control": "private, no-store"},
        )
