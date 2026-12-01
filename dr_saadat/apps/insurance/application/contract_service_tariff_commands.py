"""Commands for immutable contract-specific insurer service tariff versions."""

from datetime import date
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Max, Q

from dr_saadat.apps.insurance.models import (
    InsuranceContract,
    InsuranceContractServiceTariffVersion,
    InsuranceService,
)


class ContractServiceTariffReferenceUnavailable(Exception):
    """The contract, insurer service, or effective dates are not compatible."""


class ContractServiceTariffOverlap(Exception):
    """The new effective period overlaps an existing contract service tariff."""


def contract_service_tariff_snapshot(
    version: InsuranceContractServiceTariffVersion,
) -> dict[str, Any]:
    return {
        "id": str(version.pk),
        "contract_id": str(version.contract_id),
        "contract_number": version.contract.contract_number,
        "insurance_service_id": str(version.insurance_service_id),
        "insurance_service_code": version.insurance_service.code,
        "insurance_service_title": version.insurance_service.title,
        "version_number": version.version_number,
        "price_rial": version.price_rial,
        "valid_from": version.valid_from.isoformat(),
        "valid_to": version.valid_to.isoformat() if version.valid_to else None,
    }


@transaction.atomic
def create_contract_service_tariff_version(
    *,
    contract_id: UUID,
    values: dict[str, Any],
    actor: Any,
) -> InsuranceContractServiceTariffVersion:
    contract = (
        InsuranceContract.objects.select_for_update()
        .select_related("insurer")
        .filter(pk=contract_id)
        .first()
    )
    service = (
        InsuranceService.objects.select_for_update()
        .filter(pk=values["insurance_service_id"], is_active=True)
        .first()
    )
    if contract is None or service is None or not contract.insurer.is_active:
        raise ContractServiceTariffReferenceUnavailable(
            "Select an existing contract and an active insurer service."
        )
    if service.insurer_id != contract.insurer_id:
        raise ContractServiceTariffReferenceUnavailable(
            "The insurer service must belong to the contract insurer."
        )

    valid_from = values["valid_from"]
    valid_to = values.get("valid_to")
    price_rial = values["price_rial"]
    if valid_to is not None and valid_to < valid_from:
        raise ContractServiceTariffReferenceUnavailable(
            "The tariff end date cannot precede its start date."
        )
    if price_rial > 999_999_999_999:
        raise ContractServiceTariffReferenceUnavailable(
            "The tariff price exceeds the supported Rial range."
        )
    if valid_from < contract.valid_from or (
        contract.valid_to is not None
        and (valid_to is None or valid_to > contract.valid_to)
    ):
        raise ContractServiceTariffReferenceUnavailable(
            "The tariff validity period must be contained within the insurance contract."
        )

    overlapping = InsuranceContractServiceTariffVersion.objects.filter(
        contract=contract,
        insurance_service=service,
        valid_from__lte=valid_to if valid_to is not None else date.max,
    ).filter(Q(valid_to__isnull=True) | Q(valid_to__gte=valid_from))
    if overlapping.exists():
        raise ContractServiceTariffOverlap(
            "The tariff validity period overlaps an existing version for this contract service."
        )

    next_version = (
        InsuranceContractServiceTariffVersion.objects.filter(
            contract=contract,
            insurance_service=service,
        ).aggregate(value=Max("version_number"))["value"]
        or 0
    ) + 1
    try:
        with transaction.atomic():
            return InsuranceContractServiceTariffVersion.objects.create(
                contract=contract,
                insurance_service=service,
                version_number=next_version,
                price_rial=price_rial,
                valid_from=valid_from,
                valid_to=valid_to,
                notes=values.get("notes", "").strip(),
                created_by=actor,
            )
    except IntegrityError as exc:
        raise ContractServiceTariffOverlap(
            "A tariff version with the same effective start or overlapping period already exists."
        ) from exc


def resolve_contract_service_tariff_version(
    *,
    contract_id: UUID,
    insurance_service_id: UUID,
    on_date: date,
) -> InsuranceContractServiceTariffVersion | None:
    return (
        InsuranceContractServiceTariffVersion.objects.select_related(
            "contract__insurer",
            "insurance_service",
        )
        .filter(
            contract_id=contract_id,
            insurance_service_id=insurance_service_id,
            valid_from__lte=on_date,
        )
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=on_date))
        .order_by("-version_number")
        .first()
    )
