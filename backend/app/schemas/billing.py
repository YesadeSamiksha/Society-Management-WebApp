from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, model_validator

from app.schemas.common import MoneyDecimal, PyObjectId

AllocationMode = Literal["MANUAL"]

CHARGE_HEAD_KEYS = [
    "maintenance_charges",
    "sinking_fund",
    "general_fund",
    "parking_charges",
    "non_occupancy_charges",
    "late_payment_charges",
    "repair_fund",
    "other_charges",
]


class ChargeLineItem(BaseModel):
    code: str
    description: str
    amount: MoneyDecimal = Decimal("0.00")


class BillGenerateRequest(BaseModel):
    flat_id: PyObjectId
    period_year: int = Field(..., ge=2000, le=2100)
    period_month: int = Field(..., ge=1, le=12)
    bill_date: date
    previous_outstanding_principal: MoneyDecimal = Decimal("0.00")
    line_items: Optional[List[ChargeLineItem]] = None
    use_configured_charges: bool = False
    charge_codes: Optional[List[str]] = None

    @model_validator(mode="after")
    def _validate_line_items_or_config(self) -> "BillGenerateRequest":
        if not self.use_configured_charges and self.line_items is None:
            raise ValueError("line_items is required unless use_configured_charges=True.")
        return self


class BulkBillGenerateRequest(BaseModel):
    period_year: int = Field(..., ge=2000, le=2100)
    period_month: int = Field(..., ge=1, le=12)
    bill_date: date
    flat_ids: Optional[List[PyObjectId]] = None
    line_items: Optional[List[ChargeLineItem]] = None
    use_configured_charges: bool = False
    charge_codes: Optional[List[str]] = None

    @model_validator(mode="after")
    def _validate_line_items_or_config(self) -> "BulkBillGenerateRequest":
        if not self.use_configured_charges and self.line_items is None:
            raise ValueError("line_items is required unless use_configured_charges=True.")
        return self


class BillDistributionRequest(BaseModel):
    bill_ids: List[PyObjectId]
    distribution_date: date


class BillResponse(BaseModel):
    id: PyObjectId
    bill_number: str
    flat_id: PyObjectId
    resident_id: Optional[PyObjectId] = None
    period_year: int
    period_month: int
    bill_month_label: str
    bill_date: date
    line_items: List[ChargeLineItem]
    previous_outstanding_principal: MoneyDecimal
    current_charges: MoneyDecimal
    accumulated_interest: MoneyDecimal
    total_accrued_interest: MoneyDecimal
    total_payable: MoneyDecimal
    paid_principal: MoneyDecimal
    paid_interest: MoneyDecimal
    paid_current_charges: MoneyDecimal
    paid_amount: MoneyDecimal
    balance_due: Optional[MoneyDecimal] = None
    balance_reconciled: bool = True
    distribution_status: Literal["undistributed", "distributed"]
    distribution_date: Optional[date] = None
    due_date: Optional[date] = None
    interest_accrual_start_date: Optional[date] = None
    last_interest_accrued_through_date: Optional[date] = None
    status: str
    amount_in_words: str
    generated_at: datetime


class BillingSettingsResponse(BaseModel):
    code: str = "default"
    allocation_mode: AllocationMode = "MANUAL"
    policy_version: int = 1
    annual_interest_rate: MoneyDecimal = Decimal("0.12")
    day_count_basis: int = 360
    grace_period_days: int = 30
    approaching_due_days: int = 5
