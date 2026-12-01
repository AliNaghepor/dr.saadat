"""Transactional commands for insurer and contract administration."""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Max, Q
from django.utils import timezone

from dr_saadat.apps.insurance.models import (
    InsuranceContract,
    InsuranceContractServiceTariffVersion,
    Insurer,
    Tariff,
    TariffCategory,
    TariffVersion,
)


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
        "franchise_percent": str(contract.franchise_percent),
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
                franchise_percent=values.get("franchise_percent", Decimal("0.00")),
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
            tariff_versions = InsuranceContractServiceTariffVersion.objects.filter(
                contract=contract
            )
            if tariff_versions.filter(valid_from__lt=contract.valid_from).exists():
                raise InsuranceStateConflict(
                    "The contract start date cannot move after an existing service tariff starts."
                )
            if contract.valid_to is not None and tariff_versions.filter(
                Q(valid_to__isnull=True) | Q(valid_to__gt=contract.valid_to)
            ).exists():
                raise InsuranceStateConflict(
                    "The contract end date cannot precede an existing service tariff end date."
                )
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


class TariffDuplicate(Exception):
    """A tariff category or tariff code already exists."""


class TariffReferenceUnavailable(Exception):
    """A referenced category or tariff is missing or inactive."""


class TariffStateConflict(Exception):
    """A tariff cannot undergo the requested change."""


class TariffVersionOverlap(Exception):
    """A tariff price period overlaps an existing version."""


def tariff_category_snapshot(category: TariffCategory) -> dict[str, Any]:
    return {
        "id": str(category.pk),
        "code": category.code,
        "name": category.name,
        "is_active": category.is_active,
        "sort_order": category.sort_order,
    }


def tariff_snapshot(tariff: Tariff) -> dict[str, Any]:
    return {
        "id": str(tariff.pk),
        "code": tariff.code,
        "name": tariff.name,
        "category_id": str(tariff.category_id),
        "category_code": tariff.category.code,
        "is_active": tariff.is_active,
    }


def tariff_version_snapshot(version: TariffVersion) -> dict[str, Any]:
    return {
        "id": str(version.pk),
        "tariff_id": str(version.tariff_id),
        "version_number": version.version_number,
        "price_rial": version.price_rial,
        "valid_from": version.valid_from.isoformat(),
        "valid_to": version.valid_to.isoformat() if version.valid_to else None,
    }


def create_tariff_category(*, values: dict[str, Any], actor: Any) -> TariffCategory:
    try:
        with transaction.atomic():
            return TariffCategory.objects.create(
                code=values["code"].strip().upper(),
                name=values["name"].strip(),
                description=values.get("description", "").strip(),
                sort_order=values.get("sort_order", 0),
                is_active=values.get("is_active", True),
                created_by=actor,
                updated_by=actor,
            )
    except IntegrityError as exc:
        raise TariffDuplicate("A tariff category with this code or name already exists.") from exc


@transaction.atomic
def update_tariff_category(
    category_id: UUID, *, values: dict[str, Any], actor: Any
) -> tuple[TariffCategory, dict[str, Any]] | None:
    try:
        with transaction.atomic():
            category = TariffCategory.objects.select_for_update().filter(pk=category_id).first()
            if category is None:
                return None
            before = tariff_category_snapshot(category)
            for field, value in values.items():
                setattr(category, field, value.strip() if isinstance(value, str) else value)
            category.updated_by = actor
            category.save()
            return category, before
    except IntegrityError as exc:
        raise TariffDuplicate("A tariff category with this name already exists.") from exc


def create_tariff(*, values: dict[str, Any], actor: Any) -> Tariff:
    try:
        with transaction.atomic():
            category = (
                TariffCategory.objects.select_for_update()
                .filter(pk=values["category_id"], is_active=True)
                .first()
            )
            if category is None:
                raise TariffReferenceUnavailable("Select an existing active tariff category.")
            return Tariff.objects.create(
                code=values["code"].strip().upper(),
                name=values["name"].strip(),
                category=category,
                description=values.get("description", "").strip(),
                is_active=values.get("is_active", True),
                created_by=actor,
                updated_by=actor,
            )
    except IntegrityError as exc:
        raise TariffDuplicate("A tariff with this code already exists.") from exc


@transaction.atomic
def update_tariff(
    tariff_id: UUID, *, values: dict[str, Any], actor: Any
) -> tuple[Tariff, dict[str, Any]] | None:
    try:
        with transaction.atomic():
            tariff = (
                Tariff.objects.select_for_update()
                .select_related("category")
                .filter(pk=tariff_id)
                .first()
            )
            if tariff is None:
                return None
            before = tariff_snapshot(tariff)
            category_id = values.get("category_id")
            if category_id is not None and category_id != tariff.category_id:
                if tariff.versions.exists():
                    raise TariffStateConflict(
                        "A tariff category cannot change after price versions exist."
                    )
                category = (
                    TariffCategory.objects.select_for_update()
                    .filter(pk=category_id, is_active=True)
                    .first()
                )
                if category is None:
                    raise TariffReferenceUnavailable("Select an existing active tariff category.")
                tariff.category = category
            for field, value in values.items():
                if field != "category_id":
                    setattr(tariff, field, value.strip() if isinstance(value, str) else value)
            tariff.updated_by = actor
            tariff.save()
            return tariff, before
    except IntegrityError as exc:
        raise TariffDuplicate("A tariff with this code already exists.") from exc


@transaction.atomic
def create_tariff_version(tariff_id: UUID, *, values: dict[str, Any], actor: Any) -> TariffVersion:
    try:
        with transaction.atomic():
            tariff = Tariff.objects.select_for_update().filter(pk=tariff_id, is_active=True).first()
            if tariff is None:
                raise TariffReferenceUnavailable("Select an existing active tariff.")
            valid_from = values["valid_from"]
            valid_to = values.get("valid_to")
            if valid_to is not None and valid_to < valid_from:
                raise TariffStateConflict("Price end date cannot precede its start date.")

            upper_bound = valid_to or date.max
            overlaps = (
                TariffVersion.objects.filter(
                    tariff=tariff,
                    valid_from__lte=upper_bound,
                )
                .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=valid_from))
                .exists()
            )
            if overlaps:
                raise TariffVersionOverlap(
                    "The effective date range overlaps an existing tariff version."
                )

            current_max = TariffVersion.objects.filter(tariff=tariff).aggregate(
                maximum=Max("version_number")
            )["maximum"]
            version = TariffVersion.objects.create(
                tariff=tariff,
                version_number=(current_max or 0) + 1,
                price_rial=values["price_rial"],
                valid_from=valid_from,
                valid_to=valid_to,
                notes=values.get("notes", "").strip(),
                created_by=actor,
            )
            return version
    except IntegrityError as exc:
        raise TariffVersionOverlap(
            "A concurrent request created an overlapping tariff version."
        ) from exc


def resolve_tariff_version(tariff_id: UUID, *, on_date: date) -> TariffVersion | None:
    tariff = Tariff.objects.filter(pk=tariff_id, is_active=True).first()
    if tariff is None:
        return None
    matches = list(
        TariffVersion.objects.filter(
            tariff=tariff,
            valid_from__lte=on_date,
        )
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=on_date))
        .order_by("-version_number")[:2]
    )
    if len(matches) > 1:
        raise TariffVersionOverlap("More than one tariff version is valid on the requested date.")
    return matches[0] if matches else None
