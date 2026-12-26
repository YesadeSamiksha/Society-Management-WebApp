from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel


class ExcelRowValidationResult(BaseModel):
    row_number: int
    flat_number: Optional[str] = None
    bill_number: Optional[str] = None
    bill_month: Optional[str] = None
    is_valid: bool
    record_type: str = "STANDARD"
    opening_credit_balance: str = "0.00"
    errors: List[str] = []
    warnings: List[str] = []


class ExcelInspectResponse(BaseModel):
    batch_id: str
    filename: str
    file_type: str
    file_hash: str
    sheets: List[str]
    total_rows: int
    valid_rows: int
    error_rows: int
    estimated_flats_count: int = 0
    estimated_residents_count: int = 0
    estimated_bills_count: int = 0
    estimated_historical_payments_count: int = 0
    estimated_advance_credit_count: int = 0
    duplicate_file_warning: bool = False
    unsupported_extensions_warnings: List[str] = []
    rows: List[ExcelRowValidationResult]


class ExcelImportCommitRequest(BaseModel):
    on_duplicate: Literal["skip", "error"] = "skip"


class ExcelImportCommitResponse(BaseModel):
    batch_id: str
    status: str
    flats_created: int
    flats_matched: int
    bills_created: int
    bills_skipped: int
    payments_imported_unallocated: int
    payments_flagged_for_review: int
    error_rows_skipped: int
