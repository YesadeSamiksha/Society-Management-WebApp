from datetime import date, datetime
from decimal import Decimal
from typing import List, Literal, Optional
from pydantic import BaseModel, Field, model_validator

from app.schemas.common import MoneyDecimal, PyObjectId

VoucherType = Literal["Journal", "Receipt", "Payment", "Contra", "Billing", "Adjustment", "Opening", "Reversal"]
ManualVoucherType = Literal["Journal", "Contra", "Adjustment"]
JournalStatus = Literal["Draft", "Pending_Approval", "Posted", "Reversed", "Rejected"]


class JournalLineInput(BaseModel):
    coa_account_id: str
    debit: MoneyDecimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    credit: MoneyDecimal = Field(default=Decimal("0.00"), ge=Decimal("0.00"))
    description: Optional[str] = Field(default=None, max_length=200)
    party_type: Optional[Literal["flat", "vendor", "bank"]] = None
    party_id: Optional[str] = None
    reference: Optional[str] = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def _validate_side(self):
        if self.debit > Decimal("0.00") and self.credit > Decimal("0.00"):
            raise ValueError("A journal line cannot have both debit and credit > 0.")
        if self.debit == Decimal("0.00") and self.credit == Decimal("0.00"):
            raise ValueError("A journal line must have strictly positive debit or credit.")
        return self


class JournalDraftCreateRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    voucher_type: ManualVoucherType = "Journal"
    journal_date: date
    narration: str = Field(..., min_length=3, max_length=400)
    lines: List[JournalLineInput] = Field(..., min_length=2)


class JournalDraftUpdateRequest(BaseModel):
    journal_date: Optional[date] = None
    narration: Optional[str] = Field(default=None, min_length=3, max_length=400)
    lines: Optional[List[JournalLineInput]] = Field(default=None, min_length=2)


class JournalActionRequest(BaseModel):
    idempotency_key: Optional[str] = Field(default=None, min_length=8, max_length=128)
    reason: Optional[str] = Field(default=None, min_length=3, max_length=300)
    reversal_date: Optional[date] = None


class OpeningBalanceApproveRequest(BaseModel):
    idempotency_key: str = Field(..., min_length=8, max_length=128)
    notes: Optional[str] = Field(default=None, max_length=300)


class JournalLineResponse(BaseModel):
    id: Optional[PyObjectId] = None
    account_id: PyObjectId
    account_code: str
    account_name: str
    debit: MoneyDecimal
    credit: MoneyDecimal
    description: Optional[str] = None
    party_type: Optional[str] = None
    party_id: Optional[str] = None
    reference: Optional[str] = None


class JournalEntryResponse(BaseModel):
    id: PyObjectId
    society_id: PyObjectId
    voucher_no: Optional[str] = None
    voucher_type: VoucherType
    journal_date: date
    financial_year: str
    narration: str
    source_module: str
    source_id: Optional[PyObjectId] = None
    idempotency_key: Optional[str] = None
    status: JournalStatus
    total_debit: MoneyDecimal
    total_credit: MoneyDecimal
    lines: List[JournalLineResponse]
    reverses_journal_id: Optional[PyObjectId] = None
    reversed_by_journal_id: Optional[PyObjectId] = None
    created_by: Optional[str] = None
    approved_by: Optional[str] = None
    rejected_by: Optional[str] = None
    rejection_reason: Optional[str] = None
    posted_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime


class JournalListResponse(BaseModel):
    items: List[JournalEntryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
