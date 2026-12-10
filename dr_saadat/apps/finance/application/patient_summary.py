"""Use the posted ledger projection and only the latest schedule of each plan."""
from uuid import UUID

from django.db.models import OuterRef, Subquery, Sum

from dr_saadat.apps.finance.models import PatientAccount, PatientInstallment, PatientInstallmentPlanRevision


def patient_summary(patient_id: UUID) -> dict[str, int]:
    balance = PatientAccount.objects.filter(patient_id=patient_id).values_list("balance_rial", flat=True).first()
    latest = PatientInstallmentPlanRevision.objects.filter(
        plan_id=OuterRef("revision__plan_id")
    ).order_by("-revision_number").values("pk")[:1]
    rows = PatientInstallment.objects.filter(
        revision__plan__account__patient_id=patient_id, revision_id=Subquery(latest)
    ).annotate(paid=Sum("payments__amount_rial"))
    remaining = sum(row.amount_rial - row.carried_paid_amount_rial - (row.paid or 0) for row in rows)
    return {"balance_rial": balance or 0, "installment_remaining_rial": remaining}
