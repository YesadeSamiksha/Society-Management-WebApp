from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel


class LedgerEntryResponse(BaseModel):
    id: str
    society_id: Optional[str] = None
    flat_id: str
    flat_number: str = ""
    resident_id: Optional[str] = None
    transaction_date: str
    entry_type: str
    source_type: str
    source_id: str
    description: str
    debit: str
    credit: str
    running_balance: str
    reference_number: Optional[str] = None
    created_at: Optional[datetime] = None
    metadata: Dict[str, Any] = {}


class LedgerListResponse(BaseModel):
    items: List[LedgerEntryResponse]
    total: int
    page: int
    page_size: int
    total_pages: int
    opening_balance: str
    closing_balance: str


class FlatDuesItem(BaseModel):
    flat_id: str
    flat_number: str
    resident_name: str = ""
    total_billed: str
    total_paid: str
    applied_credits: str
    outstanding_principal: str
    outstanding_interest: str
    total_outstanding: str
    unreconciled_bills_count: int = 0
    bill_references: List[str] = []


class OutstandingDuesResponse(BaseModel):
    items: List[FlatDuesItem]
    total_flats_with_dues: int
    grand_total_outstanding: str
    grand_total_principal: str
    grand_total_interest: str
