import re
from datetime import datetime
from decimal import Decimal
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator

from app.schemas.common import MoneyDecimal, PyObjectId

_PHONE_RE = re.compile(r"^[0-9+\-\s]{7,15}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_flat_number(v: str) -> str:
    cleaned = re.sub(r"\s+", " ", v.strip()).upper()
    if not cleaned:
        raise ValueError("Flat number is required.")
    return cleaned


class FlatCreate(BaseModel):
    flat_number: str = Field(..., min_length=1, max_length=40)
    wing: Optional[str] = Field(default=None, max_length=20)
    area_label: Optional[str] = Field(default=None, max_length=100)
    unit_area_sqft: MoneyDecimal = Field(..., gt=Decimal("0"))
    status: Literal["occupied", "vacant"] = "occupied"
    is_active: bool = True

    @field_validator("flat_number")
    @classmethod
    def validate_flat_number(cls, v: str) -> str:
        return _normalize_flat_number(v)


class FlatUpdate(BaseModel):
    flat_number: Optional[str] = Field(default=None, min_length=1, max_length=40)
    wing: Optional[str] = Field(default=None, max_length=20)
    area_label: Optional[str] = Field(default=None, max_length=100)
    unit_area_sqft: Optional[MoneyDecimal] = Field(default=None, gt=Decimal("0"))
    status: Optional[Literal["occupied", "vacant"]] = None
    is_active: Optional[bool] = None

    @field_validator("flat_number")
    @classmethod
    def validate_flat_number(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return _normalize_flat_number(v)


class FlatResponse(FlatCreate):
    id: PyObjectId
    created_at: datetime


class ResidentCreate(BaseModel):
    flat_id: PyObjectId
    full_name: str = Field(..., min_length=1, max_length=120)
    phone: Optional[str] = None
    email: Optional[str] = None
    resident_type: Literal["owner", "tenant"] = "owner"
    is_primary: bool = True
    is_active: bool = True

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Resident name is required.")
        return s

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        s = v.strip()
        if not _PHONE_RE.match(s):
            raise ValueError("Invalid phone number format (7-15 digits/+/spaces/-).")
        return s

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        s = v.strip()
        if not _EMAIL_RE.match(s):
            raise ValueError("Invalid email address format.")
        return s


class ResidentUpdate(BaseModel):
    flat_id: Optional[PyObjectId] = None
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    phone: Optional[str] = None
    email: Optional[str] = None
    resident_type: Optional[Literal["owner", "tenant"]] = None
    is_primary: Optional[bool] = None
    is_active: Optional[bool] = None

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        s = v.strip()
        if not s:
            raise ValueError("Resident name cannot be empty.")
        return s

    @field_validator("phone")
    @classmethod
    def validate_phone(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        s = v.strip()
        if not _PHONE_RE.match(s):
            raise ValueError("Invalid phone number format (7-15 digits/+/spaces/-).")
        return s

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        s = v.strip()
        if not _EMAIL_RE.match(s):
            raise ValueError("Invalid email address format.")
        return s


class ResidentResponse(ResidentCreate):
    id: PyObjectId
    created_at: datetime
