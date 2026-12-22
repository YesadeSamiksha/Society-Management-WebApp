from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Union
from bson.decimal128 import Decimal128

ZERO = Decimal("0.00")
TWO_PLACES = Decimal("0.01")


def to_decimal(value: Any) -> Decimal:
    """Convert Decimal128, int, str, or Decimal to Python Decimal (rejects float)."""
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return value
    if isinstance(value, Decimal128):
        return value.to_decimal()
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        return Decimal(value.strip())
    if isinstance(value, float):
        raise TypeError("Float values are prohibited for monetary calculations; use Decimal or str.")
    raise TypeError(f"Unsupported monetary type: {type(value)}")


def to_decimal128(value: Union[Decimal, Decimal128, int, str]) -> Decimal128:
    """Convert monetary value to BSON Decimal128."""
    if isinstance(value, Decimal128):
        return value
    return Decimal128(to_decimal(value))


def round_currency(value: Union[Decimal, Decimal128, int, str]) -> Decimal:
    """Round monetary total to 2 decimal places using ROUND_HALF_UP."""
    return to_decimal(value).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
