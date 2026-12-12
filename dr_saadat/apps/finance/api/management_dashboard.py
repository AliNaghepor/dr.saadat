"""Authenticated management dashboard API."""

from datetime import date, timedelta

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from dr_saadat.apps.finance.application.management_dashboard import management_dashboard
from dr_saadat.apps.identity.application_reception import is_reception


class ManagementDashboardView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(operation_id="management_dashboard", responses={200: dict})
    def get(self, request: Request) -> Response:
        if is_reception(request.user) or not request.user.has_perm("finance.reports"):
            raise PermissionDenied()
        query = request.query_params
        if set(query) != {"date_from", "date_to"} or any(
            len(query.getlist(key)) != 1 for key in query
        ):
            raise ValidationError({"query": "Supply date_from and date_to exactly once."})
        try:
            start = date.fromisoformat(query["date_from"])
            end = date.fromisoformat(query["date_to"])
        except ValueError as exc:
            raise ValidationError({"query": "Use ISO dates."}) from exc
        if start > end or end - start > timedelta(days=366):
            raise ValidationError({"query": "Choose a range of at most 367 days."})
        response = Response(management_dashboard(request.user, start, end))
        response["Cache-Control"] = "private, no-store"
        return response
