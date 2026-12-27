from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


class SocietyCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=40, pattern=r"^[a-z0-9-]+$")
    name: str = Field(..., min_length=2, max_length=200)
    registration_no: Optional[str] = Field(default=None, max_length=80)
    address: Optional[str] = Field(default=None, max_length=300)
    city: Optional[str] = Field(default=None, max_length=80)
    state: Optional[str] = Field(default=None, max_length=80)
    pincode: Optional[str] = Field(default=None, max_length=12)
    email: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=30)
    financial_year_start: str = Field(default="04-01", pattern=r"^\d{2}-\d{2}$")


class SocietyUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    registration_no: Optional[str] = Field(default=None, max_length=80)
    address: Optional[str] = Field(default=None, max_length=300)
    city: Optional[str] = Field(default=None, max_length=80)
    state: Optional[str] = Field(default=None, max_length=80)
    pincode: Optional[str] = Field(default=None, max_length=12)
    email: Optional[str] = Field(default=None, max_length=120)
    phone: Optional[str] = Field(default=None, max_length=30)
    financial_year_start: Optional[str] = Field(default=None, pattern=r"^\d{2}-\d{2}$")
    status: Optional[Literal["Active", "Suspended"]] = None


class SocietyResponse(BaseModel):
    id: str
    code: str
    name: str
    registration_no: Optional[str] = None
    address: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    financial_year_start: str = "04-01"
    status: str = "Active"
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
