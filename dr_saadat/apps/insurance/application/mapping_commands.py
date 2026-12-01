"""Transactional commands for tariff-to-insurer-service mappings."""

from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction

from dr_saadat.apps.insurance.models import (
    InsuranceService,
    Tariff,
    TariffInsuranceServiceMapping,
)


class TariffInsuranceMappingReferenceUnavailable(Exception):
    """A tariff or insurer service is missing or inactive."""


class TariffInsuranceMappingDuplicate(Exception):
    """An active mapping already exists for this tariff and service."""


def tariff_insurance_mapping_snapshot(
    mapping: TariffInsuranceServiceMapping,
) -> dict[str, Any]:
    return {
        "id": str(mapping.pk),
        "tariff_id": str(mapping.tariff_id),
        "tariff_code": mapping.tariff.code,
        "insurance_service_id": str(mapping.insurance_service_id),
        "insurer_id": str(mapping.insurance_service.insurer_id),
        "insurance_service_code": mapping.insurance_service.code,
        "is_active": mapping.is_active,
    }


@transaction.atomic
def create_tariff_insurance_mapping(
    *, tariff_id: UUID, insurance_service_id: UUID, actor: Any
) -> TariffInsuranceServiceMapping:
    tariff = Tariff.objects.select_for_update().filter(pk=tariff_id, is_active=True).first()
    service = (
        InsuranceService.objects.select_for_update()
        .select_related("insurer")
        .filter(pk=insurance_service_id, is_active=True, insurer__is_active=True)
        .first()
    )
    if tariff is None or service is None:
        raise TariffInsuranceMappingReferenceUnavailable(
            "Select an active tariff and an active service of an active insurer."
        )
    if TariffInsuranceServiceMapping.objects.filter(
        tariff=tariff, insurance_service=service, is_active=True
    ).exists():
        raise TariffInsuranceMappingDuplicate("An active mapping already exists for this pair.")
    try:
        with transaction.atomic():
            return TariffInsuranceServiceMapping.objects.create(
                tariff=tariff,
                insurance_service=service,
                created_by=actor,
                updated_by=actor,
            )
    except IntegrityError as exc:
        raise TariffInsuranceMappingDuplicate(
            "An active mapping already exists for this pair."
        ) from exc


@transaction.atomic
def update_tariff_insurance_mapping(
    mapping_id: UUID, *, values: dict[str, Any], actor: Any
) -> tuple[TariffInsuranceServiceMapping, dict[str, Any]] | None:
    mapping = (
        TariffInsuranceServiceMapping.objects.select_for_update()
        .select_related("tariff", "insurance_service__insurer")
        .filter(pk=mapping_id)
        .first()
    )
    if mapping is None:
        return None
    if values.get("is_active") and (
        not mapping.tariff.is_active
        or not mapping.insurance_service.is_active
        or not mapping.insurance_service.insurer.is_active
    ):
        raise TariffInsuranceMappingReferenceUnavailable(
            "An inactive tariff, service, or insurer cannot be reactivated."
        )
    before = tariff_insurance_mapping_snapshot(mapping)
    mapping.is_active = values["is_active"]
    mapping.updated_by = actor
    try:
        with transaction.atomic():
            mapping.save(update_fields=("is_active", "updated_by", "updated_at"))
    except IntegrityError as exc:
        raise TariffInsuranceMappingDuplicate(
            "An active mapping already exists for this pair."
        ) from exc
    return mapping, before
