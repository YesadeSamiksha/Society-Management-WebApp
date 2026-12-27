from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

CalculationMethod = Literal["fixed_amount", "per_flat", "per_sqft", "percentage_of_base"]
ChargeCategory = Literal[
    "maintenance",
    "sinking_fund",
    "repair_fund",
    "water",
    "parking",
    "non_occupancy",
    "other",
]
TaxClassification = Literal["exempt", "taxable", "out_of_scope"]


class MaintenanceConfigCreateRequest(BaseModel):
    code: str = Field(..., min_length=2, max_length=30, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(..., min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=300)
    charge_category: ChargeCategory
    calculation_method: CalculationMethod
    rate: Decimal = Field(..., ge=Decimal("0.00"))
    base_charge_code: Optional[str] = Field(default=None, max_length=30)
    tax_classification: TaxClassification
    gst_rate: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    effective_from: date
    effective_to: Optional[date] = None
    is_active: bool = True

    @field_validator("code")
    @classmethod
    def _upper_code(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("base_charge_code")
    @classmethod
    def _upper_base_code(cls, v: Optional[str]) -> Optional[str]:
        return v.strip().upper() if v and v.strip() else None

    @model_validator(mode="after")
    def _validate_rules(self) -> "MaintenanceConfigCreateRequest":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to must be on or after effective_from.")
        if self.calculation_method == "percentage_of_base":
            if not self.base_charge_code:
                raise ValueError("base_charge_code is required for percentage_of_base calculation.")
            if self.base_charge_code == self.code:
                raise ValueError("base_charge_code cannot reference itself.")
            if self.rate > Decimal("100.00"):
                raise ValueError("Percentage rate cannot exceed 100.00.")
        elif self.base_charge_code is not None:
            raise ValueError("base_charge_code is only valid for percentage_of_base calculation.")
        if self.tax_classification == "taxable":
            if self.gst_rate is None:
                raise ValueError("gst_rate must be explicitly configured when tax_classification is taxable.")
        elif self.gst_rate is not None and self.gst_rate != Decimal("0.00"):
            raise ValueError("gst_rate must be omitted or 0 when tax_classification is not taxable.")
        return self


class MaintenanceConfigUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    description: Optional[str] = Field(default=None, max_length=300)
    charge_category: Optional[ChargeCategory] = None
    calculation_method: Optional[CalculationMethod] = None
    rate: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"))
    base_charge_code: Optional[str] = Field(default=None, max_length=30)
    tax_classification: Optional[TaxClassification] = None
    gst_rate: Optional[Decimal] = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None
    is_active: Optional[bool] = None

    @field_validator("base_charge_code")
    @classmethod
    def _upper_base_code(cls, v: Optional[str]) -> Optional[str]:
        return v.strip().upper() if v and v.strip() else None


class MaintenanceConfigStatusRequest(BaseModel):
    is_active: bool


class MaintenanceConfigResponse(BaseModel):
    id: str
    society_id: str
    code: str
    name: str
    description: Optional[str] = None
    charge_category: str
    calculation_method: str
    rate: str
    base_charge_code: Optional[str] = None
    tax_classification: str
    gst_rate: Optional[str] = None
    effective_from: str
    effective_to: Optional[str] = None
    is_active: bool
    version: int = 1
    created_at: Optional[datetime] = None
    created_by: Optional[str] = None
    updated_at: Optional[datetime] = None
    updated_by: Optional[str] = None
