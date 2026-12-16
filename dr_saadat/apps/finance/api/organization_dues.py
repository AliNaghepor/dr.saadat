"""Read-only, permission-scoped organization installment due register."""

from datetime import date, timedelta
from typing import Any

from django.db.models import BigIntegerField, Count, F, OuterRef, QuerySet, Subquery, Sum, Value
from django.db.models.functions import Coalesce
from django.http import QueryDict
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.core.api.pagination import BoundedPageNumberPagination
from dr_saadat.apps.finance.models import (
    PatientInstallment,
    PatientInstallmentPayment,
    PatientInstallmentPlanRevision,
)
from dr_saadat.apps.identity.application_reception import is_reception

ORG = "revision__plan__account__patient__organization"
PATIENT = "revision__plan__account__patient"


def get_date(query: QueryDict, name: str, default: date | None) -> date | None:
    value = query.get(name)
    if value is None:
        return default
    try:
        if len(value) != 10:
            raise ValueError
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValidationError({name: "Use YYYY-MM-DD."}) from exc


class OrganizationInstallmentDuesView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        if is_reception(request.user) or not request.user.has_perms(
            (
                "finance.reports",
                "finance.view_installment_plan",
                "patients.read",
            )
        ):
            raise PermissionDenied()
        query = request.query_params
        if set(query) - {
            "date_from",
            "date_to",
            "organization_id",
            "due_date",
            "page",
            "page_size",
        }:
            raise ValidationError({"query": "Unsupported filters."})
        today = timezone.localdate()
        start = get_date(query, "date_from", today)
        end = get_date(query, "date_to", today + timedelta(days=30))
        assert start is not None and end is not None
        if end < start or end - start > timedelta(days=93):
            raise ValidationError({"date_to": "Use a range of at most 94 days."})

        latest = (
            PatientInstallmentPlanRevision.objects.filter(plan_id=OuterRef("revision__plan_id"))
            .order_by("-revision_number")
            .values("pk")[:1]
        )
        paid = (
            PatientInstallmentPayment.objects.filter(installment_id=OuterRef("pk"))
            .order_by()
            .values("installment_id")
            .annotate(total=Sum("amount_rial"))
            .values("total")
        )
        rows: QuerySet[Any, Any] = (
            PatientInstallment.objects.filter(
                revision_id=Subquery(latest),
                cancellation__isnull=True,
                due_date__range=(start, end),
                **{ORG + "__isnull": False},
            )
            .annotate(
                remaining_rial=F("amount_rial")
                - F("carried_paid_amount_rial")
                - Coalesce(
                    Subquery(paid, output_field=BigIntegerField()),
                    Value(0),
                    output_field=BigIntegerField(),
                ),
                organization_id=F(ORG + "_id"),
                organization_name=F(ORG + "__name"),
            )
            .filter(remaining_rial__gt=0)
            .order_by()
        )

        org = query.get("organization_id")
        day = get_date(query, "due_date", None)
        if (org is None) != (day is None):
            raise ValidationError(
                {"organization_id": "Provide organization_id and due_date together."}
            )
        if org is None:
            rows = (
                rows.values("organization_id", "organization_name", "due_date")
                .annotate(
                    patient_count=Count(PATIENT, distinct=True),
                    installment_count=Count("pk"),
                    due_rial=Sum("remaining_rial"),
                )
                .order_by("due_date", "organization_name", "organization_id")
            )
        else:
            if (
                not 1 <= len(org) <= 19
                or not org.isascii()
                or not org.isdecimal()
                or not 1 <= int(org) <= 2**63 - 1
            ):
                raise ValidationError(
                    {"organization_id": "Use a positive organization identifier."}
                )
            rows = (
                rows.filter(organization_id=int(org), due_date=day)
                .annotate(
                    patient_id=F(PATIENT + "_id"),
                    first_name=F(PATIENT + "__first_name"),
                    last_name=F(PATIENT + "__last_name"),
                    file_number=F(PATIENT + "__file_number"),
                )
                .values(
                    "id",
                    "patient_id",
                    "first_name",
                    "last_name",
                    "file_number",
                    "sequence",
                    "remaining_rial",
                )
                .order_by("last_name", "first_name", "file_number", "sequence", "pk")
            )

        pagination = BoundedPageNumberPagination()
        matched = pagination.paginate_queryset(rows, request, view=self)
        assert matched is not None
        return pagination.get_paginated_response(matched)
