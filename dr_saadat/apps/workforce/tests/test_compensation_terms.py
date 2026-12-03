"""Effective-dated staff compensation agreement constraints."""

from datetime import date
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction

from dr_saadat.apps.workforce.models import StaffCompensationTerm, StaffMember

User = get_user_model()


@pytest.fixture
def staff_compensation_context():
    user = User.objects.create_user(
        username="compensation-term-owner",
        password="Strong-test-password-123",
    )
    staff = StaffMember.objects.create(
        full_name="Compensation Staff",
        position_code="assistant",
        created_by=user,
        updated_by=user,
    )
    return user, staff


@pytest.mark.django_db
def test_staff_compensation_term_records_effective_dated_monthly_terms(
    staff_compensation_context,
):
    user, staff = staff_compensation_context

    term = StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.MONTHLY,
        base_amount_rial=250_000_000,
        overtime_multiplier=Decimal("1.400"),
        reason="Initial employment compensation agreement",
        created_by=user,
    )

    assert term.staff_id == staff.pk
    assert term.effective_to is None
    assert term.base_amount_rial == 250_000_000
    assert staff.compensation_terms.get() == term


@pytest.mark.django_db
def test_staff_compensation_terms_allow_adjacent_non_overlapping_periods(
    staff_compensation_context,
):
    user, staff = staff_compensation_context

    first = StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 3, 31),
        compensation_model=StaffCompensationTerm.CompensationModel.MONTHLY,
        base_amount_rial=200_000_000,
        reason="First term",
        created_by=user,
    )
    second = StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 4, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.MONTHLY,
        base_amount_rial=220_000_000,
        reason="Renewed term",
        created_by=user,
    )

    assert list(staff.compensation_terms.all()) == [second, first]


@pytest.mark.django_db
def test_staff_compensation_terms_reject_overlapping_periods(
    staff_compensation_context,
):
    user, staff = staff_compensation_context
    StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        effective_to=date(2026, 6, 30),
        compensation_model=StaffCompensationTerm.CompensationModel.MONTHLY,
        base_amount_rial=200_000_000,
        reason="Existing term",
        created_by=user,
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        StaffCompensationTerm.objects.create(
            staff=staff,
            effective_from=date(2026, 6, 1),
            effective_to=date(2026, 12, 31),
            compensation_model=StaffCompensationTerm.CompensationModel.MONTHLY,
            base_amount_rial=220_000_000,
            reason="Overlapping term",
            created_by=user,
        )


@pytest.mark.django_db
def test_staff_compensation_terms_reject_invalid_effective_date_range(
    staff_compensation_context,
):
    user, staff = staff_compensation_context

    with pytest.raises(IntegrityError), transaction.atomic():
        StaffCompensationTerm.objects.create(
            staff=staff,
            effective_from=date(2026, 12, 31),
            effective_to=date(2026, 1, 1),
            compensation_model=StaffCompensationTerm.CompensationModel.MONTHLY,
            base_amount_rial=200_000_000,
            reason="Invalid date range",
            created_by=user,
        )


@pytest.mark.django_db
def test_staff_compensation_terms_require_positive_hourly_and_shift_rates(
    staff_compensation_context,
):
    user, staff = staff_compensation_context

    with pytest.raises(IntegrityError), transaction.atomic():
        StaffCompensationTerm.objects.create(
            staff=staff,
            effective_from=date(2026, 1, 1),
            compensation_model=StaffCompensationTerm.CompensationModel.HOURLY,
            hourly_amount_rial=0,
            reason="Invalid hourly rate",
            created_by=user,
        )

    with pytest.raises(IntegrityError), transaction.atomic():
        StaffCompensationTerm.objects.create(
            staff=staff,
            effective_from=date(2026, 1, 1),
            compensation_model=StaffCompensationTerm.CompensationModel.PER_SHIFT,
            per_shift_amount_rial=0,
            reason="Invalid shift rate",
            created_by=user,
        )


@pytest.mark.django_db
def test_staff_compensation_terms_are_append_only(staff_compensation_context):
    user, staff = staff_compensation_context
    term = StaffCompensationTerm.objects.create(
        staff=staff,
        effective_from=date(2026, 1, 1),
        compensation_model=StaffCompensationTerm.CompensationModel.MONTHLY,
        base_amount_rial=200_000_000,
        reason="Original terms",
        created_by=user,
    )

    with pytest.raises(IntegrityError), transaction.atomic():
        StaffCompensationTerm.objects.filter(pk=term.pk).update(
            base_amount_rial=300_000_000
        )

    with pytest.raises(IntegrityError), transaction.atomic():
        term.delete()
