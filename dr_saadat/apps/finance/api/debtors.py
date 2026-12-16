"""Paginated read-only register for ordinary patient debt and installment balances."""

from django.db.models import BigIntegerField, F, OuterRef, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.finance.models import (
    PatientAccount,
    PatientInstallment,
    PatientInstallmentPayment,
    PatientInstallmentPlanRevision,
)
from dr_saadat.apps.identity.application_reception import is_reception


class DebtorsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        if is_reception(request.user) or not request.user.has_perms(
            ("finance.reports", "patients.read")
        ):
            raise PermissionDenied()
        if set(request.query_params) - {"page", "page_size"}:
            raise ValidationError({"query": "Unsupported filters."})

        # Limit the query to positive projections and paginate before calculating
        # installment subtotals. No patient-by-patient requests or clinic-wide scan in the UI.
        accounts = (
            PatientAccount.objects.filter(balance_rial__gt=0)
            .order_by("-balance_rial", "pk")
            .values(
                "patient_id",
                "patient__file_number",
                "patient__first_name",
                "patient__last_name",
                "balance_rial",
            )
        )
        paginator = BoundedPageNumberPagination()
        page = paginator.paginate_queryset(accounts, request, view=self)
        assert page is not None
        ids = [row["patient_id"] for row in page]
        latest = (
            PatientInstallmentPlanRevision.objects.filter(
                plan_id=OuterRef("revision__plan_id"),
            )
            .order_by("-revision_number")
            .values("pk")[:1]
        )
        paid = (
            PatientInstallmentPayment.objects.filter(
                installment_id=OuterRef("pk"),
            )
            .order_by()
            .values("installment_id")
            .annotate(total=Sum("amount_rial"))
            .values("total")
        )
        patient = "revision__plan__account__patient_id"
        amounts = (
            PatientInstallment.objects.filter(
                revision_id=Subquery(latest),
                cancellation__isnull=True,
                **{patient + "__in": ids},
            )
            .order_by()
            .values(patient)
            .annotate(
                total=Sum(
                    F("amount_rial")
                    - F("carried_paid_amount_rial")
                    - Coalesce(
                        Subquery(paid, output_field=BigIntegerField()),
                        Value(0),
                        output_field=BigIntegerField(),
                    ),
                )
            )
        )
        plans = {row[patient]: row["total"] for row in amounts}
        results = []
        for row in page:
            remaining = plans.get(row["patient_id"], 0)
            results.append(
                {
                    "patient_id": row["patient_id"],
                    "file_number": row["patient__file_number"],
                    "first_name": row["patient__first_name"],
                    "last_name": row["patient__last_name"],
                    "balance_rial": row["balance_rial"],
                    "installment_remaining_rial": remaining,
                    "ordinary_debt_rial": max(0, row["balance_rial"] - remaining),
                }
            )
        return paginator.get_paginated_response(results)
