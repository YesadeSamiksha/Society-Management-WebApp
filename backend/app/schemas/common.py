from decimal import Decimal
from typing import Annotated, Any
from bson import ObjectId
from bson.decimal128 import Decimal128
from pydantic import BeforeValidator, PlainSerializer


def _validate_object_id(v: Any) -> str:
    if isinstance(v, ObjectId):
        return str(v)
    if isinstance(v, str) and ObjectId.is_valid(v):
        return v
    raise ValueError("Invalid ObjectId")


def _validate_decimal(v: Any) -> Decimal:
    if isinstance(v, float):
        raise ValueError("Float is not permitted for monetary values; pass string or Decimal.")
    if isinstance(v, Decimal128):
        return v.to_decimal()
    if isinstance(v, Decimal):
        return v
    if isinstance(v, (int, str)):
        return Decimal(str(v).strip())
    raise ValueError("Invalid monetary value")


PyObjectId = Annotated[str, BeforeValidator(_validate_object_id)]

MoneyDecimal = Annotated[
    Decimal,
    BeforeValidator(_validate_decimal),
    PlainSerializer(lambda x: str(x), return_type=str),
]
