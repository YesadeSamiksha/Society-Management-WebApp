from datetime import date, datetime
from decimal import Decimal
from typing import Literal, Optional
from pydantic import BaseModel, Field

from app.schemas.common import MoneyDecimal, PyObjectId


class ManualAllocationInput(BaseModel):
    principal_amount: MoneyDecimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    interest_amount: MoneyDecimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    current_charges_amount: MoneyDecimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))


class PaymentCreateRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    flat_id: PyObjectId
    bill_id: PyObjectId
    effective_payment_date: date  # Manually entered by admin; never substituted with system date
    amount: MoneyDecimal = Field(..., gt=Decimal("0.00"))
    payment_mode: Literal["CASH", "CHEQUE", "NEFT", "GPAY", "UPI"]
    reference_number: Optional[str] = None
    remarks: Optional[str] = None
    manual_allocation: Optional[ManualAllocationInput] = None


class PaymentReversalRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    reason: str = Field(..., min_length=3, max_length=300)


class HistoricalDuplicateResolutionRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    decision: Literal["confirm_valid", "void_duplicate"]
    reason: str = Field(..., min_length=3, max_length=300)


class HistoricalAllocationRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    reason: str = Field(..., min_length=3, max_length=300)
    manual_allocation: ManualAllocationInput


class CreditApplicationRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    amount: MoneyDecimal = Field(..., gt=Decimal("0.00"))
    reason: str = Field(..., min_length=3, max_length=300)


class CreditReversalRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    reason: str = Field(..., min_length=3, max_length=300)


class PaymentAllocationResponse(BaseModel):
    id: PyObjectId
    payment_id: PyObjectId
    bill_id: PyObjectId
    flat_id: PyObjectId
    bucket: Literal["previous_outstanding_principal", "accumulated_interest", "current_charges"]
    amount: MoneyDecimal
    allocation_mode: str
    policy_version: int
    created_at: datetime


class PaymentResponse(BaseModel):
    id: PyObjectId
    flat_id: PyObjectId
    bill_id: PyObjectId
    effective_payment_date: date
    recorded_at: datetime
    amount: MoneyDecimal
    payment_mode: str
    reference_number: Optional[str] = None
    remarks: Optional[str] = None
    allocation_mode: str
    policy_version: int
    receipt_number: str
