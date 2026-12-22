from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional
from pydantic import BaseModel

from app.schemas.common import MoneyDecimal, PyObjectId


class FlatCreate(BaseModel):
    flat_number: str
    wing: Optional[str] = None
    area_label: Optional[str] = None
    unit_area_sqft: MoneyDecimal = Decimal("0.00")
    status: Literal["occupied", "vacant"] = "occupied"


class FlatResponse(FlatCreate):
    id: PyObjectId
    created_at: datetime


class ResidentCreate(BaseModel):
    flat_id: PyObjectId
    full_name: str
    phone: Optional[str] = None
    email: Optional[str] = None
    resident_type: Literal["owner", "tenant"] = "owner"
    is_primary: bool = True
    is_active: bool = True


class ResidentResponse(ResidentCreate):
    id: PyObjectId
    created_at: datetime
