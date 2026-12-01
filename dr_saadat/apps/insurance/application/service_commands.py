"""Transactional commands for insurer-owned service catalog records."""

from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction

from dr_saadat.apps.insurance.models import InsuranceService, Insurer


class InsuranceServiceDuplicate(Exception):
    """The insurer already has a service with this code."""


class InsuranceServiceReferenceUnavailable(Exception):
    """The selected insurer is missing or inactive."""


def insurance_service_snapshot(service: InsuranceService) -> dict[str, Any]:
    return {
        "id": str(service.pk),
        "insurer_id": str(service.insurer_id),
        "insurer_code": service.insurer.code,
        "code": service.code,
        "title": service.title,
        "description": service.description,
        "is_active": service.is_active,
    }


def create_insurance_service(*, values: dict[str, Any], actor: Any) -> InsuranceService:
    try:
        with transaction.atomic():
            insurer = (
                Insurer.objects.select_for_update()
                .filter(pk=values["insurer_id"], is_active=True)
                .first()
            )
            if insurer is None:
                raise InsuranceServiceReferenceUnavailable(
                    "Select an existing active insurer."
                )
            return InsuranceService.objects.create(
                insurer=insurer,
                code=values["code"].strip().upper(),
                title=values["title"].strip(),
                description=values.get("description", "").strip(),
                is_active=values.get("is_active", True),
                created_by=actor,
                updated_by=actor,
            )
    except IntegrityError as exc:
        raise InsuranceServiceDuplicate(
            "This insurer already has a service with the supplied code."
        ) from exc


@transaction.atomic
def update_insurance_service(
    service_id: UUID, *, values: dict[str, Any], actor: Any
) -> tuple[InsuranceService, dict[str, Any]] | None:
    service = (
        InsuranceService.objects.select_for_update()
        .select_related("insurer")
        .filter(pk=service_id)
        .first()
    )
    if service is None:
        return None

    before = insurance_service_snapshot(service)
    for field, value in values.items():
        setattr(service, field, value.strip() if isinstance(value, str) else value)
    service.updated_by = actor
    service.save()
    return service, before
