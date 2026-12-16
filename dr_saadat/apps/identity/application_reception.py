"""Reception limits are applied even if a second role grants broader permissions."""

from typing import Any

RECEPTION_ROLE_CODES = ("receptionist", "reception", "secretary")

RECEPTION_DENIED = {
    "treatments.insurance_only.read",
    "treatments.hidden.manage",
    "finance.patient_payment.history",
    "finance.reports",
    "finance.cashbox.view",
    "finance.cashbox.adjust",
    "finance.expense.view",
    "finance.expense.create",
    "finance.expense.reverse",
    "finance.payment_channel.manage",
    "finance.apply_patient_discount",
    "audit.read",
    "payroll.compensation.view",
    "payroll.compensation.manage",
    "payroll.adjustment.manage",
    "payroll.period.manage",
    "payroll.statement.view",
    "payroll.statement.correct",
    "payroll.payment.record",
    "payroll.advance.manage",
    "staff.shift.view",
    "staff.shift.manage",
    "payroll.doctor.commission.view",
    "payroll.doctor.commission.manage",
    "payroll.doctor.commission.pay",
    "payroll.doctor.commission.reverse",
    "insurance.claims.read",
    "insurance.claims.create",
    "insurance.claims.review",
    "insurance.receipts.read",
    "insurance.receipts.create",
    "insurance.referrals.submit",
    "insurance.referrals.revert",
    "treatments.update",
    "treatments.approve",
    "treatments.history.read",
    "treatments.insurance_only.create",
    "users.manage",
    "roles.manage",
    "settings.manage",
    "organizations.manage",
    "workforce.manage",
    "patients.assign_primary_doctor",
}


def is_reception(user: Any) -> bool:
    profile = getattr(user, "identity_profile", None)
    return bool(
        profile
        and not user.is_superuser
        and profile.roles.filter(is_active=True, code__in=RECEPTION_ROLE_CODES).exists()
    )
