from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


class WingCreateRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=20)
    name: str = Field(..., min_length=2, max_length=100)
    floors: int = Field(..., ge=1, le=200)
    units_per_floor: int = Field(..., ge=1, le=100)
    supervisor_staff_id: Optional[str] = None

    @field_validator("code")
    @classmethod
    def _clean_code(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("name")
    @classmethod
    def _clean_name(cls, v: str) -> str:
        return v.strip()


class WingUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=100)
    floors: Optional[int] = Field(default=None, ge=1, le=200)
    units_per_floor: Optional[int] = Field(default=None, ge=1, le=100)
    supervisor_staff_id: Optional[str] = None
    is_active: Optional[bool] = None


class WingResponse(BaseModel):
    id: str
    society_id: str
    code: str
    name: str
    floors: int
    units_per_floor: int
    total_units: int
    supervisor_staff_id: Optional[str] = None
    is_active: bool = True
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


CommitteeDesignation = Literal[
    "Chairman",
    "Hon. Secretary",
    "Treasurer",
    "Joint Secretary",
    "Committee Member",
]


class CommitteeMemberCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    designation: CommitteeDesignation
    flat_id: Optional[str] = None
    resident_id: Optional[str] = None
    phone: Optional[str] = Field(default=None, max_length=30)
    tenure_from: date
    tenure_to: Optional[date] = None


class CommitteeMemberUpdateRequest(BaseModel):
    designation: Optional[CommitteeDesignation] = None
    phone: Optional[str] = Field(default=None, max_length=30)
    tenure_to: Optional[date] = None
    is_active: Optional[bool] = None


class CommitteeMemberResponse(BaseModel):
    id: str
    society_id: str
    name: str
    designation: str
    flat_id: Optional[str] = None
    resident_id: Optional[str] = None
    phone: Optional[str] = None
    tenure_from: str
    tenure_to: Optional[str] = None
    is_active: bool = True
    created_at: Optional[datetime] = None


class StaffCreateRequest(BaseModel):
    emp_code: str = Field(..., min_length=2, max_length=30)
    full_name: str = Field(..., min_length=2, max_length=120)
    department: str = Field(..., min_length=2, max_length=80)
    role_title: str = Field(..., min_length=2, max_length=80)
    phone: str = Field(..., min_length=6, max_length=30)
    shift: str = Field(default="Day", max_length=40)
    monthly_salary: Decimal = Field(..., ge=Decimal("0.00"))
    joined_on: date

    @field_validator("emp_code")
    @classmethod
    def _clean_emp_code(cls, v: str) -> str:
        return v.strip().upper()


class StaffUpdateRequest(BaseModel):
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    department: Optional[str] = Field(default=None, min_length=2, max_length=80)
    role_title: Optional[str] = Field(default=None, min_length=2, max_length=80)
    phone: Optional[str] = Field(default=None, min_length=6, max_length=30)
    shift: Optional[str] = Field(default=None, max_length=40)
    monthly_salary: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))
    status: Optional[Literal["Active", "Inactive"]] = None


class StaffResponse(BaseModel):
    id: str
    society_id: str
    emp_code: str
    full_name: str
    department: str
    role_title: str
    phone: str
    shift: str
    monthly_salary: str
    joined_on: str
    status: str = "Active"
    created_at: Optional[datetime] = None


class VendorCreateRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    service_category: str = Field(..., min_length=2, max_length=80)
    gstin: Optional[str] = Field(default=None, max_length=20)
    pan: Optional[str] = Field(default=None, max_length=15)
    phone: str = Field(..., min_length=6, max_length=30)
    email: Optional[str] = Field(default=None, max_length=120)
    bank_account_masked: Optional[str] = Field(default=None, max_length=32)
    amc_expiry: Optional[date] = None


class VendorUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=150)
    service_category: Optional[str] = Field(default=None, min_length=2, max_length=80)
    gstin: Optional[str] = Field(default=None, max_length=20)
    pan: Optional[str] = Field(default=None, max_length=15)
    phone: Optional[str] = Field(default=None, min_length=6, max_length=30)
    email: Optional[str] = Field(default=None, max_length=120)
    bank_account_masked: Optional[str] = Field(default=None, max_length=32)
    amc_expiry: Optional[date] = None
    status: Optional[Literal["Active", "Inactive"]] = None


class VendorResponse(BaseModel):
    id: str
    society_id: str
    name: str
    service_category: str
    gstin: Optional[str] = None
    pan: Optional[str] = None
    phone: str
    email: Optional[str] = None
    bank_account_masked: Optional[str] = None
    amc_expiry: Optional[str] = None
    status: str = "Active"
    created_at: Optional[datetime] = None
