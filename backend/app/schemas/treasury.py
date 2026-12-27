from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import MoneyDecimal, PyObjectId

VendorInvoiceStatus = Literal[
    "Draft",
    "Pending_Approval",
    "Approved",
    "Partially_Paid",
    "Paid",
    "Rejected",
    "Reversed",
]
IncomeExpenseType = Literal["Income", "Expense"]
IncomeExpenseStatus = Literal["Draft", "Pending_Approval", "Posted", "Rejected", "Reversed"]
PaymentMode = Literal["Cash", "NEFT", "RTGS", "UPI", "Cheque", "IMPS"]


class VendorInvoiceCreateRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    vendor_id: str
    invoice_no: str = Field(..., min_length=1, max_length=64)
    invoice_date: date
    due_date: Optional[date] = None
    expense_account_id: str
    base_amount: MoneyDecimal = Field(..., gt=Decimal("0.00"))
    gst_rate_percent: Optional[MoneyDecimal] = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    gst_amount: Optional[MoneyDecimal] = Field(default=None, ge=Decimal("0.00"))
    tds_rate_percent: Optional[MoneyDecimal] = Field(default=None, ge=Decimal("0.00"), le=Decimal("100.00"))
    tds_amount: Optional[MoneyDecimal] = Field(default=None, ge=Decimal("0.00"))
    description: str = Field(..., min_length=3, max_length=300)

    @field_validator("invoice_no")
    @classmethod
    def _validate_invoice_no(cls, v: str) -> str:
        clean = v.strip()
        if not clean:
            raise ValueError("invoice_no cannot be blank.")
        return clean

    @field_validator("description")
    @classmethod
    def _validate_description(cls, v: str) -> str:
        clean = v.strip()
        if len(clean) < 3:
            raise ValueError("description must be at least 3 non-whitespace characters.")
        return clean

    @model_validator(mode="after")
    def _validate_dates_and_tax(self):
        if self.due_date is not None and self.due_date < self.invoice_date:
            raise ValueError("due_date cannot be earlier than invoice_date.")
        if self.gst_amount is not None and self.gst_rate_percent is not None:
            raise ValueError("Provide either gst_amount or gst_rate_percent, not both.")
        if self.tds_amount is not None and self.tds_rate_percent is not None:
            raise ValueError("Provide either tds_amount or tds_rate_percent, not both.")
        return self


class VendorInvoiceResponse(BaseModel):
    id: PyObjectId
    society_id: PyObjectId
    vendor_id: PyObjectId
    vendor_name: str
    invoice_no: str
    invoice_date: date
    due_date: Optional[date] = None
    expense_account_id: PyObjectId
    base_amount: MoneyDecimal
    gst_amount: MoneyDecimal
    tds_amount: MoneyDecimal
    gross_amount: MoneyDecimal
    net_payable: MoneyDecimal
    paid_amount: MoneyDecimal
    balance_due: MoneyDecimal
    description: str
    status: VendorInvoiceStatus
    journal_entry_id: Optional[PyObjectId] = None
    reversal_journal_entry_id: Optional[PyObjectId] = None
    created_by: Optional[str] = None
    approved_by: Optional[str] = None
    rejected_by: Optional[str] = None
    rejection_reason: Optional[str] = None
    posted_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class IncomeExpenseCreateRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    entry_type: IncomeExpenseType
    entry_date: date
    coa_account_id: Optional[str] = None
    bank_account_id: Optional[str] = None
    vendor_id: Optional[str] = None
    vendor_invoice_id: Optional[str] = None
    payment_mode: PaymentMode = "NEFT"
    reference_no: Optional[str] = Field(default=None, max_length=80)
    party_name: Optional[str] = Field(default=None, max_length=120)
    amount: MoneyDecimal = Field(..., gt=Decimal("0.00"))
    narration: str = Field(..., min_length=3, max_length=300)

    @field_validator("narration")
    @classmethod
    def _validate_narration(cls, v: str) -> str:
        clean = v.strip()
        if len(clean) < 3:
            raise ValueError("narration must be at least 3 non-whitespace characters.")
        return clean


class IncomeExpenseResponse(BaseModel):
    id: PyObjectId
    society_id: PyObjectId
    entry_type: IncomeExpenseType
    entry_date: date
    coa_account_id: PyObjectId
    bank_account_id: Optional[PyObjectId] = None
    vendor_id: Optional[PyObjectId] = None
    vendor_invoice_id: Optional[PyObjectId] = None
    payment_mode: PaymentMode
    reference_no: Optional[str] = None
    party_name: Optional[str] = None
    amount: MoneyDecimal
    narration: str
    status: IncomeExpenseStatus
    journal_entry_id: Optional[PyObjectId] = None
    reversal_journal_entry_id: Optional[PyObjectId] = None
    created_by: Optional[str] = None
    approved_by: Optional[str] = None
    rejected_by: Optional[str] = None
    rejection_reason: Optional[str] = None
    posted_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class TreasuryActionRequest(BaseModel):
    idempotency_key: Optional[str] = Field(default=None, min_length=8, max_length=128)
    reason: Optional[str] = Field(default=None, min_length=3, max_length=300)
    reversal_date: Optional[date] = None


class VendorInvoiceListResponse(BaseModel):
    items: List[VendorInvoiceResponse]
    total: int


class IncomeExpenseListResponse(BaseModel):
    items: List[IncomeExpenseResponse]
    total: int
