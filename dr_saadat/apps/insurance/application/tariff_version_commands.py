"""Transactional commands for insurer-owned immutable tariff versions."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from django.db import IntegrityError, transaction
from django.db.models import Max
from django.http import HttpRequest

from dr_saadat.apps.audit.application.record import record_event
from dr_saadat.apps.insurance.models import (
    InsuranceTariffItem,
    InsuranceTariffVersion,
    Insurer,
)


class InsuranceTariffVersionReferenceUnavailable(Exception):
    """The selected insurer is unavailable."""


class InsuranceTariffVersionInvalid(Exception):
    """The tariff version payload violates catalogue invariants."""


class InsuranceTariffVersionStatusConflict(InsuranceTariffVersionInvalid):
    """The confirmed version status change cannot safely be applied."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class InsuranceTariffVersionNotFound(Exception):
    """The version does not belong to the requested insurer."""


@transaction.atomic
def change_insurance_tariff_version_status(
    *,
    insurer_id: UUID,
    version_id: UUID,
    is_active: bool,
    expected_affected_count: int,
    actor: Any,
    request: HttpRequest | None = None,
) -> tuple[InsuranceTariffVersion, int, str | None]:
    """Change one version's applicability without rewriting any service prices."""
    # Use the same lock as creation: locking only the selected version would
    # permit a competing version to activate before this update commits.
    insurer = Insurer.objects.select_for_update().filter(pk=insurer_id).first()
    if insurer is None:
        raise InsuranceTariffVersionNotFound
    versions = InsuranceTariffVersion.objects.filter(insurer=insurer)
    version = versions.filter(pk=version_id).first()
    if version is None:
        raise InsuranceTariffVersionNotFound

    affected_count = version.items.count() if version.is_active != is_active else 0
    if affected_count != expected_affected_count:
        raise InsuranceTariffVersionStatusConflict("tariff_version_status_changed")
    if version.is_active == is_active:
        return version, 0, None
    if is_active and not insurer.is_active:
        raise InsuranceTariffVersionStatusConflict("tariff_version_inactive_insurer")
    if is_active and versions.exclude(pk=version.pk).filter(is_active=True).exists():
        raise InsuranceTariffVersionStatusConflict("tariff_version_active_conflict")

    before = {
        "id": str(version.pk),
        "insurer_id": str(insurer.pk),
        "version_number": version.version_number,
        "is_active": version.is_active,
        "affected_count": affected_count,
    }
    version.is_active = is_active
    version.save(update_fields=["is_active"])
    event = record_event(
        actor=actor,
        action="insurance.tariff_version.activated"
        if is_active
        else "insurance.tariff_version.deactivated",
        module="insurance",
        object_type="insurance_tariff_version",
        object_id=str(version.pk),
        before_data=before,
        after_data={**before, "is_active": is_active},
        request=request,
        tracking_prefix="INS",
    )
    return version, affected_count, event.tracking_code


def insurance_tariff_version_snapshot(version: InsuranceTariffVersion) -> dict[str, Any]:
    return {
        "id": str(version.pk),
        "insurer_id": str(version.insurer_id),
        "version_number": version.version_number,
        "is_active": version.is_active,
        "items": [
            {
                "id": str(item.pk),
                "code": item.code,
                "description": item.description,
                "price_rial": item.price_rial,
            }
            for item in version.items.order_by("code", "pk")
        ],
    }


@transaction.atomic
def create_insurance_tariff_version(
    *, insurer_id: UUID, values: dict[str, Any], actor: Any
) -> InsuranceTariffVersion:
    insurer = Insurer.objects.select_for_update().filter(pk=insurer_id, is_active=True).first()
    if insurer is None:
        raise InsuranceTariffVersionReferenceUnavailable(
            "The insurer does not exist or is inactive."
        )

    items = values["items"]
    if not items:
        raise InsuranceTariffVersionInvalid("A tariff version must contain at least one service.")

    latest_version = InsuranceTariffVersion.objects.filter(insurer=insurer).aggregate(
        value=Max("version_number")
    )["value"]
    next_version = (latest_version or 0) + 1

    # Locking the insurer serializes version creation for this insurer only.
    InsuranceTariffVersion.objects.filter(insurer=insurer, is_active=True).update(is_active=False)
    try:
        version = InsuranceTariffVersion.objects.create(
            insurer=insurer,
            version_number=next_version,
            is_active=True,
            notes=values.get("notes", "").strip(),
            created_by=actor,
        )
        InsuranceTariffItem.objects.bulk_create(
            [
                InsuranceTariffItem(
                    tariff_version=version,
                    code=item["code"].strip(),
                    description=item["description"].strip(),
                    price_rial=item["price_rial"],
                )
                for item in items
            ]
        )
    except IntegrityError as exc:
        raise InsuranceTariffVersionInvalid(
            "The tariff version could not be created; check service codes and prices."
        ) from exc
    return version


def get_insurance_tariff_version(
    *, insurer_id: UUID, version_id: UUID
) -> InsuranceTariffVersion | None:
    return (
        InsuranceTariffVersion.objects.select_related("insurer")
        .prefetch_related("items")
        .filter(pk=version_id, insurer_id=insurer_id)
        .first()
    )
