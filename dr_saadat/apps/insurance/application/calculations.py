"""Exact Rial arithmetic primitives for insurance calculations."""

from decimal import ROUND_CEILING, Decimal
from typing import TypeAlias

RialInput: TypeAlias = Decimal | int


def _as_decimal(value: RialInput, *, field_name: str) -> Decimal:
    """Convert supported numeric inputs without introducing binary float errors."""
    if isinstance(value, bool) or isinstance(value, float):
        raise TypeError(f"{field_name} must be an int or Decimal, not a float.")
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError(f"{field_name} must be finite.")
        return value
    raise TypeError(f"{field_name} must be an int or Decimal.")


def round_rial_up(amount_rial: RialInput) -> Decimal:
    """Round a non-negative Rial amount upward to the next whole Rial."""
    amount = _as_decimal(amount_rial, field_name="amount_rial")
    if amount < 0:
        raise ValueError("Rial amounts cannot be negative.")
    return amount.to_integral_value(rounding=ROUND_CEILING)


def calculate_franchise_amount(
    base_amount_rial: RialInput,
    franchise_percent: RialInput,
) -> Decimal:
    """Calculate a franchise amount and round every fractional Rial upward."""
    base_amount = _as_decimal(base_amount_rial, field_name="base_amount_rial")
    percent = _as_decimal(franchise_percent, field_name="franchise_percent")

    if base_amount < 0:
        raise ValueError("The franchise base amount cannot be negative.")
    if base_amount != base_amount.to_integral_value():
        raise ValueError("The franchise base amount must be a whole Rial amount.")
    if percent < 0 or percent > 100:
        raise ValueError("The franchise percentage must be between 0 and 100.")

    unrounded_amount = base_amount * percent / Decimal("100")
    return round_rial_up(unrounded_amount)
