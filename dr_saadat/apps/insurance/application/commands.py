"""Transactional commands for insurer and contract administration."""

from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.utils import timezone

from dr_saadat.apps.insurance.models import InsuranceContract, Insurer


class InsuranceDuplicate(Exception):
    """An insurer or contract identifier already exists."""


class InsuranceReferenceUnavailable(Exception):
    """A referenced insurer is missing or inactive."""


class InsuranceStateConflict(Exception):
    """A contract cannot undergo the requested state transition."""


def insurer_snapshot(insurer: Insurer) -> dict[str, Any]:
    return {
        "id": str(insurer.pk),
        "code": insurer.code,
        "name": insurer.name,
        "contact_person": insurer.contact_person,
        "phone": insurer.phone,
        "email": insurer.email,
        "is_active": insurer.is_active,
    }


def contract_snapshot(contract: InsuranceContract) -> dict[str, Any]:
    return {
        "id": str(contract.pk),
        "insurer_id": str(contract.insurer_id),
        "contract_number": contract.contract_number,
        "name": contract.name,
        "valid_from": contract.valid_from.isoformat(),
        "valid_to": contract.valid_to.isoformat() if contract.valid_to else None,
        "status": contract.status,
    }


def create_insurer(*, values: dict[str, Any], actor: Any) -> Insurer:
    try:
        with transaction.atomic():
            return Insurer.objects.create(
                code=values["code"].strip().upper(),
                name=values["name"].strip(),
                contact_person=values.get("contact_person", "").strip(),
                phone=values.get("phone", "").strip(),
                email=values.get("email", "").strip(),
                address=values.get("address", "").strip(),
                notes=values.get("notes", "").strip(),
                is_active=values.get("is_active", True),
                created_by=actor,
                updated_by=actor,
            )
    except IntegrityError as exc:
        raise InsuranceDuplicate("An insurer with this code or name already exists.") from exc


@transaction.atomic
def update_insurer(
    insurer_id: UUID, *, values: dict[str, Any], actor: Any
) -> tuple[Insurer, dict[str, Any]] | None:
    try:
        with transaction.atomic():
            insurer = Insurer.objects.select_for_update().filter(pk=insurer_id).first()
            if insurer is None:
                return None
            before = insurer_snapshot(insurer)
            for field, value in values.items():
                if isinstance(value, str):
                    value = value.strip()
                    if field == "code":
                        value = value.upper()
                setattr(insurer, field, value)
            insurer.updated_by = actor
            insurer.save()
            return insurer, before
    except IntegrityError as exc:
        raise InsuranceDuplicate("An insurer with this code or name already exists.") from exc


def create_contract(*, values: dict[str, Any], actor: Any) -> InsuranceContract:
    try:
        with transaction.atomic():
            insurer = (
                Insurer.objects.select_for_update()
                .filter(pk=values["insurer_id"], is_active=True)
                .first()
            )
            if insurer is None:
                raise InsuranceReferenceUnavailable("Select an existing active insurer.")
            return InsuranceContract.objects.create(
                insurer=insurer,
                contract_number=values["contract_number"].strip().upper(),
                name=values["name"].strip(),
                valid_from=values["valid_from"],
                valid_to=values.get("valid_to"),
                notes=values.get("notes", "").strip(),
                status=InsuranceContract.Status.DRAFT,
                created_by=actor,
                updated_by=actor,
            )
    except IntegrityError as exc:
        raise InsuranceDuplicate(
            "A contract with this number already exists for the selected insurer."
        ) from exc


@transaction.atomic
def update_contract(
    contract_id: UUID, *, values: dict[str, Any], actor: Any
) -> tuple[InsuranceContract, dict[str, Any]] | None:
    try:
        with transaction.atomic():
            contract = (
                InsuranceContract.objects.select_for_update()
                .select_related("insurer")
                .filter(pk=contract_id)
                .first()
            )
            if contract is None:
                return None
            if contract.status != InsuranceContract.Status.DRAFT:
                raise InsuranceStateConflict("Only draft contracts can be edited.")
            before = contract_snapshot(contract)
            for field, value in values.items():
                setattr(contract, field, value.strip() if isinstance(value, str) else value)
            if contract.valid_to is not None and contract.valid_to < contract.valid_from:
                raise InsuranceStateConflict("Contract end date cannot precede its start date.")
            contract.updated_by = actor
            contract.save()
            return contract, before
    except IntegrityError as exc:
        raise InsuranceDuplicate(
            "A contract with this number already exists for the selected insurer."
        ) from exc


@transaction.atomic
def activate_contract(
    contract_id: UUID, *, actor: Any
) -> tuple[InsuranceContract, dict[str, Any]] | None:
    contract = InsuranceContract.objects.select_for_update().filter(pk=contract_id).first()
    if contract is None:
        return None
    insurer = Insurer.objects.select_for_update().filter(pk=contract.insurer_id).first()
    if insurer is None or not insurer.is_active:
        raise InsuranceReferenceUnavailable("The contract insurer is missing or inactive.")
    if contract.status != InsuranceContract.Status.DRAFT:
        raise InsuranceStateConflict("Only draft contracts can be activated.")
    if contract.valid_to is not None and contract.valid_to < timezone.localdate():
        raise InsuranceStateConflict("An expired contract cannot be activated.")

    before = contract_snapshot(contract)
    contract.status = InsuranceContract.Status.ACTIVE
    contract.updated_by = actor
    contract.save(update_fields=["status", "updated_by", "updated_at"])
    return contract, before
