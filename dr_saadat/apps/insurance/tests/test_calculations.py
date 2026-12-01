"""Tests for exact insurance Rial calculations."""

from decimal import Decimal

import pytest

from dr_saadat.apps.insurance.application.calculations import (
    calculate_franchise_amount,
    round_rial_up,
)


@pytest.mark.parametrize(
    ("amount", "expected"),
    [
        (Decimal("10.0"), Decimal("10")),
        (Decimal("10.1"), Decimal("11")),
        (Decimal("10.5"), Decimal("11")),
        (Decimal("10.9"), Decimal("11")),
        (Decimal("0.01"), Decimal("1")),
        (Decimal("0"), Decimal("0")),
    ],
)
def test_round_rial_up(amount: Decimal, expected: Decimal) -> None:
    assert round_rial_up(amount) == expected


@pytest.mark.parametrize(
    ("base_amount", "percent", "expected"),
    [
        (10_000, Decimal("10.00"), Decimal("1000")),
        (1_001, Decimal("10.00"), Decimal("101")),
        (105, Decimal("10.00"), Decimal("11")),
        (2_000, Decimal("0.00"), Decimal("0")),
        (2_000, Decimal("100.00"), Decimal("2000")),
        (0, Decimal("75.00"), Decimal("0")),
    ],
)
def test_calculate_franchise_amount(
    base_amount: int,
    percent: Decimal,
    expected: Decimal,
) -> None:
    assert calculate_franchise_amount(base_amount, percent) == expected


@pytest.mark.parametrize(
    ("base_amount", "percent"),
    [
        (-1, Decimal("10")),
        (Decimal("10.5"), Decimal("10")),
        (100, Decimal("-0.01")),
        (100, Decimal("100.01")),
        (100, Decimal("NaN")),
    ],
)
def test_calculate_franchise_amount_rejects_invalid_inputs(
    base_amount: int | Decimal,
    percent: Decimal,
) -> None:
    with pytest.raises(ValueError):
        calculate_franchise_amount(base_amount, percent)


def test_rial_rounding_rejects_float_inputs() -> None:
    with pytest.raises(TypeError):
        round_rial_up(10.1)  # type: ignore[arg-type]
